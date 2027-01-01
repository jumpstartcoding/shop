"""Spreadsheet import and export. Import is all or nothing, with a dry run first."""

import csv
import io
from decimal import Decimal, InvalidOperation

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.schemas import slugify
from app.modules.catalog.domain import key, parse_fits, write_fits
from app.modules.catalog.models import Category, Part
from app.modules.catalog.schemas import FitIn, PartIn
from app.modules.catalog.service import PartEditor
from app.modules.inventory.public import Inventory, Receipt

MAX_ROWS = 1000
COLUMNS = [
    "sku", "name", "brand", "part_number", "cross_numbers", "category", "condition", "grade",
    "condition_note", "status", "price", "compare_at", "core_charge", "cost", "quantity",
    "weight_lb", "length_in", "width_in", "height_in", "fits", "universal", "pickup_only",
    "warranty_months", "bin", "reorder_at", "description",
]  # fmt: skip


class RowError(ValueError):
    pass


def _money(row: dict, col: str) -> int | None:
    raw = row.get(col, "").replace("$", "").replace(",", "")
    if not raw:
        return None
    try:
        cents = Decimal(raw) * 100
    except InvalidOperation:
        raise RowError(f'{col}: "{raw}" isn\'t an amount.') from None
    if cents != cents.to_integral_value() or cents < 0:
        raise RowError(f"{col}: use dollars and cents, like 24.99.")
    return int(cents)


def _number(row: dict, col: str) -> Decimal | None:
    raw = row.get(col, "")
    if not raw:
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        raise RowError(f'{col}: "{raw}" isn\'t a number.') from None


def _whole(row: dict, col: str) -> int | None:
    n = _number(row, col)
    if n is None:
        return None
    if n != n.to_integral_value():
        raise RowError(f"{col}: use a whole number.")
    return int(n)


def _yes(row: dict, col: str) -> bool:
    return row.get(col, "").lower() in ("yes", "y", "true", "1", "x")


def _existing_values(db: Session, part: Part) -> dict:
    """A file that leaves a column out keeps what the part already has."""
    level = Inventory(db).levels([part.id])[part.id]
    data = {
        c.key: getattr(part, c.key) for c in Part.__table__.columns if c.key in PartIn.model_fields
    }
    return data | {
        "part_number": next((n.number for n in part.numbers if n.kind == "main"), None),
        "cross_numbers": [n.number for n in part.numbers if n.kind == "cross"],
        "fitments": [
            FitIn.model_validate(f, from_attributes=True).model_dump() for f in part.fitments
        ],
        "bin": level["bin"],
        "reorder_at": level["reorder_at"],
    }


