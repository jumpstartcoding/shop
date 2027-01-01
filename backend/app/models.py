"""Every table in one place, for Alembic and for tools that look at the whole database."""

from app.core import models as _core
from app.core.base import Base
from app.modules.catalog import models as _catalog
from app.modules.identity import models as _identity
from app.modules.inventory import models as _inventory
from app.modules.notifications import models as _notifications
from app.modules.orders import models as _orders
from app.modules.payments import models as _payments
from app.modules.reporting import models as _reporting
from app.modules.shipping import models as _shipping
from app.modules.store import models as _store

_ALL = (
    _core, _identity, _store, _notifications, _inventory, _catalog, _orders, _payments, _shipping, _reporting,
)  # fmt: skip

__all__ = ["Base"]
