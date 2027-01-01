"""Reading orders, for the customer's page and for staff."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.schemas import like
from app.modules.catalog.public import Catalog
from app.modules.identity.public import User
from app.modules.inventory.public import Inventory
from app.modules.orders.models import Customer, Order, OrderEvent, OrderItem, Return
from app.modules.orders.returns import Returns
from app.modules.payments.public import Payments
from app.modules.shipping.public import Shipping
from app.modules.store.public import address_lines, get_store

PAGE = 50
TABS = {
    "open": ("processing", "packed", "ready"),
    "to_pack": ("processing",),
    "to_ship": ("packed",),
    "ready": ("ready",),
    "shipped": ("shipped",),
    "done": ("delivered",),
    "cancelled": ("cancelled",),
    "all": ("processing", "packed", "ready", "shipped", "delivered", "cancelled"),
}


def _items(order: Order) -> list[dict]:
    return [
        {
            "id": i.id, "part_id": i.part_id, "sku": i.sku, "name": i.name, "slug": i.slug,
            "quantity": i.quantity, "unit_cents": i.unit_cents, "core_cents": i.core_cents,
            "thumb_url": f"/{i.thumb_key}" if i.thumb_key else None,
        }
        for i in order.items
    ]  # fmt: skip


def _base(order: Order) -> dict:
    fields = (
        "number", "status", "method", "name", "email", "phone", "vehicle", "customer_note",
        "ship_line1", "ship_line2", "ship_city", "ship_state", "ship_postal_code", "goods_cents",
        "cores_cents", "shipping_cents", "tax_cents", "total_cents", "paid_cents", "refunded_cents",
        "placed_at", "shipped_at", "delivered_at", "cancelled_at", "created_at",
    )  # fmt: skip
    return {f: getattr(order, f) for f in fields} | {"items": _items(order)}


def _events(db: Session, order: Order, public_only: bool) -> list[dict]:
    q = (
        select(OrderEvent, User.name)
        .outerjoin(User, User.id == OrderEvent.user_id)
        .where(OrderEvent.order_id == order.id)
        .order_by(OrderEvent.id)
    )
    if public_only:
        q = q.where(OrderEvent.public)
    return [
        {
            "message": e.message,
            "at": e.created_at,
            **({} if public_only else {"user": who, "public": e.public}),
        }
        for e, who in db.execute(q)
    ]


def _returns(db: Session, order: Order) -> list[dict]:
    rows = db.scalars(select(Return).where(Return.order_id == order.id).order_by(Return.id)).all()
    return [return_out(db, r, order) for r in rows]


def return_out(db: Session, r: Return, order: Order) -> dict:
    names = {i.id: i for i in order.items}
    return {
        "id": r.id, "number": r.number, "status": r.status, "reason": r.reason, "answer": r.answer,
        "refund_cents": r.refund_cents, "created_at": r.created_at, "received_at": r.received_at,
        "items": [
            {
                "id": x.id, "name": names[x.order_item_id].name, "sku": names[x.order_item_id].sku,
                "quantity": x.quantity, "resellable": x.resellable,
            }
            for x in r.items
        ],
    }  # fmt: skip


def customer_view(db: Session, order: Order) -> dict:
    """What the person holding the order link sees. No staff notes, costs, or flags."""
    returns = Returns(db)
    shipment = Shipping(db).shipment(order.id)
    store = get_store(db)
    left = returns.returnable(order) if returns.customer_can_ask(order) else {}
    sent = shipment is not None and order.status in ("shipped", "delivered")
    return _base(order) | {
        "pay_url": Payments(db).pay_url(order.id) if order.status == "awaiting_payment" else None,
        "can_cancel": order.status == "processing" and shipment is None,
        "returnable": {str(k): v for k, v in left.items() if v > 0},
        "events": _events(db, order, True),
        "returns": _returns(db, order),
        "tracking": {
            "carrier": shipment.carrier, "number": shipment.tracking_number, "url": shipment.tracking_url,
        } if sent else None,
        "pickup": {"lines": address_lines(store), "instructions": store.pickup_instructions}
        if order.method == "pickup" else None,
    }  # fmt: skip


def _box(dims: list) -> list[int] | None:
    """A starting guess for the box: the largest side each way. Staff correct it."""
    known = [sorted(d, reverse=True) for d in dims if d]
    return [max(side) for side in zip(*known, strict=True)] if known else None


def staff_view(db: Session, order: Order, *, money: bool) -> dict:
    shipment = Shipping(db).shipment(order.id)
    levels = Inventory(db).levels([i.part_id for i in order.items])
    parts = Catalog(db).parts([i.part_id for i in order.items])
    returns = Returns(db)
    out = _base(order) | {
        "id": order.id,
        "attention": order.attention,
        "customer_id": order.customer_id,
        "events": _events(db, order, False),
        "returns": [
            _staff_return(returns, r, order, db)
            for r in db.scalars(select(Return).where(Return.order_id == order.id).order_by(Return.id))
        ],
        "returnable": {str(k): v for k, v in returns.returnable(order).items() if v > 0},
        "payment": Payments(db).history(order.id),
        "weight_oz": sum(parts[i.part_id].weight_oz * i.quantity for i in order.items),
        "box": _box([parts[i.part_id].dims_in for i in order.items]),
        "shipment": {
            "status": shipment.status, "carrier": shipment.carrier, "service": shipment.service,
            "tracking_number": shipment.tracking_number, "tracking_url": shipment.tracking_url,
            "has_label": bool(shipment.provider_id), "cost_cents": shipment.cost_cents,
        } if shipment else None,
    }  # fmt: skip
    for item, row in zip(order.items, out["items"], strict=True):
        row["bin"] = levels[item.part_id]["bin"]
        row["on_hand"] = levels[item.part_id]["on_hand"]
        if money:
            row["unit_cost_cents"] = item.unit_cost_cents
    return out


def _staff_return(returns: Returns, r: Return, order: Order, db: Session) -> dict:
    return return_out(db, r, order) | {"suggested_refund_cents": returns.suggested_refund(r, order)}


def _row(o: Order) -> dict:
    return {
        "id": o.id, "number": o.number, "status": o.status, "name": o.name, "email": o.email,
        "method": o.method, "total_cents": o.total_cents, "refunded_cents": o.refunded_cents,
        "placed_at": o.placed_at, "attention": bool(o.attention),
        "units": sum(i.quantity for i in o.items),
        "summary": ", ".join(i.name for i in o.items[:2]) + (f" +{len(o.items) - 2} more" if len(o.items) > 2 else ""),
        "ship_state": o.ship_state,
    }  # fmt: skip


def list_orders(db: Session, tab: str, q: str | None, customer_id: int | None, page: int) -> dict:
    where = [Order.placed_at.is_not(None)]
    if tab == "attention":
        where.append(Order.attention.is_not(None))
    else:
        where.append(Order.status.in_(TABS[tab]))
    if customer_id:
        where.append(Order.customer_id == customer_id)
    if q and q.strip():
        term = like(q.strip())
        where.append(
            or_(
                Order.number.ilike(term), Order.name.ilike(term), Order.email.ilike(term),
                Order.phone.ilike(term), Order.items.any(OrderItem.sku.ilike(term)),
            )
        )  # fmt: skip
    total = db.scalar(select(func.count()).select_from(Order).where(*where))
    # Work queues show the oldest first; everything else the newest.
    oldest = tab in ("open", "to_pack", "to_ship", "ready", "attention")
    order_by = (Order.placed_at, Order.id) if oldest else (Order.placed_at.desc(), Order.id.desc())
    rows = db.scalars(
        select(Order).where(*where).order_by(*order_by).limit(PAGE).offset((page - 1) * PAGE)
    )
    return {
        "items": [_row(o) for o in rows],
        "total": total,
        "pages": -(-total // PAGE),
        "counts": counts(db),
    }


def counts(db: Session) -> dict:
    by_status = dict(
        db.execute(
            select(Order.status, func.count())
            .where(Order.status.in_(TABS["open"]))
            .group_by(Order.status)
        ).all()
    )
    flagged = db.scalar(select(func.count()).select_from(Order).where(Order.attention.is_not(None)))
    asked = db.scalar(select(func.count()).select_from(Return).where(Return.status == "requested"))
    return {
        "to_pack": by_status.get("processing", 0), "to_ship": by_status.get("packed", 0),
        "ready": by_status.get("ready", 0), "attention": flagged, "returns": asked,
    }  # fmt: skip


def list_returns(db: Session, status: str | None) -> list[dict]:
    q = select(Return, Order).join(Order, Order.id == Return.order_id)
    q = (
        q.where(Return.status == status)
        if status
        else q.where(Return.status.in_(("requested", "approved")))
    )
    returns = Returns(db)
    return [
        _staff_return(returns, r, o, db)
        | {"order_id": o.id, "order_number": o.number, "customer": o.name}
        for r, o in db.execute(q.order_by(Return.id.desc()).limit(200))
    ]


def list_customers(db: Session, q: str | None, page: int) -> dict:
    where = []
    if q and q.strip():
        term = like(q.strip())
        where.append(
            or_(Customer.name.ilike(term), Customer.email.ilike(term), Customer.phone.ilike(term))
        )
    spent = func.coalesce(func.sum(Order.paid_cents - Order.refunded_cents), 0)
    rows = db.execute(
        select(Customer, func.count(Order.id), spent, func.max(Order.placed_at))
        .outerjoin(Order, Order.customer_id == Customer.id).where(*where).group_by(Customer.id)
        .order_by(func.max(Order.placed_at).desc().nulls_last()).limit(PAGE).offset((page - 1) * PAGE)
    )  # fmt: skip
    total = db.scalar(select(func.count()).select_from(Customer).where(*where))
    return {
        "items": [
            {
                "id": c.id, "name": c.name, "email": c.email, "phone": c.phone, "notes": c.notes,
                "orders": n, "spent_cents": int(s), "last_order_at": last,
            }
            for c, n, s, last in rows
        ],
        "total": total, "pages": -(-total // PAGE),
    }  # fmt: skip
