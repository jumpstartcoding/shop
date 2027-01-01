"""Staff side of the catalog: creating and editing parts."""

from sqlalchemy import func, literal_column, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import Conflict, NotFound
from app.core.numbering import next_value
from app.core.photos import process_photo
from app.core.schemas import slugify
from app.core.storage import get_storage, new_key
from app.modules.catalog.domain import key, tidy_make
from app.modules.catalog.models import Category, Fitment, Part, PartNumber, PartPhoto
from app.modules.catalog.schemas import PartIn
from app.modules.inventory.public import Inventory

MAX_PHOTOS = 12
_RELATED = {"sku", "part_number", "cross_numbers", "fitments", "bin", "reorder_at"}
_AUDITED = ("price_cents", "status", "name")


class PartEditor:
    def __init__(self, db: Session, inventory: Inventory | None = None):
        self.db = db
        self.inventory = inventory or Inventory(db)

    def get(self, part_id: int) -> Part:
        part = self.db.get(Part, part_id)
        if part is None:
            raise NotFound("Part not found.")
        return part

    def create(self, data: PartIn, user) -> Part:
        part = Part(sku=data.sku or self._next_sku(), name=data.name)
        part.slug = self._free_slug(data)
        self._check_sku(part.sku, None)
        self.db.add(part)
        self._apply(part, data)
        audit.record(
            self.db,
            user=user,
            action="part.created",
            entity_type="part",
            entity_id=part.id,
            details={"sku": part.sku},
        )
        return part

    def update(self, part: Part, data: PartIn, user) -> Part:
        """The web address never changes, so links and search engines keep working."""
        if data.sku and data.sku != part.sku:
            self._check_sku(data.sku, part.id)
            part.sku = data.sku
        before = {k: getattr(part, k) for k in _AUDITED}
        self._apply(part, data)
        delta = audit.diff(before, {k: getattr(part, k) for k in _AUDITED})
        if delta:
            audit.record(
                self.db,
                user=user,
                action="part.updated",
                entity_type="part",
                entity_id=part.id,
                details=delta,
            )
        return part

    def _apply(self, part: Part, data: PartIn) -> None:
        for field, value in data.model_dump(exclude=_RELATED).items():
            setattr(part, field, value)
        self._set_numbers(part, data)
        self._set_fitments(part, data)
        self.db.flush()
        self.inventory.set_details(part.id, bin=data.bin, reorder_at=data.reorder_at)
        self.index(part)

    def _set_numbers(self, part: Part, data: PartIn) -> None:
        wanted: dict[str, tuple[str, str]] = {}
        if data.part_number:
            wanted[key(data.part_number)] = ("main", data.part_number)
        for n in data.cross_numbers:
            if key(n):
                wanted.setdefault(key(n), ("cross", n))
        have = {n.number_key: n for n in part.numbers}
        for k, row in have.items():
            if k not in wanted:
                part.numbers.remove(row)
        for k, (kind, number) in wanted.items():
            if k in have:
                have[k].kind, have[k].number = kind, number
            else:
                part.numbers.append(PartNumber(kind=kind, number=number, number_key=k))

    def _set_fitments(self, part: Part, data: PartIn) -> None:
        wanted = {}
        for f in data.fitments:
            make = tidy_make(f.make)
            wanted[(f.year_from, f.year_to, make, f.model, f.engine, f.notes)] = None
        have = {
            (f.year_from, f.year_to, f.make, f.model, f.engine, f.notes): f for f in part.fitments
        }
        for k, row in have.items():
            if k not in wanted:
                part.fitments.remove(row)
        for k in wanted:
            if k not in have:
                year_from, year_to, make, model, engine, notes = k
                part.fitments.append(
                    Fitment(
                        year_from=year_from,
                        year_to=year_to,
                        make=make,
                        model=model,
                        make_key=key(make),
                        model_key=key(model),
                        engine=engine,
                        notes=notes,
                    )
                )

    def index(self, part: Part) -> None:
        """Rebuild the search words. Names and numbers count most, then brand and category,
        then vehicles, then the description."""
        category = self.db.get(Category, part.category_id) if part.category_id else None
        numbers = " ".join(f"{n.number} {n.number_key}" for n in part.numbers)
        vehicles = " ".join(
            sorted({f"{f.make} {f.model} {f.model_key} {f.engine or ''}" for f in part.fitments})
        )
        texts = [
            ("A", f"{part.name} {part.sku} {numbers}"),
            ("B", f"{part.brand or ''} {category.name if category else ''} {part.condition}"),
            ("C", vehicles),
            ("D", part.description or ""),
        ]
        vector = None
        for weight, text in texts:
            piece = func.setweight(
                func.to_tsvector("english", text[:50000]), literal_column(f"'{weight}'")
            )
            vector = piece if vector is None else vector.op("||")(piece)
        part.search = vector
        self.db.flush()

    def _next_sku(self) -> str:
        while True:
            sku = f"P{next_value(self.db, 'part'):05d}"
            if not self.db.scalar(select(Part.id).where(Part.sku == sku)):
                return sku

    def _check_sku(self, sku: str, part_id: int | None) -> None:
        other = self.db.scalar(select(Part.id).where(func.lower(Part.sku) == sku.lower()))
        if other and other != part_id:
            raise Conflict(f"Another part already uses the SKU {sku}.")

    def _free_slug(self, data: PartIn) -> str:
        base = slugify(" ".join(filter(None, (data.brand, data.name, data.part_number))), "part")
        slug, n = base, 1
        while self.db.scalar(select(Part.id).where(Part.slug == slug)):
            n += 1
            slug = f"{base}-{n}"
        return slug

    # ------------------------------------------------------------------ photos

    def add_photo(self, part: Part, raw: bytes, content_type: str | None) -> PartPhoto:
        if len(part.photos) >= MAX_PHOTOS:
            raise Conflict(f"A part can have up to {MAX_PHOTOS} photos.")
        processed = process_photo(raw, content_type)
        full, thumb = new_key("media/parts", "jpg"), new_key("media/parts", "jpg")
        get_storage().put(full, processed.full, "image/jpeg")
        get_storage().put(thumb, processed.thumb, "image/jpeg")
        photo = PartPhoto(
            position=max((p.position for p in part.photos), default=-1) + 1,
            full_key=full,
            thumb_key=thumb,
            width=processed.width,
            height=processed.height,
        )
        part.photos.append(photo)
        self.db.flush()
        return photo

    def arrange_photos(self, part: Part, photo_ids: list[int]) -> None:
        """Keep these photos in this order; drop the rest. The files stay in storage, since
        old orders still show them."""
        by_id = {p.id: p for p in part.photos}
        if not set(photo_ids) <= set(by_id):
            raise NotFound("Photo not found.")
        for position, photo_id in enumerate(photo_ids):
            by_id[photo_id].position = position
        for photo_id, photo in by_id.items():
            if photo_id not in photo_ids:
                part.photos.remove(photo)
        self.db.flush()
        self.db.expire(part, ["photos"])
