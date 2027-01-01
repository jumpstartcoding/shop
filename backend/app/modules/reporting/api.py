import csv
import io
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.errors import AppError, NotFound
from app.core.schemas import Required, Text
from app.db import Db
from app.modules.identity.public import CurrentUser, Permission, ReportViewer, StockEditor, can
from app.modules.reporting.models import Expense
from app.modules.reporting.service import Reports

router = APIRouter(tags=["reports"])


def _period(reports: Reports, start: date | None, end: date | None) -> tuple[date, date]:
    end = end or reports.today
    start = start or end - timedelta(days=29)
    if start > end or (end - start).days > 1100:
        raise AppError("Choose a period of up to three years.", status_code=422)
    return start, end


@router.get("/dashboard")
def dashboard(db: Db, user: CurrentUser):
    r = Reports(db)
    out = {"work": r.work(), "today": r.today}
    if can(user.role, Permission.REPORTS_VIEW):
        week, before = r.today - timedelta(days=6), r.today - timedelta(days=13)
        out |= {
            "sales_today": r.sales(r.today, r.today),
            "sales_week": r.sales(week, r.today),
            "sales_week_before": r.sales(before, week - timedelta(days=1)),
            "by_day": r.by_day(r.today - timedelta(days=29), r.today),
            "stock": r.stock_value(),
        }
    return out


@router.get("/reports/summary")
def summary(db: Db, _: ReportViewer, start: date | None = None, end: date | None = None):
    r = Reports(db)
    a, b = _period(r, start, end)
    return {
        "start": a, "end": b, "summary": r.summary(a, b), "by_day": r.by_day(a, b),
        "top_parts": r.top_parts(a, b), "tax_by_state": r.tax_by_state(a, b), "stock": r.stock_value(),
    }  # fmt: skip


@router.get("/reports/reorder")
def reorder(db: Db, _: StockEditor):
    return Reports(db).reorder()


@router.get("/reports/sales.csv")
def sales_csv(db: Db, _: ReportViewer, start: date | None = None, end: date | None = None):
    r = Reports(db)
    a, b = _period(r, start, end)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(
        ["order", "date", "status", "ship_state", "parts", "core_deposits", "shipping", "tax", "total", "refunded", "stripe_payment"]
    )  # fmt: skip
    for o, intent in r.sales_rows(a, b):
        cents = (
            o.goods_cents,
            o.cores_cents,
            o.shipping_cents,
            o.tax_cents or 0,
            o.total_cents,
            o.refunded_cents,
        )
        w.writerow(
            [o.number, o.placed_at.astimezone(r.tz).date(), o.status, o.ship_state or "pickup"]
            + [f"{c / 100:.2f}" for c in cents] + [intent]
        )  # fmt: skip
    return Response(
        out.getvalue(), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="sales-{a}-to-{b}.csv"'},
    )  # fmt: skip


class ExpenseIn(BaseModel):
    spent_on: date
    category: Required(60)
    description: Text(300) = None
    amount_cents: Annotated[int, Field(ge=1, le=100_000_000)]


def _out(e: Expense) -> dict:
    return {
        "id": e.id, "spent_on": e.spent_on, "category": e.category, "description": e.description,
        "amount_cents": e.amount_cents,
    }  # fmt: skip


@router.get("/expenses")
def expenses(db: Db, _: ReportViewer, start: date | None = None, end: date | None = None):
    a, b = _period(Reports(db), start, end)
    rows = db.scalars(
        select(Expense)
        .where(Expense.spent_on.between(a, b))
        .order_by(Expense.spent_on.desc(), Expense.id.desc())
    )
    return [_out(e) for e in rows]


@router.post("/expenses", status_code=201)
def add_expense(data: ExpenseIn, db: Db, user: ReportViewer):
    e = Expense(**data.model_dump(), user_id=user.id)
    db.add(e)
    db.flush()
    return _out(e)


@router.delete("/expenses/{expense_id}", status_code=204)
def delete_expense(expense_id: int, db: Db, _: ReportViewer):
    e = db.get(Expense, expense_id)
    if e is None:
        raise NotFound("Expense not found.")
    db.delete(e)
