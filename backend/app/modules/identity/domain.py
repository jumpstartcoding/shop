"""Who may do what. Roles are bundles of permissions; code checks permissions, never roles,
so a new role is one entry here."""

from enum import StrEnum


class Permission(StrEnum):
    CATALOG_EDIT = "catalog.edit"
    COSTS_VIEW = "costs.view"
    STOCK_EDIT = "stock.edit"
    ORDERS_VIEW = "orders.view"
    ORDERS_FULFILL = "orders.fulfill"
    ORDERS_REFUND = "orders.refund"
    CUSTOMERS_VIEW = "customers.view"
    REPORTS_VIEW = "reports.view"
    SETTINGS_EDIT = "settings.edit"
    STAFF_MANAGE = "staff.manage"


P = Permission
ROLES: dict[str, frozenset[Permission]] = {
    "owner": frozenset(Permission),
    "manager": frozenset(set(Permission) - {P.STAFF_MANAGE, P.SETTINGS_EDIT}),
    "inventory": frozenset({P.CATALOG_EDIT, P.COSTS_VIEW, P.STOCK_EDIT, P.ORDERS_VIEW}),
    "shipping": frozenset({P.ORDERS_VIEW, P.ORDERS_FULFILL, P.CUSTOMERS_VIEW}),
}
ROLE_LABELS = {
    "owner": "Owner: everything",
    "manager": "Manager: everything except staff and settings",
    "inventory": "Inventory: parts, stock, and costs",
    "shipping": "Shipping: pack and ship orders; no costs, prices, or refunds",
}


def can(role: str, permission: Permission) -> bool:
    return permission in ROLES.get(role, frozenset())
