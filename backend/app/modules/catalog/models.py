from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base, IdMixin, TimestampMixin
from app.modules.catalog.domain import CONDITIONS, GRADES, STATUSES


class Category(IdMixin, Base):
    __tablename__ = "categories"

    name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Part(IdMixin, TimestampMixin, Base):
    __tablename__ = "parts"
    __table_args__ = (
        CheckConstraint("price_cents >= 0", name="price_nonnegative"),
        CheckConstraint("core_charge_cents >= 0", name="core_nonnegative"),
        CheckConstraint(f"condition IN {CONDITIONS}", name="condition"),
        CheckConstraint(f"grade IS NULL OR grade IN {GRADES}", name="grade"),
        CheckConstraint(f"status IN {STATUSES}", name="status"),
        CheckConstraint("status <> 'active' OR price_cents > 0", name="active_needs_price"),
        Index("ix_parts_search", "search", postgresql_using="gin"),
        Index("ix_parts_status_created", "status", "created_at"),
    )

    sku: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(String(140), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    brand: Mapped[str | None] = mapped_column(String(80), index=True)
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), index=True
    )
    description: Mapped[str | None] = mapped_column(Text)
    condition: Mapped[str] = mapped_column(String(12), nullable=False, default="new")
    grade: Mapped[str | None] = mapped_column(String(1))
    condition_note: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="draft")

    price_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    compare_at_cents: Mapped[int | None] = mapped_column(Integer)
    # Refundable deposit when the customer sends back the old part (alternators, calipers).
    core_charge_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    weight_oz: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    length_in: Mapped[int | None] = mapped_column(Integer)
    width_in: Mapped[int | None] = mapped_column(Integer)
    height_in: Mapped[int | None] = mapped_column(Integer)
    pickup_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    universal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    warranty_months: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    vendor_id: Mapped[int | None] = mapped_column(ForeignKey("vendors.id", ondelete="SET NULL"))
    search: Mapped[str | None] = mapped_column(TSVECTOR, deferred=True)

    category: Mapped[Category | None] = relationship()
    numbers: Mapped[list["PartNumber"]] = relationship(
        cascade="all, delete-orphan", order_by="PartNumber.id"
    )
    fitments: Mapped[list["Fitment"]] = relationship(
        cascade="all, delete-orphan",
        order_by="(Fitment.make, Fitment.model, Fitment.year_from)",
    )
    photos: Mapped[list["PartPhoto"]] = relationship(
        cascade="all, delete-orphan", order_by="(PartPhoto.position, PartPhoto.id)"
    )


class PartNumber(IdMixin, Base):
    """Every number a part is known by. kind "main" is the one printed on the box; "cross"
    are OEM and interchange numbers."""

    __tablename__ = "part_numbers"
    __table_args__ = (
        CheckConstraint("kind IN ('main', 'cross')", name="kind"),
        UniqueConstraint("part_id", "number_key"),
        Index(
            "ix_part_numbers_key", "number_key", postgresql_ops={"number_key": "text_pattern_ops"}
        ),
    )

    part_id: Mapped[int] = mapped_column(ForeignKey("parts.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(5), nullable=False, default="cross")
    number: Mapped[str] = mapped_column(String(60), nullable=False)
    number_key: Mapped[str] = mapped_column(String(60), nullable=False)


class Fitment(IdMixin, Base):
    __tablename__ = "fitments"
    __table_args__ = (
        CheckConstraint("year_to >= year_from", name="years"),
        Index("ix_fitments_vehicle", "make_key", "model_key", "year_from", "year_to"),
    )

    part_id: Mapped[int] = mapped_column(
        ForeignKey("parts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    year_from: Mapped[int] = mapped_column(Integer, nullable=False)
    year_to: Mapped[int] = mapped_column(Integer, nullable=False)
    make: Mapped[str] = mapped_column(String(60), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    make_key: Mapped[str] = mapped_column(String(60), nullable=False)
    model_key: Mapped[str] = mapped_column(String(80), nullable=False)
    engine: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(String(200))


class PartPhoto(IdMixin, Base):
    __tablename__ = "part_photos"

    part_id: Mapped[int] = mapped_column(
        ForeignKey("parts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    full_key: Mapped[str] = mapped_column(String(300), nullable=False)
    thumb_key: Mapped[str] = mapped_column(String(300), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
