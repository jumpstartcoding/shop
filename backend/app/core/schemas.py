"""Pydantic building blocks shared by every module's API."""

import re
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field


def strip(v):
    if isinstance(v, str):
        return v.strip() or None
    return v


def Text(max_length: int):  # noqa: N802 - reads like a type
    """Optional text; blank becomes None."""
    return Annotated[
        Annotated[str, Field(max_length=max_length)] | None, BeforeValidator(strip), Field()
    ]


def Required(max_length: int, min_length: int = 1):  # noqa: N802
    return Annotated[
        str, BeforeValidator(strip), Field(min_length=min_length, max_length=max_length)
    ]


Email = Annotated[EmailStr, BeforeValidator(strip)]
OptEmail = Annotated[EmailStr | None, BeforeValidator(strip)]
Cents = Annotated[int, Field(ge=0, le=100_000_000)]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def slugify(text: str, fallback: str = "item") -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:110] or fallback


def like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
