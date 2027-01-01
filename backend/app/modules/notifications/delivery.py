"""The worker side of email: send one outbox row, and sweep up any that were missed."""

from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import queue
from app.core.email import EmailError, OutgoingEmail, send_email
from app.db import session_scope
from app.modules.notifications.models import EmailTemplate, OutboxEmail
from app.modules.notifications.templates import BUILT_IN, fill, to_html
from app.modules.store.public import address_lines, get_store

log = structlog.get_logger()
MAX_ATTEMPTS = 8


def wording(db: Session, key: str) -> tuple[str, str]:
    row = db.scalar(select(EmailTemplate).where(EmailTemplate.key == key))
    t = BUILT_IN[key]
    return (row.subject, row.body) if row else (t.subject, t.body)


def compose(db: Session, row: OutboxEmail) -> OutgoingEmail:
    store = get_store(db)
    subject, body = wording(db, row.template)
    ctx = {
        "store_name": store.name,
        "store_phone": store.phone,
        "store_address": ", ".join(address_lines(store)),
        **row.context,
    }
    text = fill(body, ctx)
    return OutgoingEmail(
        to=row.to_address,
        subject=" ".join(fill(subject, ctx).split())[:200],
        text=text,
        html=to_html(text, store.name, BUILT_IN[row.template].button, ctx.get("link")),
        reply_to=store.email,
        from_name=store.name,
        unsubscribe_url=ctx.get("unsubscribe"),
    )


def deliver(email_id: int) -> str:
    """Send one email. The row is locked while sending, so two workers can't both send it.
    Returns the outcome: sent, retry, failed, or skipped."""
    with session_scope() as db:
        row = db.scalar(
            select(OutboxEmail)
            .where(OutboxEmail.id == email_id, OutboxEmail.status == "pending")
            .with_for_update(skip_locked=True)
        )
        if row is None:
            return "skipped"
        row.attempts += 1
        message = compose(db, row)
        row.subject = message.subject
        try:
            row.provider_message_id = send_email(message)
        except EmailError as exc:
            row.last_error = str(exc)[:500]
            if row.attempts >= MAX_ATTEMPTS:
                row.status = "failed"
                log.error("email_gave_up", email_id=row.id, template=row.template)
                return "failed"
            log.warning(
                "email_failed", email_id=row.id, attempts=row.attempts, error=str(exc)[:200]
            )
            return "retry"
        row.status, row.sent_at, row.last_error = "sent", datetime.now(UTC), None
        # One-time links must not stay readable in the database once they're delivered.
        if row.template in ("staff_invite", "password_reset"):
            row.context = {k: v for k, v in row.context.items() if k != "link"}
        return "sent"


class DeliveryFailed(Exception):
    """Raised on SQS so the message comes back later and is dead-lettered if it keeps failing."""


def handle_message(message: dict) -> None:
    from app.config import get_settings

    if deliver(int(message["id"])) == "retry" and get_settings().job_queue_url:
        raise DeliveryFailed(f"email {message['id']}")


def sweep(limit: int = 200) -> int:
    """Send pending emails older than a few minutes: their queue message was lost or used up."""
    cutoff = datetime.now(UTC) - timedelta(minutes=10)
    with session_scope() as db:
        ids = db.scalars(
            select(OutboxEmail.id)
            .where(OutboxEmail.status == "pending", OutboxEmail.created_at < cutoff)
            .order_by(OutboxEmail.created_at)
            .limit(limit)
        ).all()
    return sum(deliver(i) == "sent" for i in ids)


queue.register("email", handle_message)
