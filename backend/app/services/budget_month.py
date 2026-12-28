"""Which limit applies to a category in a given month, and what counts
against it. Pure except ``load_limits``.

A budget row is the general limit; a ``budget_months`` row replaces it for one
month only.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.budget import Budget
from app.models.budget_month import BudgetMonth

# The "treats" line (outings, cinema, gifts) also takes what lands in these.
GUSTOS = "gustos"
GUSTOS_CATEGORIES = (GUSTOS, "entertainment")


def effective_limits(budgets: Iterable, overrides: Iterable, month: str) -> dict[str, Decimal]:
    limits = {b.category: b.monthly_limit for b in budgets}
    for o in overrides:
        if o.month == month and o.category in limits:
            limits[o.category] = o.monthly_limit
    return limits


def spent_for(category: str, spent: Mapping[str | None, Decimal]) -> Decimal:
    keys = GUSTOS_CATEGORIES if category == GUSTOS else (category,)
    return sum((spent.get(k, Decimal("0")) for k in keys), Decimal("0"))


async def load_limits(db: AsyncSession, user_id: uuid.UUID, month: str) -> dict[str, Decimal]:
    budgets = (await db.execute(select(Budget).where(Budget.user_id == user_id))).scalars().all()
    if not budgets:
        return {}
    overrides = (
        (
            await db.execute(
                select(BudgetMonth).where(
                    BudgetMonth.user_id == user_id, BudgetMonth.month == month
                )
            )
        )
        .scalars()
        .all()
    )
    return effective_limits(budgets, overrides, month)
