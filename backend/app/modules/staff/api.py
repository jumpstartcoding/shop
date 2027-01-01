"""Staff accounts: invite, change role, deactivate, reset password."""

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import audit, ratelimit
from app.core.errors import Conflict, NotFound
from app.core.schemas import Email, Required
from app.db import Db
from app.modules.identity.public import ROLE_LABELS, StaffManager, User, client_ip, passwords
from app.modules.notifications.public import Notifier

router = APIRouter(tags=["staff"])
Role = Literal["owner", "manager", "inventory", "shipping"]


class StaffIn(BaseModel):
    name: Required(120)
    email: Email
    role: Role


class StaffUpdate(BaseModel):
    name: Required(120) | None = None
    role: Role | None = None
    is_active: bool | None = None


def _out(u: User) -> dict:
    return {
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "role": u.role,
        "is_active": u.is_active,
        "invited": u.password_hash is None,
        "last_login_at": u.last_login_at,
    }


def _get(db: Session, user_id: int) -> User:
    user = db.get(User, user_id, with_for_update=True)
    if user is None:
        raise NotFound("That person wasn't found.")
    return user


def _send_link(db: Session, user: User, template: str, valid_for: timedelta) -> None:
    token = passwords.issue(db, user, valid_for)
    # The token travels after "#", so it never reaches server logs or other sites.
    link = f"{get_settings().public_base_url.rstrip('/')}/admin/set-password#{token}"
    Notifier(db).send(template, user.email, {"first_name": user.name.split()[0], "link": link})


def _other_owners(db: Session, user: User) -> int:
    return db.scalar(
        select(func.count())
        .select_from(User)
        .where(User.role == "owner", User.is_active, User.id != user.id)
    )


@router.get("/staff")
def list_staff(db: Db, _: StaffManager):
    return {
        "roles": ROLE_LABELS,
        "staff": [
            _out(u) for u in db.scalars(select(User).order_by(User.is_active.desc(), User.name))
        ],
    }


@router.post("/staff", status_code=201)
def invite(data: StaffIn, db: Db, me: StaffManager):
    if db.scalar(select(User.id).where(func.lower(User.email) == data.email.lower())):
        raise Conflict("Someone with that email already has an account.")
    user = User(name=data.name, email=data.email, role=data.role, is_active=True)
    db.add(user)
    db.flush()
    _send_link(db, user, "staff_invite", timedelta(days=3))
    audit.record(
        db,
        user=me,
        action="staff.invited",
        entity_type="user",
        entity_id=user.id,
        details={"role": user.role},
    )
    return _out(user)


@router.patch("/staff/{user_id}")
def update(user_id: int, data: StaffUpdate, db: Db, me: StaffManager):
    user = _get(db, user_id)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    loses_owner = user.role == "owner" and (
        changes.get("role", "owner") != "owner" or changes.get("is_active") is False
    )
    if loses_owner and not _other_owners(db, user):
        raise Conflict("The store needs at least one active owner.")
    before = {k: getattr(user, k) for k in changes}
    for k, v in changes.items():
        setattr(user, k, v)
    if changes.get("is_active") is False:
        passwords.end_sessions(db, user.id)
    audit.record(
        db,
        user=me,
        action="staff.updated",
        entity_type="user",
        entity_id=user.id,
        details=audit.diff(before, changes),
    )
    return _out(user)


@router.post("/staff/{user_id}/send-link", status_code=204)
def send_link(user_id: int, db: Db, me: StaffManager):
    """Resend an invitation, or start a password reset for someone locked out."""
    user = _get(db, user_id)
    if not user.is_active:
        raise Conflict("Reactivate this person first.")
    invited = user.password_hash is None
    _send_link(
        db,
        user,
        "staff_invite" if invited else "password_reset",
        timedelta(days=3) if invited else timedelta(hours=2),
    )
    audit.record(db, user=me, action="staff.link_sent", entity_type="user", entity_id=user.id)


class ForgotIn(BaseModel):
    email: EmailStr


@router.post("/auth/forgot-password", status_code=204)
def forgot(data: ForgotIn, request: Request, db: Db):
    """Always answers the same way, so it can't be used to find out who works here."""
    ratelimit.hit(db, "forgot", client_ip(request), 5)
    user = db.scalar(select(User).where(func.lower(User.email) == data.email.lower()))
    if user is not None and user.is_active:
        _send_link(db, user, "password_reset", timedelta(hours=2))
