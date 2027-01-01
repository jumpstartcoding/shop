"""Catalog rules with no database in them: part numbers, vehicle fit, search words."""

import re
from dataclasses import dataclass

CONDITIONS = ("new", "used", "refurbished")
GRADES = ("A", "B", "C")
STATUSES = ("draft", "active", "archived")
FIRST_YEAR, LAST_YEAR = 1900, 2100

# Makes written as more than one word, and makes whose capitals aren't "Title Case".
_MAKES = {
    k.lower(): k
    for k in (
        "Alfa Romeo", "Aston Martin", "Land Rover", "Mercedes-Benz", "Rolls-Royce", "Acura",
        "Audi", "BMW", "Buick", "Cadillac", "Chevrolet", "Chrysler", "Dodge", "Fiat", "Ford",
        "Genesis", "GMC", "Honda", "Hyundai", "Infiniti", "Isuzu", "Jaguar", "Jeep", "Kia",
        "Lexus", "Lincoln", "Mazda", "Mercury", "Mini", "Mitsubishi", "Nissan", "Oldsmobile",
        "Plymouth", "Pontiac", "Porsche", "Ram", "Saab", "Saturn", "Scion", "Smart", "Subaru",
        "Suzuki", "Tesla", "Toyota", "Volkswagen", "Volvo",
    )
} | {"chevy": "Chevrolet", "vw": "Volkswagen", "mercedes": "Mercedes-Benz", "mercedes benz": "Mercedes-Benz"}  # fmt: skip


def key(text: str | None) -> str:
    """Letters and digits only, for comparing part numbers and models: F-150 = f150."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def tidy_make(make: str) -> str:
    make = " ".join(make.split())
    return _MAKES.get(make.lower(), make)


@dataclass(frozen=True)
class Fit:
    year_from: int
    year_to: int
    make: str
    model: str
    engine: str | None = None
    notes: str | None = None


_FIT = re.compile(r"^(\d{4})(?:\s*-\s*(\d{4}))?\s+(.+?)(?:\s*\(([^)]*)\))?$")


def parse_fits(text: str) -> list[Fit]:
    """ "2015-2018 Honda Civic (2.0L); 2016 Acura ILX" -> fits. Raises ValueError with a
    message for the person importing."""
    fits = []
    for raw in filter(None, (p.strip() for p in re.split(r"[;\n]", text or ""))):
        m = _FIT.match(raw)
        if not m:
            raise ValueError(
                f'Can\'t read the vehicle "{raw}". Write it like "2015-2018 Honda Civic".'
            )
        start, end, vehicle, engine = m.groups()
        words = vehicle.split()
        size = 2 if len(words) > 2 and " ".join(words[:2]).lower() in _MAKES else 1
        if len(words) <= size:
            raise ValueError(f'The vehicle "{raw}" needs a make and a model.')
        year_from, year_to = int(start), int(end or start)
        if year_to < year_from:
            raise ValueError(f'The years in "{raw}" are the wrong way round.')
        fits.append(
            Fit(
                year_from,
                year_to,
                tidy_make(" ".join(words[:size])),
                " ".join(words[size:]),
                (engine or "").strip() or None,
            )
        )
    return fits


def write_fits(fits) -> str:
    def one(f) -> str:
        years = str(f.year_from) if f.year_from == f.year_to else f"{f.year_from}-{f.year_to}"
        return f"{years} {f.make} {f.model}" + (f" ({f.engine})" if f.engine else "")

    return "; ".join(one(f) for f in fits)


_YEAR = re.compile(r"^(19[4-9]\d|20[0-4]\d)$")


@dataclass(frozen=True)
class Query:
    words: list[str]
    year: int | None
    number: str


def read_query(q: str | None) -> Query:
    """Split what a shopper typed. A lone year becomes a vehicle-year filter, so
    "2016 civic brake pads" finds parts that fit 2015-2018."""
    words = re.findall(r"[a-z0-9]+", (q or "").lower())[:12]
    years = [w for w in words if _YEAR.match(w)]
    year = int(years[0]) if len(years) == 1 and len(words) > 1 else None
    return Query([w for w in words if not (year and w == years[0])], year, key(q))


VIN = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")
