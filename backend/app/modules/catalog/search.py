"""Shoppers' side of the catalog: search, vehicle lists, product details. Reads only, and
never returns costs, suppliers, or shelf locations."""

from dataclasses import dataclass

from sqlalchemy import and_, case, exists, func, literal, or_, select
from sqlalchemy.orm import Session, selectinload

from app.modules.catalog.domain import key, read_query, write_fits
from app.modules.catalog.models import Category, Fitment, Part, PartNumber, PartPhoto
from app.modules.inventory.public import Inventory, available_sql

PAGE_SIZE = 24
SHOWN_STOCK = 10  # shoppers see "10+" rather than our exact stock


@dataclass
class Filters:
    q: str | None = None
    category: str | None = None
    brand: str | None = None
    condition: str | None = None
    year: int | None = None
    make: str | None = None
    model: str | None = None
    engine: str | None = None
    in_stock: bool = False
    min_cents: int | None = None
    max_cents: int | None = None
    sort: str = "best"
    page: int = 1


def _fits(f: Filters):
    """Parts that fit the vehicle, plus parts that fit anything."""
    conds = [Fitment.part_id == Part.id]
    if f.year:
        conds += [Fitment.year_from <= f.year, Fitment.year_to >= f.year]
    if f.make:
        conds.append(Fitment.make_key == key(f.make))
    if f.model:
        conds.append(Fitment.model_key == key(f.model))
    if f.engine:
        conds.append(or_(Fitment.engine.is_(None), func.lower(Fitment.engine) == f.engine.lower()))
    return or_(Part.universal, exists().where(and_(*conds)))


def _matching(f: Filters):
    """(where clauses, relevance expression) for the words and the vehicle."""
    where = [Part.status == "active"]
    if f.year or f.make or f.model:
        where.append(_fits(f))
    query = read_query(f.q)
    if not (query.words or query.year):
        return where, literal(0)
    number_hit = exists().where(
        PartNumber.part_id == Part.id,
        PartNumber.number_key.startswith(query.number, autoescape=True),
    )
    exact = exists().where(PartNumber.part_id == Part.id, PartNumber.number_key == query.number)
    sku_hit = func.lower(Part.sku) == (f.q or "").strip().lower()
    by_words = []
    rank = literal(0.0)
    if query.words:
        ts = func.to_tsquery("english", " & ".join(f"{w}:*" for w in query.words))
        by_words.append(Part.search.op("@@")(ts))
        rank = func.ts_rank(Part.search, ts)
    if query.year:
        by_words.append(_fits(Filters(year=query.year)))
    hits = [and_(*by_words), sku_hit]
    if len(query.number) >= 3:
        hits.append(number_hit)
    where.append(or_(*hits))
    return where, case((or_(sku_hit, exact), 10.0), (number_hit, 5.0), else_=rank)


def card(p: Part, available: int) -> dict:
    return {
        "id": p.id, "sku": p.sku, "slug": p.slug, "name": p.name, "brand": p.brand,
        "condition": p.condition, "grade": p.grade, "price_cents": p.price_cents,
        "compare_at_cents": p.compare_at_cents, "core_charge_cents": p.core_charge_cents,
        "universal": p.universal, "pickup_only": p.pickup_only,
        "available": min(available, SHOWN_STOCK),
        "part_number": next((n.number for n in p.numbers if n.kind == "main"), None),
        "thumb_url": f"/{p.photos[0].thumb_key}" if p.photos else None,
    }  # fmt: skip


_CARD = (selectinload(Part.photos), selectinload(Part.numbers))


