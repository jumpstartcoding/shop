from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, CreatedMixin, IdMixin

STATUSES = ("pending", "sent", "failed")


class OutboxEmail(IdMixin, CreatedMixin, Base):
    """An email to send, saved in the same transaction as the change it tells people about.
    Stays as the record of what was sent."""

    __tablename__ = "email_outbox"
    __table_args__ = (
        CheckConstraint(f"status IN {STATUSES}", name="status"),
        Index("ix_email_outbox_entity", "entity_type", "entity_id"),
        Index("ix_email_outbox_pending", "created_at", postgresql_where="status = 'pending'"),
    )

    template: Mapped[str] = mapped_column(String(40), nullable=False)
    to_address: Mapped[str] = mapped_column(String(254), nullable=False)
    context: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    entity_type: Mapped[str | None] = mapped_column(String(20))
    entity_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String(500))
    subject: Mapped[str | None] = mapped_column(String(200))
    provider_message_id: Mapped[str | None] = mapped_column(String(200))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmailTemplate(IdMixin, Base):
    """The store's edited version of a built-in template. Absent rows use the built-in text."""

    __tablename__ = "email_templates"

    key: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
