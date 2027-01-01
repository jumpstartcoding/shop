"""Email wording (owner) and the log of what was sent."""

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.core import audit
from app.core.errors import NotFound
from app.core.queue import after_commit
from app.core.schemas import Required
from app.db import Db
from app.modules.identity.public import OrderViewer, SettingsEditor
from app.modules.notifications.delivery import compose, wording
from app.modules.notifications.models import EmailTemplate, OutboxEmail
from app.modules.notifications.templates import BUILT_IN

router = APIRouter(tags=["email"])


class TemplateIn(BaseModel):
    subject: Required(200)
    body: Required(10000)


def _known(key: str):
    if key not in BUILT_IN or not BUILT_IN[key].editable:
        raise NotFound("Email template not found.")


@router.get("/email-templates")
def templates(db: Db, _: SettingsEditor):
    edited = set(db.scalars(select(EmailTemplate.key)))
    out = []
    for key, t in BUILT_IN.items():
        if t.editable:
            subject, body = wording(db, key)
            out.append(
                {
                    "key": key,
                    "label": t.label,
                    "subject": subject,
                    "body": body,
                    "edited": key in edited,
                }
            )
    return out


@router.put("/email-templates/{key}", status_code=204)
def save_template(key: str, data: TemplateIn, db: Db, user: SettingsEditor):
    _known(key)
    row = db.scalar(select(EmailTemplate).where(EmailTemplate.key == key)) or EmailTemplate(key=key)
    row.subject, row.body = data.subject, data.body
    db.add(row)
    audit.record(
        db,
        user=user,
        action="email_template.updated",
        entity_type="email_template",
        entity_id=None,
        details={"key": key},
    )


@router.delete("/email-templates/{key}", status_code=204)
def reset_template(key: str, db: Db, user: SettingsEditor):
    _known(key)
    row = db.scalar(select(EmailTemplate).where(EmailTemplate.key == key))
    if row:
        db.delete(row)


@router.get("/emails")
def sent_emails(db: Db, _: OrderViewer, entity_type: str, entity_id: int):
    rows = db.scalars(
        select(OutboxEmail)
        .where(OutboxEmail.entity_type == entity_type, OutboxEmail.entity_id == entity_id)
        .order_by(OutboxEmail.id.desc())
        .limit(50)
    )
    return [
        {
            "id": e.id, "label": BUILT_IN[e.template].label, "to": e.to_address, "status": e.status,
            "subject": e.subject, "created_at": e.created_at, "sent_at": e.sent_at, "error": e.last_error,
        }
        for e in rows
    ]  # fmt: skip


@router.get("/emails/{email_id}")
def read_email(email_id: int, db: Db, _: OrderViewer):
    """What the customer got. Only order emails: staff emails can hold sign-in links."""
    row = db.get(OutboxEmail, email_id)
    if row is None or row.entity_type != "order":
        raise NotFound("Email not found.")
    message = compose(db, row)
    return {"to": row.to_address, "subject": row.subject or message.subject, "text": message.text}


@router.post("/emails/{email_id}/retry", status_code=204)
def retry(email_id: int, db: Db, _: OrderViewer):
    row = db.get(OutboxEmail, email_id, with_for_update=True)
    if row is None or row.status == "sent":
        raise NotFound("There's no unsent email to retry.")
    row.status, row.attempts = "pending", 0
    after_commit(db, {"kind": "email", "id": row.id})
