"""Numbers for the dashboard and reports. This module only reads, and it reads other modules'
tables directly: a report is a question about the whole database."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.modules.catalog.models import Part
from app.modules.inventory.models import StockLevel, StockMovement, Vendor
from app.modules.inventory.public import available_sql
from app.modules.orders.models import Order, OrderItem, Return
from app.modules.payments.models import Payment, Refund
from app.modules.reporting.models import Expense
from app.modules.shipping.models import Shipment
from app.modules.store.models import Inquiry
from app.modules.store.public import get_store, store_today

# What a sold part cost: fixed when it shipped, and today's average until then.
UNIT_COST = func.coalesce(OrderItem.unit_cost_cents, StockLevel.average_cost_cents, 0)


class Reports:
    def __init__(self, db: Session):
        self.db = db
        self.store = get_store(db)
        self.tz = ZoneInfo(self.store.timezone)
        self.today = store_today(self.store)

    def _bounds(self, start: date, end: date) -> tuple[datetime, datetime]:
        """The store's days, in its own time zone. End is included."""
        midnight = lambda d: datetime.combine(d, time.min, self.tz).astimezone(UTC)  # noqa: E731
        return midnight(start), midnight(end + timedelta(days=1))

    def _placed(self, start: date, end: date):
        a, b = self._bounds(start, end)
        return (Order.placed_at >= a, Order.placed_at < b)

    # ------------------------------------------------------------------ dashboard

    def sales(self, start: date, end: date) -> dict:
        n, total = self.db.execute(
            select(func.count(), func.coalesce(func.sum(Order.total_cents), 0)).where(
                *self._placed(start, end)
            )
        ).one()
        return {
            "orders": n,
            "total_cents": int(total),
            "average_cents": round(total / n) if n else 0,
        }

    def by_day(self, start: date, end: date) -> list[dict]:
        day = func.date(func.timezone(self.store.timezone, Order.placed_at))
        rows = {
            d: (n, int(t))
            for d, n, t in self.db.execute(
                select(day, func.count(), func.sum(Order.total_cents))
                .where(*self._placed(start, end)).group_by(day)
            )
        }  # fmt: skip
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        return [
            {"date": d, "orders": rows.get(d, (0, 0))[0], "total_cents": rows.get(d, (0, 0))[1]}
            for d in days
        ]

    def work(self) -> dict:
        count = lambda *w: self.db.scalar(select(func.count()).where(*w))  # noqa: E731
        by_status = dict(
            self.db.execute(
                select(Order.status, func.count())
                .where(Order.status.in_(("processing", "packed", "ready"))).group_by(Order.status)
            ).all()
        )  # fmt: skip
        return {
            "to_pack": by_status.get("processing", 0), "to_ship": by_status.get("packed", 0),
            "ready": by_status.get("ready", 0),
            "attention": count(Order.attention.is_not(None)),
            "returns": count(Return.status == "requested"),
            "messages": count(Inquiry.handled_at.is_(None)),
            "low_stock": self.db.scalar(select(func.count()).select_from(self._low().subquery())),
        }  # fmt: skip

    # ------------------------------------------------------------------ stock

    def _low(self):
        left = available_sql(Part.id)
        return (
            select(Part.id, Part.sku, Part.name, Part.brand, left.label("available"), StockLevel.reorder_at, Vendor.name.label("vendor"))
            .join(StockLevel, StockLevel.part_id == Part.id)
            .outerjoin(Vendor, Vendor.id == Part.vendor_id)
            .where(Part.status == "active", StockLevel.reorder_at.is_not(None), left <= StockLevel.reorder_at)
        )  # fmt: skip

    def reorder(self) -> list[dict]:
        since = datetime.now(UTC) - timedelta(days=90)
        sold = (
            select(func.coalesce(-func.sum(StockMovement.quantity), 0))
            .where(StockMovement.part_id == Part.id, StockMovement.kind == "sale", StockMovement.created_at >= since)
            .correlate(Part).scalar_subquery()
        )  # fmt: skip
        q = (
            self._low()
            .add_columns(sold.label("sold_90_days"))
            .order_by(Vendor.name.nulls_last(), Part.name)
        )
        return [dict(r) for r in self.db.execute(q).mappings()]

    def stock_value(self) -> dict:
        units, value, parts = self.db.execute(
            select(
                func.coalesce(func.sum(StockLevel.on_hand), 0),
                func.coalesce(func.sum(StockLevel.on_hand * StockLevel.average_cost_cents), 0),
                func.count(),
            ).where(StockLevel.on_hand > 0)
        ).one()
        return {"units": int(units), "value_cents": int(value), "parts": parts}

    # ------------------------------------------------------------------ money

    def summary(self, start: date, end: date) -> dict:
        """Income statement for a period. Sales count on the day they were paid, and so does the
        cost of the parts: what they cost when they shipped, or today's average until then."""
        placed = self._placed(start, end)
        goods, cores, shipping, tax, orders = self.db.execute(
            select(
                *(func.coalesce(func.sum(c), 0) for c in (Order.goods_cents, Order.cores_cents, Order.shipping_cents, Order.tax_cents)),
                func.count(),
            ).where(*placed)
        ).one()  # fmt: skip
        cost, unshipped = self.db.execute(
            select(
                func.coalesce(func.sum(OrderItem.quantity * UNIT_COST), 0),
                func.count(func.distinct(case((OrderItem.unit_cost_cents.is_(None), Order.id)))),
            )
            .join(Order, Order.id == OrderItem.order_id)
            .outerjoin(StockLevel, StockLevel.part_id == OrderItem.part_id)
            .where(*placed, Order.status != "cancelled")
        ).one()  # fmt: skip
        a, b = self._bounds(start, end)
        refunds = self._sum(Refund.amount_cents, Refund.created_at >= a, Refund.created_at < b)
        labels = self._sum(
            Shipment.cost_cents,
            Shipment.created_at >= a,
            Shipment.created_at < b,
            Shipment.status != "voided",
        )
        restocked = self._sum(
            StockMovement.quantity * StockMovement.unit_cost_cents,
            StockMovement.kind.in_(("return", "writeoff")), StockMovement.created_at >= a, StockMovement.created_at < b,
        )  # fmt: skip
        expenses = self._sum(
            Expense.amount_cents, Expense.spent_on >= start, Expense.spent_on <= end
        )
        income = int(goods + cores + shipping)
        costs = int(cost) - restocked
        return {
            "orders": orders, "goods_cents": int(goods), "cores_cents": int(cores),
            "shipping_cents": int(shipping), "tax_cents": int(tax), "refunds_cents": refunds,
            "cost_cents": costs, "labels_cents": labels, "expenses_cents": expenses,
            "profit_cents": income - refunds - costs - labels - expenses,
            "orders_without_cost": unshipped,
        }  # fmt: skip

    def _sum(self, column, *where) -> int:
        return int(self.db.scalar(select(func.coalesce(func.sum(column), 0)).where(*where)))

    def top_parts(self, start: date, end: date, limit: int = 20) -> list[dict]:
        revenue = func.sum(OrderItem.quantity * OrderItem.unit_cents)
        rows = self.db.execute(
            select(
                OrderItem.part_id, func.max(OrderItem.sku).label("sku"), func.max(OrderItem.name).label("name"),
                func.sum(OrderItem.quantity).label("units"), revenue.label("revenue_cents"),
                func.sum(OrderItem.quantity * UNIT_COST).label("cost_cents"),
            )
            .join(Order, Order.id == OrderItem.order_id)
            .outerjoin(StockLevel, StockLevel.part_id == OrderItem.part_id)
            .where(*self._placed(start, end), Order.status != "cancelled")
            .group_by(OrderItem.part_id).order_by(revenue.desc()).limit(limit)
        )  # fmt: skip
        return [dict(r) for r in rows.mappings()]

    def sales_rows(self, start: date, end: date):
        return self.db.execute(
            select(Order, Payment.payment_intent)
            .outerjoin(Payment, Payment.order_id == Order.id)
            .where(*self._placed(start, end)).order_by(Order.placed_at)
        )  # fmt: skip

    def tax_by_state(self, start: date, end: date) -> list[dict]:
        state = func.coalesce(Order.ship_state, self.store.state, "Pickup")
        rows = self.db.execute(
            select(
                state.label("state"), func.count().label("orders"),
                func.sum(Order.goods_cents + Order.cores_cents + Order.shipping_cents).label("sales_cents"),
                func.sum(Order.tax_cents).label("tax_cents"),
            ).where(*self._placed(start, end), Order.status != "cancelled").group_by(state).order_by(state)
        )  # fmt: skip
        return [dict(r) for r in rows.mappings()]
