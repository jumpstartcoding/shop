import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import available_timezones

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from app.config import get_settings
from app.core import audit, ratelimit
from app.core.errors import AppError, NotFound
from app.core.images import clean_png, decode_data_url
from app.core.schemas import Cents, Email, OptEmail, ORMModel, Required, Text
from app.core.storage import get_storage, new_key
from app.core.usa import State
from app.db import Db
from app.modules.identity.public import CurrentUser, CustomerViewer, SettingsEditor, client_ip
from app.modules.store.models import Inquiry
from app.modules.store.public import get_store

router = APIRouter(tags=["store"])

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class DayHours(BaseModel):
    open: str
    close: str

    @field_validator("open", "close")
    @classmethod
    def hhmm(cls, v: str) -> str:
        if not _TIME.match(v):
            raise ValueError("Use 24-hour HH:MM, for example 08:00 or 17:30.")
        return v


class StoreFields(BaseModel):
    """Everything an owner can edit; also the shape settings are returned in."""

    name: Required(160) | None = None
    tagline: Text(200) = None
    phone: Text(40) = None
    email: OptEmail = None
    address_line1: Text(200) = None
    address_line2: Text(200) = None
    city: Text(100) = None
    state: State | None = None
    postal_code: Text(10) = None
    timezone: str | None = None
    hours: dict[Literal[DAYS], DayHours | None] | None = None
    about_text: Text(10000) = None
    shipping_policy: Text(20000) = None
    returns_policy: Text(20000) = None
    privacy_policy: Text(20000) = None
    terms_text: Text(20000) = None
    return_window_days: Annotated[int, Field(ge=0, le=365)] | None = None
    tax_mode: Literal["manual", "stripe"] | None = None
    tax_rate: Annotated[Decimal, Field(ge=0, le=20, decimal_places=4)] | None = None
    tax_state: State | None = None
    tax_shipping: bool | None = None
    ship_flat_cents: Cents | None = None
    ship_free_over_cents: Cents | None = None
    ship_heavy_over_lb: Annotated[int, Field(ge=1, le=150)] | None = None
    ship_heavy_cents: Cents | None = None
    ship_remote_cents: Cents | None = None
    ship_remote: bool | None = None
    pickup_enabled: bool | None = None
    pickup_instructions: Text(1000) = None
    online_payments_enabled: bool | None = None
    notify_by_email: bool | None = None
    cart_reminders: bool | None = None

    @field_validator("timezone")
    @classmethod
    def valid_tz(cls, v):
        if v is not None and v not in available_timezones():
            raise ValueError("Unknown time zone.")
        return v


# Settings that may be emptied; the rest keep their value if null is sent.
NULLABLE = {
    "tagline", "phone", "email", "address_line1", "address_line2", "city", "state",
    "postal_code", "about_text", "shipping_policy", "returns_policy", "privacy_policy",
    "terms_text", "tax_state", "ship_free_over_cents", "pickup_instructions",
}  # fmt: skip


class StoreOut(StoreFields, ORMModel):
    has_logo: bool = False


class PublicStoreOut(ORMModel):
    """What the website may show. No tax setup or internal switches."""

    name: str
    tagline: str | None
    phone: str | None
    email: str | None
    address_line1: str | None
    address_line2: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    hours: dict
    about_text: str | None
    shipping_policy: str | None
    returns_policy: str | None
    privacy_policy: str | None
    terms_text: str | None
    return_window_days: int
    ship_flat_cents: int
    ship_free_over_cents: int | None
    pickup_enabled: bool
    logo_url: str | None = None
    test_mode: bool = False


@router.get("/settings", response_model=StoreOut)
def read_settings(db: Db, _: CurrentUser):
    store = get_store(db)
    out = StoreOut.model_validate(store)
    out.has_logo = bool(store.logo_key)
    return out


@router.patch("/settings", response_model=StoreOut)
def update_settings(data: StoreFields, db: Db, user: SettingsEditor):
    store = get_store(db)
    changes = {
        k: v
        for k, v in data.model_dump(exclude_unset=True).items()
        if v is not None or k in NULLABLE
    }
    merged = {k: changes.get(k, getattr(store, k)) for k in ("tax_mode", "tax_rate", "tax_state")}
    if merged["tax_mode"] == "manual" and merged["tax_rate"] and not merged["tax_state"]:
        raise AppError(
            "Choose the state your sales tax rate applies to.",
            status_code=422,
            code="validation_error",
        )
    before = {k: getattr(store, k) for k in changes}
    for k, v in changes.items():
        setattr(store, k, v)
    delta = audit.diff(before, changes)
    if delta:
        audit.record(
            db,
            user=user,
            action="settings.updated",
            entity_type="store",
            entity_id=1,
            details=delta,
        )
    db.flush()
    return read_settings(db, user)


class LogoIn(BaseModel):
    image: Annotated[str, Field(max_length=3_000_000)]


@router.put("/settings/logo", status_code=204)
def set_logo(data: LogoIn, db: Db, user: SettingsEditor):
    png = clean_png(
        decode_data_url(data.image, max_bytes=2_000_000, allow_jpeg=True), max_side=600, min_side=32
    )
    key = new_key("media/logo", "png")
    get_storage().put(key, png, "image/png")
    get_store(db).logo_key = key
    audit.record(db, user=user, action="settings.logo", entity_type="store", entity_id=1)


@router.delete("/settings/logo", status_code=204)
def remove_logo(db: Db, user: SettingsEditor):
    get_store(db).logo_key = None


@router.get("/public/store", response_model=PublicStoreOut)
def public_store(db: Db, response: Response):
    store = get_store(db)
    out = PublicStoreOut.model_validate(store)
    out.logo_url = f"/{store.logo_key}" if store.logo_key else None
    out.test_mode = get_settings().stripe_mode != "live"
    response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=600"
    return out


# ------------------------------------------------------------------ contact form


class ContactIn(BaseModel):
    name: Required(160, 2)
    email: Email
    phone: Text(40) = None
    vehicle: Text(160) = None
    message: Required(3000, 2)
    website: str | None = None  # honeypot: people never see or fill this


@router.post("/public/contact", status_code=201)
def contact(data: ContactIn, request: Request, db: Db):
    if data.website:
        return {"ok": True}
    ratelimit.hit(db, "contact", client_ip(request), get_settings().public_submissions_per_hour)
    db.add(Inquiry(**data.model_dump(exclude={"website"})))
    return {"ok": True}


@router.get("/inquiries")
def inquiries(db: Db, _: CustomerViewer, handled: bool = False):
    where = Inquiry.handled_at.is_not(None) if handled else Inquiry.handled_at.is_(None)
    rows = db.scalars(select(Inquiry).where(where).order_by(Inquiry.created_at.desc()).limit(200))
    return [
        {
            "id": i.id, "name": i.name, "email": i.email, "phone": i.phone, "vehicle": i.vehicle,
            "message": i.message, "created_at": i.created_at, "handled_at": i.handled_at,
        }
        for i in rows
    ]  # fmt: skip


@router.post("/inquiries/{inquiry_id}/handled", status_code=204)
def mark_handled(inquiry_id: int, db: Db, user: CustomerViewer):
    row = db.get(Inquiry, inquiry_id)
    if row is None:
        raise NotFound("Message not found.")
    row.handled_at = row.handled_at or datetime.now(UTC)
    audit.record(db, user=user, action="inquiry.handled", entity_type="inquiry", entity_id=row.id)


def open_inquiries(db) -> int:
    return db.scalar(select(func.count()).select_from(Inquiry).where(Inquiry.handled_at.is_(None)))
