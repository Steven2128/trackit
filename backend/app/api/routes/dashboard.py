# app/api/routes/dashboard.py
"""GET /dashboard — consolidated view: 6-month trend, current month, debts.

Four queries, one after the other: an AsyncSession can't run them
concurrently (SQLAlchemy 2.1 raises IllegalStateChangeError). Month windowing uses settings.user_timezone
(default America/Bogota) — same rule as GET /transactions/summary.
Spending excludes transfer, cash_withdrawal and debt_payment and counts
only the user's part of shared expenses; received excludes transfer,
debt_payment and reimbursement (same rule as /transactions/summary).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.time_utils import current_month_local, month_bounds, not_in_excluded
from app.models.debt import Debt
from app.models.transaction import OWN_AMOUNT, Transaction, TransactionType
from app.schemas.dashboard import (
    CurrentMonthSnapshot,
    DashboardResponse,
    DebtSnapshot,
    MonthCategoryItem,
    MonthTrendEntry,
)
from app.services.card_payments import current_card_payments, effective_minimum

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

_EXCLUDED = ("transfer", "cash_withdrawal", "debt_payment", "reimbursement")
_EXCLUDED_FROM_RECEIVED = ("transfer", "debt_payment", "reimbursement")


@router.get("", response_model=DashboardResponse)
async def get_dashboard(
    current_user: CurrentUser,
    db: DbSession,
    month: str | None = Query(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
) -> DashboardResponse:
    """``month`` (YYYY-MM) looks at a past month: its snapshot and the six
    months ending there. Debts are always today's."""
    current_month = current_month_local()
    if month is not None and month < current_month:
        current_month = month
    trend_months = _six_months(current_month)
    trend_start, _ = month_bounds(trend_months[0])

    trend_rows = await _fetch_trend(db, current_user.id, trend_start)
    received_rows = await _fetch_received(db, current_user.id, trend_start)
    tx_count = await _fetch_count(db, current_user.id, current_month)
    debts = await _fetch_debts(db, current_user.id)

    monthly_trend = _build_trend(trend_rows, trend_months, received_rows)
    last = monthly_trend[-1]

    return DashboardResponse(
        monthly_trend=monthly_trend,
        current_month=CurrentMonthSnapshot(
            month=last.month,
            total_spent=last.total_spent,
            total_received=last.total_received,
            by_category=last.by_category,
            transaction_count=tx_count,
        ),
        debts=debts,
    )


async def _fetch_trend(db: AsyncSession, user_id: UUID, trend_start: datetime) -> list:
    tz_str = settings.user_timezone
    # timestamptz → local wall time. (Wrapping it in timezone("UTC", …) first
    # turned it back into UTC, so late-evening movements on the last day of
    # a month landed in the next one.)
    local_ts = func.timezone(tz_str, Transaction.occurred_at)
    month_col = func.date_trunc("month", local_ts).label("month")

    result = await db.execute(
        select(
            month_col,
            Transaction.category,
            func.sum(OWN_AMOUNT).label("total"),
            func.count().label("cnt"),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.transaction_type == TransactionType.debit,
            not_in_excluded(Transaction.category, _EXCLUDED),
            Transaction.occurred_at >= trend_start,
        )
        .group_by(month_col, Transaction.category)
        .order_by(month_col)
    )
    return result.all()


async def _fetch_received(db: AsyncSession, user_id: UUID, trend_start: datetime) -> list:
    tz_str = settings.user_timezone
    # timestamptz → local wall time. (Wrapping it in timezone("UTC", …) first
    # turned it back into UTC, so late-evening movements on the last day of
    # a month landed in the next one.)
    local_ts = func.timezone(tz_str, Transaction.occurred_at)
    month_col = func.date_trunc("month", local_ts).label("month")

    result = await db.execute(
        select(month_col, func.sum(OWN_AMOUNT).label("total"))
        .where(
            Transaction.user_id == user_id,
            Transaction.transaction_type == TransactionType.credit,
            not_in_excluded(Transaction.category, _EXCLUDED_FROM_RECEIVED),
            Transaction.occurred_at >= trend_start,
        )
        .group_by(month_col)
    )
    return result.all()


async def _fetch_count(db: AsyncSession, user_id: UUID, current_month: str) -> int:
    month_start, month_end = month_bounds(current_month)
    result = await db.execute(
        select(func.count())
        .select_from(Transaction)
        .where(
            Transaction.user_id == user_id,
            Transaction.occurred_at >= month_start,
            Transaction.occurred_at < month_end,
        )
    )
    return result.scalar_one()


async def _fetch_debts(db: AsyncSession, user_id: UUID) -> DebtSnapshot:
    """Totals of the user's debts. Linked cards count their live minimum
    (services/card_payments.py), same figure the Deudas screen shows."""
    debts = (await db.execute(select(Debt).where(Debt.user_id == user_id))).scalars().all()
    current = await current_card_payments(db, user_id, debts)
    return DebtSnapshot(
        total_debt=sum((d.total_amount for d in debts), Decimal("0")),
        total_minimum_payment=sum(
            (effective_minimum(d, current) for d in debts), Decimal("0")
        ),
        debt_count=len(debts),
    )


def _six_months(current: str) -> list[str]:
    """Returns 6 YYYY-MM strings: [5-months-ago, ..., current], oldest first."""
    y, m = int(current[:4]), int(current[5:])
    result = []
    for i in range(5, -1, -1):
        mi = m - i
        yi = y
        while mi <= 0:
            mi += 12
            yi -= 1
        result.append(f"{yi:04d}-{mi:02d}")
    return result


def _build_trend(rows, months: list[str], received_rows=()) -> list[MonthTrendEntry]:
    received = {
        f"{r.month.year:04d}-{r.month.month:02d}": Decimal(str(r.total)) for r in received_rows
    }
    raw: dict[str, list[MonthCategoryItem]] = defaultdict(list)
    for row in rows:
        month_dt: datetime = row.month
        month_str = f"{month_dt.year:04d}-{month_dt.month:02d}"
        raw[month_str].append(
            MonthCategoryItem(
                category=row.category,
                total=Decimal(str(row.total)),
                count=row.cnt,
            )
        )

    trend = []
    for month_str in months:
        items = raw.get(month_str, [])
        trend.append(
            MonthTrendEntry(
                month=month_str,
                total_spent=sum((item.total for item in items), Decimal("0")),
                total_received=received.get(month_str, Decimal("0")),
                by_category=items,
            )
        )
    return trend
