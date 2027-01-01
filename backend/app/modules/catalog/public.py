"""What other modules may use from the catalog: facts about parts, never the tables."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.modules.catalog.models import Part


@dataclass(frozen=True)
class PartInfo:
    id: int
    sku: str
    slug: str
    name: str
    brand: str | None
    condition: str
    price_cents: int
    core_charge_cents: int
    weight_oz: int
    dims_in: tuple[int, int, int] | None
    pickup_only: bool
    on_sale: bool
    thumb_key: str | None


def _info(p: Part) -> PartInfo:
    dims = (p.length_in, p.width_in, p.height_in)
    return PartInfo(
        id=p.id, sku=p.sku, slug=p.slug, name=p.name, brand=p.brand, condition=p.condition,
        price_cents=p.price_cents, core_charge_cents=p.core_charge_cents, weight_oz=p.weight_oz,
        dims_in=dims if all(dims) else None, pickup_only=p.pickup_only,
        on_sale=p.status == "active", thumb_key=p.photos[0].thumb_key if p.photos else None,
    )  # fmt: skip


class Catalog:
    def __init__(self, db: Session):
        self.db = db

    def parts(self, part_ids: list[int]) -> dict[int, PartInfo]:
        rows = self.db.scalars(
            select(Part).where(Part.id.in_(part_ids)).options(selectinload(Part.photos))
        )
        return {p.id: _info(p) for p in rows}


def page_data(db: Session, slug: str) -> dict | None:
    """Everything the server-rendered product page shows, or None if it's not on sale."""
    from app.modules.catalog.search import public_part

    return public_part(db, slug)


def sitemap(db: Session) -> list[tuple[str, str]]:
    rows = db.execute(
        select(Part.slug, Part.updated_at)
        .where(Part.status == "active")
        .order_by(Part.id)
        .limit(49000)
    )
    return [(slug, at.date().isoformat()) for slug, at in rows]


__all__ = ["Catalog", "PartInfo", "page_data", "sitemap"]
