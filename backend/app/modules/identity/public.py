"""What other modules may use from identity."""

from typing import Annotated

from app.modules.identity import passwords
from app.modules.identity.deps import CurrentUser, client_ip, require
from app.modules.identity.domain import ROLE_LABELS, Permission, can
from app.modules.identity.models import User

P = Permission
CatalogEditor = Annotated[User, require(P.CATALOG_EDIT)]
StockEditor = Annotated[User, require(P.STOCK_EDIT)]
OrderViewer = Annotated[User, require(P.ORDERS_VIEW)]
Fulfiller = Annotated[User, require(P.ORDERS_FULFILL)]
Refunder = Annotated[User, require(P.ORDERS_REFUND)]
CustomerViewer = Annotated[User, require(P.CUSTOMERS_VIEW)]
ReportViewer = Annotated[User, require(P.REPORTS_VIEW)]
SettingsEditor = Annotated[User, require(P.SETTINGS_EDIT)]
StaffManager = Annotated[User, require(P.STAFF_MANAGE)]

__all__ = [
    "ROLE_LABELS",
    "CatalogEditor",
    "CurrentUser",
    "CustomerViewer",
    "Fulfiller",
    "OrderViewer",
    "Permission",
    "Refunder",
    "ReportViewer",
    "SettingsEditor",
    "StaffManager",
    "StockEditor",
    "User",
    "can",
    "client_ip",
    "passwords",
]
