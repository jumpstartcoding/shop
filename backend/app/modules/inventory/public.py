"""The inventory module's face to the rest of the app.

Every change locks the stock rows it touches, in part-id order, so two customers can't both
buy the last one and two requests can't deadlock."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.inventory.domain import CountTooLow, OutOfStock, available, moving_average
from app.modules.inventory.models import Reservation, StockLevel, StockMovement, Vendor

_LIVE = (
    (Reservation.status == "active"),
    or_(Reservation.expires_at.is_(None), Reservation.expires_at > func.now()),
)


def available_sql(part_id_column):
    """SQL for units that can be sold now, for use inside another query."""
    on_hand = (
        select(StockLevel.on_hand)
        .where(StockLevel.part_id == part_id_column)
        .correlate_except(StockLevel)
        .scalar_subquery()
    )
    held = (
        select(func.coalesce(func.sum(Reservation.quantity), 0))
        .where(Reservation.part_id == part_id_column, *_LIVE)
        .correlate_except(Reservation)
        .scalar_subquery()
    )
    return func.greatest(func.coalesce(on_hand, 0) - held, 0)


@dataclass(frozen=True)
class Receipt:
    part_id: int
    quantity: int
    unit_cost_cents: int


class Inventory:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------ reading

    def _held(self, part_ids) -> dict[int, int]:
        rows = self.db.execute(
            select(Reservation.part_id, func.sum(Reservation.quantity))
            .where(Reservation.part_id.in_(part_ids), *_LIVE)
            .group_by(Reservation.part_id)
        )
        return {pid: int(qty) for pid, qty in rows}

    def available(self, part_ids: list[int]) -> dict[int, int]:
        levels = dict(
            self.db.execute(
                select(StockLevel.part_id, StockLevel.on_hand).where(
                    StockLevel.part_id.in_(part_ids)
                )
            ).all()
        )
        held = self._held(part_ids)
        return {p: available(levels.get(p, 0), held.get(p, 0)) for p in part_ids}

    def levels(self, part_ids: list[int]) -> dict[int, dict]:
        """On hand, held, average cost, bin, and reorder point, for staff screens."""
        held = self._held(part_ids)
        rows = self.db.scalars(select(StockLevel).where(StockLevel.part_id.in_(part_ids)))
        out = {
            p: {
                "on_hand": 0, "reserved": held.get(p, 0), "available": 0,
                "average_cost_cents": 0, "bin": None, "reorder_at": None,
            }
            for p in part_ids
        }  # fmt: skip
        for r in rows:
            out[r.part_id] |= {
                "on_hand": r.on_hand,
                "available": available(r.on_hand, held.get(r.part_id, 0)),
                "average_cost_cents": r.average_cost_cents,
                "bin": r.bin,
                "reorder_at": r.reorder_at,
            }
        return out

    # ------------------------------------------------------------------ writing

    def _lock(self, part_ids) -> dict[int, StockLevel]:
        ids = sorted(set(part_ids))
        if not ids:
            return {}
        self.db.execute(
            insert(StockLevel)
            .values([{"part_id": p, "on_hand": 0, "average_cost_cents": 0} for p in ids])
            .on_conflict_do_nothing()
        )
        rows = self.db.scalars(
            select(StockLevel)
            .where(StockLevel.part_id.in_(ids))
            .order_by(StockLevel.part_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return {r.part_id: r for r in rows}

    def _move(self, level: StockLevel, kind: str, quantity: int, **fields) -> None:
        level.on_hand += quantity
        self.db.add(
            StockMovement(
                part_id=level.part_id,
                kind=kind,
                quantity=quantity,
                on_hand_after=level.on_hand,
                **fields,
            )
        )

    def reserve(self, order_id: int, wanted: dict[int, int], expires_at: datetime) -> None:
        """Hold units for an order, all or nothing. Raises OutOfStock."""
        levels = self._lock(wanted)
        held = self._held(wanted)
        short = {}
        for part_id, qty in wanted.items():
            left = available(levels[part_id].on_hand, held.get(part_id, 0))
            if left < qty:
                short[part_id] = left
        if short:
            raise OutOfStock(short)
        for part_id, qty in wanted.items():
            self.db.add(
                Reservation(part_id=part_id, order_id=order_id, quantity=qty, expires_at=expires_at)
            )
        self.db.flush()

    def commit(self, order_id: int) -> list[int]:
        """The order is paid: keep its units until it ships. Returns parts that were sold to
        someone else meanwhile (only possible if payment arrived after the hold ran out)."""
        rows = self._reservations(order_id)
        levels = self._lock(r.part_id for r in rows)
        others = self._held([r.part_id for r in rows])
        oversold = []
        now = self.db.scalar(select(func.now()))
        for r in rows:
            if r.status == "fulfilled":
                continue
            live = r.status == "active" and (r.expires_at is None or r.expires_at > now)
            spoken_for = others.get(r.part_id, 0) - (r.quantity if live else 0)
            if levels[r.part_id].on_hand - spoken_for < r.quantity:
                oversold.append(r.part_id)
            r.status, r.expires_at = "active", None
        self.db.flush()
        return oversold

    def release(self, order_id: int) -> None:
        for r in self._reservations(order_id):
            if r.status == "active":
                r.status = "released"
        self.db.flush()

    def fulfill(self, order_id: int, user_id: int | None) -> dict[int, int]:
        """The order left the building. Returns the unit cost of each part, for margins."""
        rows = [r for r in self._reservations(order_id) if r.status == "active"]
        levels = self._lock(r.part_id for r in rows)
        costs = {}
        for r in rows:
            level = levels[r.part_id]
            if level.on_hand < r.quantity:
                raise CountTooLow(
                    f"The stock count says only {level.on_hand} on hand, but this order needs "
                    f"{r.quantity}. Correct the count for that part, then try again."
                )
            self._move(
                level,
                "sale",
                -r.quantity,
                unit_cost_cents=level.average_cost_cents,
                order_id=order_id,
                user_id=user_id,
            )
            r.status = "fulfilled"
            costs[r.part_id] = level.average_cost_cents
        self.db.flush()
        return costs

    def receive(
        self,
        lines: list[Receipt],
        *,
        user_id: int | None,
        vendor_id: int | None = None,
        note: str | None = None,
    ) -> None:
        levels = self._lock(line.part_id for line in lines)
        for line in lines:
            level = levels[line.part_id]
            level.average_cost_cents = moving_average(
                level.on_hand, level.average_cost_cents, line.quantity, line.unit_cost_cents
            )
            self._move(
                level,
                "receive",
                line.quantity,
                unit_cost_cents=line.unit_cost_cents,
                vendor_id=vendor_id,
                note=note,
                user_id=user_id,
            )
        self.db.flush()

    def count(self, part_id: int, counted: int, note: str, user_id: int) -> int:
        """Set the count to what's on the shelf. Returns the change."""
        level = self._lock([part_id])[part_id]
        change = counted - level.on_hand
        if change:
            self._move(
                level,
                "adjust",
                change,
                unit_cost_cents=level.average_cost_cents,
                note=note,
                user_id=user_id,
            )
            self.db.flush()
        return change

    def take_back(
        self,
        part_id: int,
        quantity: int,
        unit_cost_cents: int,
        *,
        order_id: int,
        user_id: int,
        resellable: bool,
    ) -> None:
        """A returned item arrived. Damaged items come in and are written off at once, so the
        history shows both facts."""
        level = self._lock([part_id])[part_id]
        fields = {"unit_cost_cents": unit_cost_cents, "order_id": order_id, "user_id": user_id}
        if resellable:
            level.average_cost_cents = moving_average(
                level.on_hand, level.average_cost_cents, quantity, unit_cost_cents
            )
        self._move(level, "return", quantity, **fields)
        if not resellable:
            self._move(level, "writeoff", -quantity, note="Returned damaged", **fields)
        self.db.flush()

    def set_details(self, part_id: int, *, bin: str | None, reorder_at: int | None) -> None:
        level = self._lock([part_id])[part_id]
        level.bin, level.reorder_at = bin, reorder_at
        self.db.flush()

    def _reservations(self, order_id: int) -> list[Reservation]:
        return list(
            self.db.scalars(
                select(Reservation)
                .where(Reservation.order_id == order_id)
                .order_by(Reservation.part_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )


__all__ = [
    "CountTooLow",
    "Inventory",
    "OutOfStock",
    "Receipt",
    "StockLevel",
    "Vendor",
    "available_sql",
]
