from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base, CreatedMixin, IdMixin, TimestampMixin
from app.modules.orders.domain import METHODS, STATUSES

RETURN_STATUSES = ("requested", "approved", "rejected", "received")


class Customer(IdMixin, TimestampMixin, Base):
    """Someone who has bought something. Made from their first paid order."""

    __tablename__ = "customers"
    __table_args__ = (Index("uq_customers_email", text("lower(email)"), unique=True),)

    email: Mapped[str] = mapped_column(String(254), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    notes: Mapped[str | None] = mapped_column(Text)


class EmailOptOut(Base):
    """Addresses that asked for no more cart reminders. Order emails still go out."""

    __tablename__ = "email_optouts"

    email: Mapped[str] = mapped_column(String(254), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Order(IdMixin, TimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(f"status IN {STATUSES}", name="status"),
        CheckConstraint(f"method IN {METHODS}", name="method"),
        CheckConstraint("refunded_cents <= paid_cents", name="refund_within_paid"),
        CheckConstraint(
            "method = 'pickup' OR (ship_line1 IS NOT NULL AND ship_city IS NOT NULL "
            "AND ship_state IS NOT NULL AND ship_postal_code IS NOT NULL)",
            name="ship_address",
        ),
        Index("ix_orders_status_placed", "status", "placed_at"),
        Index("ix_orders_email", text("lower(email)")),
    )

    # Given out when the order is paid, so numbers have no gaps from abandoned checkouts.
    number: Mapped[str | None] = mapped_column(String(20), unique=True)
    # The customer's key to the order page. 256 random bits; never logged.
    public_token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    # Sent by the browser with the checkout, so a double click makes one order.
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="awaiting_payment")
    attention: Mapped[str | None] = mapped_column(Text)  # why a person must look at it

    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    vehicle: Mapped[str | None] = mapped_column(String(160))
    customer_note: Mapped[str | None] = mapped_column(Text)
    wants_reminder: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    method: Mapped[str] = mapped_column(String(10), nullable=False, default="ship")
    ship_line1: Mapped[str | None] = mapped_column(String(200))
    ship_line2: Mapped[str | None] = mapped_column(String(200))
    ship_city: Mapped[str | None] = mapped_column(String(100))
    ship_state: Mapped[str | None] = mapped_column(String(2))
    ship_postal_code: Mapped[str | None] = mapped_column(String(10))

    goods_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    cores_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shipping_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tax_cents: Mapped[int | None] = mapped_column(Integer)  # None until the provider says
    total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    paid_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    refunded_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    placed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    items: Mapped[list["OrderItem"]] = relationship(order_by="OrderItem.id", lazy="selectin")

    @property
    def first_name(self) -> str:
        return self.name.split()[0] if self.name.split() else "there"

    @property
    def taxable_goods_cents(self) -> int:
        return self.goods_cents + self.cores_cents


class OrderItem(IdMixin, Base):
    """What was bought, as it was that day. Later catalog edits never change it."""

    __tablename__ = "order_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    part_id: Mapped[int] = mapped_column(
        ForeignKey("parts.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    sku: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(140), nullable=False)
    thumb_key: Mapped[str | None] = mapped_column(String(300))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    core_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unit_cost_cents: Mapped[int | None] = mapped_column(Integer)  # set when it leaves


class OrderEvent(IdMixin, CreatedMixin, Base):
    """The order's timeline. Public events show on the customer's page too."""

    __tablename__ = "order_events"

    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Return(IdMixin, TimestampMixin, Base):
    __tablename__ = "returns"
    __table_args__ = (CheckConstraint(f"status IN {RETURN_STATUSES}", name="status"),)

    number: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="requested", index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str | None] = mapped_column(Text)  # instructions, or why it was declined
    refund_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    items: Mapped[list["ReturnItem"]] = relationship(order_by="ReturnItem.id", lazy="selectin")


class ReturnItem(IdMixin, Base):
    __tablename__ = "return_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    return_id: Mapped[int] = mapped_column(
        ForeignKey("returns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_item_id: Mapped[int] = mapped_column(
        ForeignKey("order_items.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    resellable: Mapped[bool | None] = mapped_column(Boolean)
