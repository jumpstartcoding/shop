from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.schemas import Cents, Required, Text
from app.modules.catalog.domain import CONDITIONS, GRADES, STATUSES, key

Year = Annotated[int, Field(ge=1900, le=2100)]
Inches = Annotated[int, Field(ge=1, le=200)]


class FitIn(BaseModel):
    year_from: Year
    year_to: Year
    make: Required(60)
    model: Required(80)
    engine: Text(80) = None
    notes: Text(200) = None

    @model_validator(mode="after")
    def years(self):
        if self.year_to < self.year_from:
            raise ValueError("The last year can't be before the first year.")
        return self


class PartIn(BaseModel):
    sku: Text(60) = None  # blank: the next free number
    name: Required(200, 2)
    brand: Text(80) = None
    part_number: Text(60) = None
    cross_numbers: Annotated[list[Required(60)], Field(max_length=60)] = []
    category_id: int | None = None
    description: Text(20000) = None
    condition: Literal[CONDITIONS] = "new"
    grade: Literal[GRADES] | None = None
    condition_note: Text(300) = None
    status: Literal[STATUSES] = "draft"
    price_cents: Cents = 0
    compare_at_cents: Cents | None = None
    core_charge_cents: Cents = 0
    weight_oz: Annotated[int, Field(ge=0, le=16 * 2000)] = 0
    length_in: Inches | None = None
    width_in: Inches | None = None
    height_in: Inches | None = None
    pickup_only: bool = False
    universal: bool = False
    warranty_months: Annotated[int, Field(ge=0, le=120)] = 0
    vendor_id: int | None = None
    fitments: Annotated[list[FitIn], Field(max_length=300)] = []
    bin: Text(40) = None
    reorder_at: Annotated[int, Field(ge=0, le=100_000)] | None = None

    @field_validator("part_number")
    @classmethod
    def number_has_text(cls, v):
        if v and not key(v):
            raise ValueError("A part number needs letters or digits.")
        return v

    @model_validator(mode="after")
    def rules(self):
        if self.status == "active" and self.price_cents <= 0:
            raise ValueError("Set a price before putting a part on sale.")
        if self.condition == "new":
            self.grade = None
        if self.compare_at_cents is not None and self.compare_at_cents <= self.price_cents:
            self.compare_at_cents = None
        return self
