from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.documents.render import render_pdf
from app.modules.inventory.public import Inventory
from app.modules.orders.common import ship_to_lines
from app.modules.orders.models import Order
from app.modules.store.public import address_lines, get_store


def order_pdf(db: Session, order: Order, *, slip: bool) -> bytes:
    """The receipt for the customer, or the picking and packing slip for the box."""
    if order.number is None:
        raise Conflict("This order hasn't been paid.")
    store = get_store(db)
    levels = Inventory(db).levels([i.part_id for i in order.items]) if slip else {}
    return render_pdf(
        "order.html",
        logo_key=store.logo_key,
        title="Packing slip" if slip else "Receipt",
        slip=slip,
        order=order,
        store=store,
        store_lines=address_lines(store),
        ship_to=ship_to_lines(order) if order.method == "ship" else [],
        bins={p: level["bin"] for p, level in levels.items()},
    )
