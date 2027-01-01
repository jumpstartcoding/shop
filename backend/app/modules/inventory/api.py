from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core import audit
from app.core.errors import NotFound
from app.core.schemas import Cents, OptEmail, ORMModel, Required, Text
from app.db import Db
from app.modules.identity.public import CatalogEditor, Permission, StockEditor, User, can
from app.modules.inventory.models import StockMovement, Vendor
from app.modules.inventory.public import Inventory, Receipt

router = APIRouter(tags=["inventory"])

Quantity = Annotated[int, Field(ge=1, le=100_000)]


class ReceiveLine(BaseModel):
    part_id: int
    quantity: Quantity
    unit_cost_cents: Cents


class ReceiveIn(BaseModel):
    lines: Annotated[list[ReceiveLine], Field(min_length=1, max_length=200)]
    vendor_id: int | None = None
    note: Text(300) = None


class CountIn(BaseModel):
    counted: Annotated[int, Field(ge=0, le=100_000)]
    note: Required(300)


class VendorIn(BaseModel):
    name: Required(120)
    phone: Text(40) = None
    email: OptEmail = None
    website: Text(300) = None
    account_number: Text(80) = None
    notes: Text(2000) = None
    archived: bool = False


class VendorOut(ORMModel):
    id: int
    name: str
    phone: str | None
    email: str | None
    website: str | None
    account_number: str | None
    notes: str | None
    archived: bool = False


@router.post("/stock/receive", status_code=204)
def receive(data: ReceiveIn, db: Db, user: StockEditor):
    Inventory(db).receive(
        [Receipt(**line.model_dump()) for line in data.lines],
        user_id=user.id,
        vendor_id=data.vendor_id,
        note=data.note,
    )
    audit.record(
        db,
        user=user,
        action="stock.received",
        entity_type="stock",
        entity_id=None,
        details={"lines": len(data.lines), "units": sum(x.quantity for x in data.lines)},
    )


@router.post("/stock/{part_id}/count")
def count(part_id: int, data: CountIn, db: Db, user: StockEditor):
    change = Inventory(db).count(part_id, data.counted, data.note, user.id)
    if change:
        audit.record(
            db,
            user=user,
            action="stock.counted",
            entity_type="part",
            entity_id=part_id,
            details={"change": change, "note": data.note},
        )
    return {"change": change}


@router.get("/stock/{part_id}/movements")
def movements(part_id: int, db: Db, user: CatalogEditor):
    rows = db.execute(
        select(StockMovement, User.name, Vendor.name)
        .outerjoin(User, User.id == StockMovement.user_id)
        .outerjoin(Vendor, Vendor.id == StockMovement.vendor_id)
        .where(StockMovement.part_id == part_id)
        .order_by(StockMovement.id.desc())
        .limit(100)
    )
    costs = can(user.role, Permission.COSTS_VIEW)
    return [
        {
            "id": m.id, "kind": m.kind, "quantity": m.quantity, "on_hand_after": m.on_hand_after,
            "note": m.note, "order_id": m.order_id, "created_at": m.created_at, "user": who,
            "vendor": vendor, "unit_cost_cents": m.unit_cost_cents if costs else None,
        }
        for m, who, vendor in rows
    ]  # fmt: skip


def _vendor_out(v: Vendor) -> VendorOut:
    out = VendorOut.model_validate(v)
    out.archived = v.archived_at is not None
    return out


@router.get("/vendors", response_model=list[VendorOut])
def vendors(db: Db, _: StockEditor):
    return [_vendor_out(v) for v in db.scalars(select(Vendor).order_by(Vendor.name))]


def _save_vendor(db, vendor: Vendor, data: VendorIn) -> VendorOut:
    for k, v in data.model_dump(exclude={"archived"}).items():
        setattr(vendor, k, v)
    if data.archived != (vendor.archived_at is not None):
        vendor.archived_at = datetime.now(UTC) if data.archived else None
    db.add(vendor)
    db.flush()
    return _vendor_out(vendor)


@router.post("/vendors", response_model=VendorOut, status_code=201)
def add_vendor(data: VendorIn, db: Db, _: StockEditor):
    return _save_vendor(db, Vendor(), data)


@router.put("/vendors/{vendor_id}", response_model=VendorOut)
def edit_vendor(vendor_id: int, data: VendorIn, db: Db, _: StockEditor):
    vendor = db.get(Vendor, vendor_id)
    if vendor is None:
        raise NotFound("Supplier not found.")
    return _save_vendor(db, vendor, data)
