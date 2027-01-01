"""What other modules may use from the store profile."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.modules.store.models import Store

DEFAULT_NAME = "My Parts Store"


def get_store(db: Session) -> Store:
    """The settings row, created with safe defaults on first use."""
    store = db.get(Store, 1)
    if store is None:
        store = Store(id=1, name=DEFAULT_NAME, hours={})
        db.add(store)
        db.flush()
    return store


def store_today(store: Store) -> date:
    return datetime.now(ZoneInfo(store.timezone)).date()


def address_lines(store: Store) -> list[str]:
    city = ", ".join(p for p in (store.city, store.state) if p)
    lines = [
        store.address_line1,
        store.address_line2,
        " ".join(p for p in (city, store.postal_code) if p),
    ]
    return [line for line in lines if line]


__all__ = ["DEFAULT_NAME", "Store", "address_lines", "get_store", "store_today"]
