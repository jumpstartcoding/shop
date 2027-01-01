from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, CreatedMixin, IdMixin, TimestampMixin

TAX_MODES = ("manual", "stripe")


class Store(IdMixin, TimestampMixin, Base):
    """The store's profile and policies. Exactly one row."""

    __tablename__ = "store"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint(f"tax_mode IN {TAX_MODES}", name="tax_mode"),
    )

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    tagline: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(254))
    address_line1: Mapped[str | None] = mapped_column(String(200))
    address_line2: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(2))
    postal_code: Mapped[str | None] = mapped_column(String(10))
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="America/New_York")
    hours: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    about_text: Mapped[str | None] = mapped_column(Text)
    logo_key: Mapped[str | None] = mapped_column(String(300))

    shipping_policy: Mapped[str | None] = mapped_column(Text)
    returns_policy: Mapped[str | None] = mapped_column(Text)
    privacy_policy: Mapped[str | None] = mapped_column(Text)
    terms_text: Mapped[str | None] = mapped_column(Text)
    return_window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)

    # Sales tax. "manual": one rate, charged when the order goes to tax_state or is picked
    # up. "stripe": Stripe Tax works out the amount on the payment page.
    tax_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="manual")
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False, default=Decimal(0))
    tax_state: Mapped[str | None] = mapped_column(String(2))
    tax_shipping: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    ship_flat_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=995)
    ship_free_over_cents: Mapped[int | None] = mapped_column(Integer, default=9900)
    ship_heavy_over_lb: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    ship_heavy_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=2500)
    ship_remote_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=2500)
    ship_remote: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    pickup_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    pickup_instructions: Mapped[str | None] = mapped_column(Text)

    online_payments_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_by_email: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    cart_reminders: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Inquiry(IdMixin, CreatedMixin, Base):
    """A message from the contact form."""

    __tablename__ = "inquiries"

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    vehicle: Mapped[str | None] = mapped_column(String(160))
    message: Mapped[str] = mapped_column(Text, nullable=False)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
