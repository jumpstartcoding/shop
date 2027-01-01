"""Catalog routes. /public/* is for shoppers; the rest needs a staff role."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.core import ratelimit, vin
from app.core.errors import AppError, Conflict, NotFound
from app.core.schemas import Required, like, slugify
from app.db import Db
from app.modules.catalog import search as shop
from app.modules.catalog.csv_io import COLUMNS, CsvImport, export_csv
from app.modules.catalog.domain import CONDITIONS, STATUSES, VIN, key, tidy_make
from app.modules.catalog.models import Category, Part, PartNumber
from app.modules.catalog.schemas import PartIn
from app.modules.catalog.service import PartEditor
from app.modules.identity.public import (
    CatalogEditor,
    CurrentUser,
    Permission,
    can,
    client_ip,
)
from app.modules.inventory.public import Inventory, StockLevel, available_sql

router = APIRouter(tags=["catalog"])
_CACHED = "public, max-age=30, s-maxage=60, stale-while-revalidate=600"

Word = Annotated[str | None, Query(max_length=120)]
Year = Annotated[int | None, Query(ge=1900, le=2100)]


# ------------------------------------------------------------------ shoppers


def _filters(
    q: Word = None, category: Word = None, brand: Word = None,
    condition: Literal[CONDITIONS] | None = None,
    year: Year = None, make: Word = None, model: Word = None, engine: Word = None,
    in_stock: bool = False,
    min_cents: Annotated[int | None, Query(ge=0, le=100_000_000)] = None,
    max_cents: Annotated[int | None, Query(ge=0, le=100_000_000)] = None,
    sort: Literal["best", "price_low", "price_high", "newest"] = "best",
    page: Annotated[int, Query(ge=1, le=500)] = 1,
) -> shop.Filters:  # fmt: skip
    return shop.Filters(
        q,
        category,
        brand,
        condition,
        year,
        make,
        model,
        engine,
        in_stock,
        min_cents,
        max_cents,
        sort,
        page,
    )


@router.get("/public/catalog/home")
def home(db: Db, response: Response):
    response.headers["Cache-Control"] = _CACHED
    return shop.home(db)


@router.get("/public/catalog/parts")
def search_parts(db: Db, response: Response, filters: Annotated[shop.Filters, Depends(_filters)]):
    response.headers["Cache-Control"] = _CACHED
    return shop.search(db, filters)


@router.get("/public/catalog/parts/{slug}")
def public_part(slug: str, db: Db, response: Response):
    part = shop.public_part(db, slug)
    if part is None:
        raise NotFound("That part isn't for sale anymore.")
    response.headers["Cache-Control"] = _CACHED
    return part


@router.get("/public/catalog/vehicles")
def vehicles(db: Db, response: Response, year: Year = None, make: Word = None, model: Word = None):
    response.headers["Cache-Control"] = _CACHED
    return shop.vehicle_choices(db, year, make, model)


@router.get("/public/vin/{number}")
def decode_vin(number: str, request: Request, db: Db):
    number = number.strip().upper()
    if not VIN.match(number):
        raise AppError("A VIN has 17 letters and numbers, without I, O, or Q.", status_code=422)
    ratelimit.hit(db, "vin", client_ip(request), 30)
    found = vin.decode(number)
    found["make"] = tidy_make(found["make"]) if found["make"] else None
    return {k: found[k] for k in ("year", "make", "model", "trim", "engine")}


# ------------------------------------------------------------------ staff


def _staff_row(p: Part, level: dict, costs: bool) -> dict:
    return shop.card(p, 0) | {
        "status": p.status,
        "on_hand": level["on_hand"],
        "reserved": level["reserved"],
        "available": level["available"],
        "bin": level["bin"],
        "reorder_at": level["reorder_at"],
        "category": p.category.name if p.category else None,
        "average_cost_cents": level["average_cost_cents"] if costs else None,
    }


def _staff_part(db, p: Part, user) -> dict:
    costs = can(user.role, Permission.COSTS_VIEW)
    fields = {k: getattr(p, k) for k in PartIn.model_fields if hasattr(p, k)}
    return fields | _staff_row(p, Inventory(db).levels([p.id])[p.id], costs) | {
        "cross_numbers": [n.number for n in p.numbers if n.kind == "cross"],
        "fitments": [
            {
                "year_from": f.year_from, "year_to": f.year_to, "make": f.make, "model": f.model,
                "engine": f.engine, "notes": f.notes,
            }
            for f in p.fitments
        ],
        "photos": [{"id": x.id, "url": f"/{x.full_key}", "thumb_url": f"/{x.thumb_key}"} for x in p.photos],
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }  # fmt: skip


@router.get("/parts")
def list_parts(
    db: Db, user: CurrentUser, q: Word = None, status: Literal[STATUSES] | None = None,
    stock: Literal["out", "low"] | None = None, category_id: int | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
):  # fmt: skip
    where = [Part.status == status] if status else [Part.status != "archived"]
    if category_id:
        where.append(Part.category_id == category_id)
    if q and q.strip():
        term = like(q.strip())
        number = Part.numbers.any(PartNumber.number_key.contains(key(q), autoescape=True))
        where.append(
            or_(
                Part.name.ilike(term),
                Part.sku.ilike(term),
                Part.brand.ilike(term),
                *([number] if key(q) else []),
            )
        )
    left = available_sql(Part.id)
    if stock == "out":
        where.append(left <= 0)
    elif stock == "low":
        where.append(
            Part.id.in_(
                select(StockLevel.part_id).where(
                    StockLevel.reorder_at.is_not(None),
                    left <= StockLevel.reorder_at,
                    StockLevel.part_id == Part.id,
                )
            )
        )
    total = db.scalar(select(func.count()).select_from(Part).where(*where))
    rows = db.scalars(
        select(Part).where(*where).order_by(Part.updated_at.desc(), Part.id.desc())
        .options(selectinload(Part.photos), selectinload(Part.numbers), selectinload(Part.category))
        .limit(50).offset((page - 1) * 50)
    ).all()  # fmt: skip
    levels = Inventory(db).levels([p.id for p in rows])
    costs = can(user.role, Permission.COSTS_VIEW)
    return {
        "items": [_staff_row(p, levels[p.id], costs) for p in rows],
        "total": total,
        "pages": -(-total // 50),
    }


@router.get("/parts/export.csv")
def export(db: Db, user: CatalogEditor):
    return Response(
        export_csv(db, costs=can(user.role, Permission.COSTS_VIEW)),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="parts.csv"'},
    )


@router.get("/parts/import-template.csv")
def template(_: CatalogEditor):
    example = {
        "sku": "BRK-1001", "name": "Front brake pads", "brand": "Brembo", "part_number": "P28078N",
        "cross_numbers": "45022-TBA-A00, D1578", "category": "Brakes", "condition": "new",
        "status": "active", "price": "54.99", "cost": "28.50", "quantity": "6", "weight_lb": "4.5",
        "fits": "2016-2021 Honda Civic; 2019 Acura ILX", "bin": "A-12", "reorder_at": "2",
    }  # fmt: skip
    line = ",".join(f'"{example.get(c, "")}"' for c in COLUMNS)
    return Response(
        ",".join(COLUMNS) + "\r\n" + line + "\r\n",
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="parts-template.csv"'},
    )


class ImportIn(BaseModel):
    csv: Annotated[str, Field(min_length=1, max_length=4_000_000)]
    dry_run: bool = True


@router.post("/parts/import")
def import_parts(data: ImportIn, db: Db, user: CatalogEditor):
    return CsvImport(db, user).run(data.csv, dry_run=data.dry_run)


@router.get("/parts/{part_id}")
def read_part(part_id: int, db: Db, user: CurrentUser):
    return _staff_part(db, PartEditor(db).get(part_id), user)


@router.post("/parts", status_code=201)
def create_part(data: PartIn, db: Db, user: CatalogEditor):
    return _staff_part(db, PartEditor(db).create(data, user), user)


@router.put("/parts/{part_id}")
def update_part(part_id: int, data: PartIn, db: Db, user: CatalogEditor):
    editor = PartEditor(db)
    return _staff_part(db, editor.update(editor.get(part_id), data, user), user)


@router.post("/parts/{part_id}/photos", status_code=201)
async def add_photo(part_id: int, request: Request, db: Db, user: CatalogEditor):
    raw = await request.body()
    ctype = request.headers.get("content-type")

    def save():
        editor = PartEditor(db)
        photo = editor.add_photo(editor.get(part_id), raw, ctype)
        return {"id": photo.id, "url": f"/{photo.full_key}", "thumb_url": f"/{photo.thumb_key}"}

    return await run_in_threadpool(save)


class PhotoOrder(BaseModel):
    photo_ids: Annotated[list[int], Field(max_length=50)]


@router.put("/parts/{part_id}/photos", status_code=204)
def arrange_photos(part_id: int, data: PhotoOrder, db: Db, user: CatalogEditor):
    editor = PartEditor(db)
    editor.arrange_photos(editor.get(part_id), data.photo_ids)


class CategoryIn(BaseModel):
    name: Required(80)
    position: int = 0


@router.get("/categories")
def categories(db: Db, _: CurrentUser):
    rows = db.execute(
        select(Category, func.count(Part.id)).outerjoin(Part, Part.category_id == Category.id)
        .group_by(Category.id).order_by(Category.position, Category.name)
    )  # fmt: skip
    return [
        {"id": c.id, "name": c.name, "slug": c.slug, "position": c.position, "parts": n}
        for c, n in rows
    ]


def _free_name(db, name: str, category_id: int | None):
    other = db.scalar(
        select(Category.id).where(
            or_(func.lower(Category.name) == name.lower(), Category.slug == slugify(name))
        )
    )
    if other and other != category_id:
        raise Conflict("There's already a category with that name.")


@router.post("/categories", status_code=201)
def add_category(data: CategoryIn, db: Db, _: CatalogEditor):
    _free_name(db, data.name, None)
    c = Category(name=data.name, slug=slugify(data.name), position=data.position)
    db.add(c)
    db.flush()
    return {"id": c.id, "name": c.name, "slug": c.slug, "position": c.position, "parts": 0}


@router.put("/categories/{category_id}", status_code=204)
def edit_category(category_id: int, data: CategoryIn, db: Db, _: CatalogEditor):
    c = db.get(Category, category_id)
    if c is None:
        raise NotFound("Category not found.")
    _free_name(db, data.name, category_id)
    c.name, c.position = data.name, data.position
    db.flush()
    editor = PartEditor(db)
    for part in db.scalars(select(Part).where(Part.category_id == c.id)):
        editor.index(part)


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: int, db: Db, _: CatalogEditor):
    c = db.get(Category, category_id)
    if c:
        db.delete(c)
