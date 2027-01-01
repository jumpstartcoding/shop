"""One-time password links."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import hash_password, hash_token, new_token
from app.modules.identity.models import PasswordToken, User, UserSession


def issue(db: Session, user: User, valid_for: timedelta) -> str:
    """A fresh token; any earlier unused one for this person stops working."""
    now = datetime.now(UTC)
    db.execute(
        update(PasswordToken)
        .where(PasswordToken.user_id == user.id, PasswordToken.used_at.is_(None))
        .values(used_at=now)
    )
    token = new_token()
    db.add(PasswordToken(user_id=user.id, token_hash=hash_token(token), expires_at=now + valid_for))
    return token


def redeem(db: Session, token: str, password: str) -> User:
    now = datetime.now(UTC)
    row = db.scalar(
        select(PasswordToken).where(PasswordToken.token_hash == hash_token(token)).with_for_update()
    )
    user = db.get(User, row.user_id) if row else None
    if row is None or row.used_at or row.expires_at <= now or user is None or not user.is_active:
        raise AppError(
            "This link has expired or was already used. Ask for a new one.",
            status_code=410,
            code="link_expired",
        )
    row.used_at = now
    user.password_hash = hash_password(password)
    user.failed_login_count, user.locked_until = 0, None
    end_sessions(db, user.id)
    return user


def end_sessions(db: Session, user_id: int) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
