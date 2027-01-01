"""Composition root: the one place that knows which module listens to which.

Payments and shipping announce what happened through an interface; orders implements it. Only
this file ties them together, so neither side imports the other."""

from app import models as _models  # noqa: F401 - every table is registered before the first query
from app.modules.notifications import delivery as _delivery  # noqa: F401 - registers its queue handler
from app.modules.orders.lifecycle import OrderLifecycle
from app.modules.payments import public as payments
from app.modules.shipping import public as shipping


def wire() -> None:
    payments.set_listener(OrderLifecycle)
    shipping.set_listener(OrderLifecycle)