class CsvImport:
    def __init__(self, db: Session, user):
        self.db, self.user = db, user
        self.editor = PartEditor(db)
        self.inventory = Inventory(db)
        self.categories = {c.name.lower(): c for c in db.scalars(select(Category))}

    def run(self, text: str, *, dry_run: bool) -> dict:
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        header = [(h or "").strip().lower().replace(" ", "_") for h in reader.fieldnames or []]
        errors: list[dict] = []
        unknown = [h for h in header if h and h not in COLUMNS]
        if "name" not in header and "sku" not in header:
            errors.append(
                {
                    "row": 1,
                    "message": "The first line must name the columns, including sku or name.",
                }
            )
            return self._result(0, 0, errors, unknown, saved=False)
        reader.fieldnames = header
        created = updated = 0
        savepoint = self.db.begin_nested()
        for n, raw in enumerate(reader, start=2):
            if n > MAX_ROWS + 1:
                errors.append({"row": n, "message": f"Import up to {MAX_ROWS} parts at a time."})
                break
            row = {k: (v or "").strip() for k, v in raw.items() if k and not isinstance(v, list)}
            if not any(row.values()):
                continue
            try:
                # A row that breaks a database rule must not poison the rows after it.
                with self.db.begin_nested():
                    is_new = self._row(row, set(header))
                created += is_new
                updated += not is_new
            except ValidationError as exc:
                e = exc.errors()[0]
                where = ".".join(str(x) for x in e["loc"])
                message = e["msg"].removeprefix("Value error, ")
                errors.append({"row": n, "message": f"{where}: {message}" if where else message})
            except ValueError as exc:
                errors.append({"row": n, "message": str(exc)})
            except Exception as exc:
                errors.append(
                    {"row": n, "message": getattr(exc, "message", "This row couldn't be saved.")}
                )
            if len(errors) >= 50:
                break
        if dry_run or errors:
            savepoint.rollback()
        else:
            savepoint.commit()
        return self._result(created, updated, errors, unknown, saved=not (dry_run or errors))

    @staticmethod
    def _result(created, updated, errors, unknown, *, saved):
        return {
            "created": created, "updated": updated, "errors": errors,
            "ignored_columns": unknown, "saved": saved,
        }  # fmt: skip

    def _row(self, row: dict, columns: set[str]) -> bool:
        sku = row.get("sku")
        part = None
        if sku:
            part = self.db.scalar(select(Part).where(func.lower(Part.sku) == sku.lower()))
        values = _existing_values(self.db, part) if part else {}
        for col in ("sku", "name", "brand", "part_number", "condition_note", "bin", "description"):
            if col in columns and (row[col] or part):
                values[col] = row[col] or None
        for col, field in (("condition", "condition"), ("status", "status")):
            if row.get(col):
                values[field] = row[col].lower()
        if "grade" in columns:
            values["grade"] = row["grade"].upper() or None
        for col, field in (
            ("price", "price_cents"), ("compare_at", "compare_at_cents"), ("core_charge", "core_charge_cents")
        ):  # fmt: skip
            if col in columns and (_money(row, col) is not None or col == "compare_at"):
                values[field] = _money(row, col)
        for col in ("length_in", "width_in", "height_in", "reorder_at"):
            if col in columns:
                values[col] = _whole(row, col)
        if row.get("warranty_months"):
            values["warranty_months"] = _whole(row, "warranty_months")
        if row.get("weight_lb"):
            values["weight_oz"] = round(_number(row, "weight_lb") * 16)
        for col in ("universal", "pickup_only"):
            if col in columns:
                values[col] = _yes(row, col)
        if "cross_numbers" in columns:
            values["cross_numbers"] = [
                x.strip() for x in row["cross_numbers"].replace(";", ",").split(",") if key(x)
            ]
        if "fits" in columns:
            values["fitments"] = [f.__dict__ for f in parse_fits(row["fits"])]
        if row.get("category"):
            values["category_id"] = self._category(row["category"]).id

        data = PartIn.model_validate(values)
        cost, quantity = _money(row, "cost") or 0, _whole(row, "quantity") or 0
        if quantity < 0:
            raise RowError("quantity: can't be negative.")
        if part:
            self.editor.update(part, data, self.user)
            return False
        part = self.editor.create(data, self.user)
        if quantity:
            self.inventory.receive(
                [Receipt(part.id, quantity, cost)], user_id=self.user.id, note="Spreadsheet import"
            )
        return True

    def _category(self, name: str) -> Category:
        found = self.categories.get(name.lower())
        if found is None or found not in self.db:
            found = self.db.scalar(
                select(Category).where(func.lower(Category.name) == name.lower())
            )
        if found is None:
            found = Category(name=name[:80], slug=slugify(name))
            self.db.add(found)
            self.db.flush()
        self.categories[name.lower()] = found
        return found


def _safe(value) -> str:
    """Spreadsheets run cells that start like a formula; a quote mark stops that."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def export_csv(db: Session, *, costs: bool) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    parts = db.scalars(
        select(Part).order_by(Part.sku).options(
            selectinload(Part.numbers), selectinload(Part.fitments), selectinload(Part.category)
        )
    ).all()  # fmt: skip
    levels = Inventory(db).levels([p.id for p in parts])

    def money(cents):
        return "" if cents is None else f"{cents / 100:.2f}"

    for p in parts:
        s = levels[p.id]
        row = {
            "sku": p.sku, "name": p.name, "brand": p.brand,
            "part_number": next((n.number for n in p.numbers if n.kind == "main"), None),
            "cross_numbers": ", ".join(n.number for n in p.numbers if n.kind == "cross"),
            "category": p.category.name if p.category else None, "condition": p.condition,
            "grade": p.grade, "condition_note": p.condition_note, "status": p.status,
            "price": money(p.price_cents), "compare_at": money(p.compare_at_cents),
            "core_charge": money(p.core_charge_cents),
            "cost": money(s["average_cost_cents"]) if costs else "", "quantity": s["on_hand"],
            "weight_lb": f"{p.weight_oz / 16:g}" if p.weight_oz else "",
            "length_in": p.length_in, "width_in": p.width_in, "height_in": p.height_in,
            "fits": write_fits(p.fitments), "universal": "yes" if p.universal else "",
            "pickup_only": "yes" if p.pickup_only else "", "warranty_months": p.warranty_months,
            "bin": s["bin"], "reorder_at": s["reorder_at"], "description": p.description,
        }  # fmt: skip
        writer.writerow([_safe(row[c]) for c in COLUMNS])
    return out.getvalue()
