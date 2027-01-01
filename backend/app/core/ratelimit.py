"""Fixed-window rate limits in Postgres, for the handful of public forms that need them."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, text
from sqlalchemy.orm import Session

from app.core.errors import TooManyRequests
from app.core.models import RateLimit

_HIT = text(
    """
    INSERT INTO rate_limits (key, window_start, count) VALUES (:key, :start, 1)
    ON CONFLICT (key, window_start) DO UPDATE SET count = rate_limits.count + 1
    RETURNING count
    """
)


def hit(db: Session, action: str, who: str | None, limit: int, window_seconds: int = 3600) -> None:
    now = int(datetime.now(UTC).timestamp())
    start = datetime.fromtimestamp(now - now % window_seconds, UTC)
    key = f"{action}:{who or 'unknown'}"[:160]
    if db.execute(_HIT, {"key": key, "start": start}).scalar_one() > limit:
        raise TooManyRequests("Too many attempts from this connection. Please try again later.")


def prune(db: Session) -> int:
    cutoff = datetime.now(UTC) - timedelta(days=2)
    return db.execute(delete(RateLimit).where(RateLimit.window_start < cutoff)).rowcount