def search(db: Session, f: Filters) -> dict:
    base, relevance = _matching(f)
    where = list(base)
    if f.category:
        where.append(Part.category.has(Category.slug == f.category))
    if f.brand:
        where.append(Part.brand == f.brand)
    if f.condition:
        where.append(Part.condition == f.condition)
    if f.min_cents is not None:
        where.append(Part.price_cents >= f.min_cents)
    if f.max_cents is not None:
        where.append(Part.price_cents <= f.max_cents)
    if f.in_stock:
        where.append(available_sql(Part.id) > 0)

    order = {
        "price_low": (Part.price_cents, Part.id),
        "price_high": (Part.price_cents.desc(), Part.id),
        "newest": (Part.created_at.desc(), Part.id.desc()),
    }.get(f.sort) or (
        (available_sql(Part.id) > 0).desc(),
        relevance.desc(),
        Part.created_at.desc(),
        Part.id,
    )

    total = db.scalar(select(func.count()).select_from(Part).where(*where))
    rows = db.scalars(
        select(Part)
        .where(*where)
        .options(*_CARD)
        .order_by(*order)
        .limit(PAGE_SIZE)
        .offset((f.page - 1) * PAGE_SIZE)
    ).all()
    stock = Inventory(db).available([p.id for p in rows])

    def facet(column, label=None):
        return db.execute(
            select(column, *([label] if label is not None else []), func.count())
            .select_from(Part)
            .outerjoin(Category, Category.id == Part.category_id)
            .where(*base, column.is_not(None))
            .group_by(column, *([label] if label is not None else []))
            .order_by(func.count().desc(), column)
            .limit(40)
        ).all()

    return {
        "items": [card(p, stock[p.id]) for p in rows],
        "total": total, "page": f.page, "pages": -(-total // PAGE_SIZE),
        "facets": {
            "categories": [{"value": s, "label": n, "count": c} for s, n, c in facet(Category.slug, Category.name)],
            "brands": [{"value": b, "label": b, "count": c} for b, c in facet(Part.brand)],
            "conditions": [{"value": v, "label": v, "count": c} for v, c in facet(Part.condition)],
        },
    }  # fmt: skip


def public_part(db: Session, slug: str) -> dict | None:
    p = db.scalar(
        select(Part)
        .where(Part.slug == slug, Part.status == "active")
        .options(*_CARD, selectinload(Part.fitments), selectinload(Part.category))
    )
    if p is None:
        return None
    stock = Inventory(db).available([p.id])[p.id]
    return card(p, stock) | {
        "description": p.description,
        "condition_note": p.condition_note,
        "warranty_months": p.warranty_months,
        "weight_oz": p.weight_oz,
        "category": {"name": p.category.name, "slug": p.category.slug} if p.category else None,
        "cross_numbers": [n.number for n in p.numbers if n.kind == "cross"],
        "photos": [
            {"url": f"/{x.full_key}", "thumb_url": f"/{x.thumb_key}", "width": x.width, "height": x.height}
            for x in p.photos
        ],
        "fitments": [
            {
                "year_from": x.year_from, "year_to": x.year_to, "make": x.make, "model": x.model,
                "engine": x.engine, "notes": x.notes,
            }
            for x in p.fitments
        ],
        "fits_text": write_fits(p.fitments),
        "related": related(db, p),
    }  # fmt: skip


def related(db: Session, p: Part, limit: int = 4) -> list[dict]:
    if p.category_id is None:
        return []
    rows = db.scalars(
        select(Part)
        .where(Part.category_id == p.category_id, Part.id != p.id, Part.status == "active", available_sql(Part.id) > 0)
        .options(*_CARD).order_by(Part.created_at.desc()).limit(limit)
    ).all()  # fmt: skip
    stock = Inventory(db).available([r.id for r in rows])
    return [card(r, stock[r.id]) for r in rows]


def home(db: Session) -> dict:
    counts = db.execute(
        select(Category.slug, Category.name, func.count(Part.id))
        .join(Part, and_(Part.category_id == Category.id, Part.status == "active"))
        .group_by(Category.id)
        .order_by(Category.position, Category.name)
    )
    newest = db.scalars(
        select(Part)
        .where(Part.status == "active", available_sql(Part.id) > 0)
        .options(*_CARD)
        .order_by(Part.created_at.desc())
        .limit(8)
    ).all()
    stock = Inventory(db).available([p.id for p in newest])
    photo = dict(
        db.execute(
            select(Category.slug, func.min(PartPhoto.thumb_key))
            .join(Part, Part.category_id == Category.id)
            .join(PartPhoto, PartPhoto.part_id == Part.id)
            .where(Part.status == "active")
            .group_by(Category.slug)
        ).all()
    )
    return {
        "categories": [
            {"slug": s, "name": n, "count": c, "thumb_url": f"/{photo[s]}" if s in photo else None}
            for s, n, c in counts
        ],
        "newest": [card(p, stock[p.id]) for p in newest],
    }


def vehicle_choices(db: Session, year: int | None, make: str | None, model: str | None) -> list:
    """The next list in year > make > model > engine, from vehicles we have parts for."""
    live = select(Fitment).join(Part, Part.id == Fitment.part_id).where(Part.status == "active")
    if year is None:
        spans = db.execute(live.with_only_columns(Fitment.year_from, Fitment.year_to).distinct())
        return sorted({y for a, b in spans for y in range(a, b + 1)}, reverse=True)
    live = live.where(Fitment.year_from <= year, Fitment.year_to >= year)
    column = Fitment.make
    if make:
        live, column = live.where(Fitment.make_key == key(make)), Fitment.model
    if make and model:
        live, column = live.where(Fitment.model_key == key(model)), Fitment.engine
    found: dict[str, str] = {}
    for v in db.scalars(live.with_only_columns(column).distinct().order_by(column)):
        if v:
            found.setdefault(key(v), v)
    return list(found.values())
