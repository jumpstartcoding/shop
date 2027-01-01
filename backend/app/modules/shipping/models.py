from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, CreatedMixin, IdMixin

STATUSES = ("label", "in_transit", "delivered", "problem", "voided")


class Shipment(IdMixin, CreatedMixin, Base):
    """One box. An order has at most one that isn't voided."""

    __tablename__ = "shipments"
    __table_args__ = (
        CheckConstraint(f"status IN {STATUSES}", name="status"),
        Index(
            "uq_shipments_order_live",
            "order_id",
            unique=True,
            postgresql_where="status <> 'voided'",
        ),
    )

    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="label")
    carrier: Mapped[str] = mapped_column(String(60), nullable=False)
    service: Mapped[str | None] = mapped_column(String(100))
    tracking_number: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    tracking_url: Mapped[str | None] = mapped_column(Text)
    provider_id: Mapped[str | None] = mapped_column(String(100))  # set when we bought the label
    cost_cents: Mapped[int | None] = mapped_column(Integer)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
