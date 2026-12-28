"""Budget CRUD + monthly status with 80%/100% alert levels.

`PUT /budgets/{category}` upserts — one budget per (user, category), the
limit applies to every month until changed; with `?month=YYYY-MM` it sets the
limit of that month only (and `DELETE ?month=` goes back to the general one). `GET /budgets/status` joins each
budget with the month's debit total for that category (same local-month
windowing as /transactions/summary).
"""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import delete, func, select, update

from app.api.deps import CurrentUser, DbSession
from app.api.routes.transactions import ALLOWED_CATEGORIES
from app.core.time_utils import current_month_local, month_filter
from app.models.budget import Budget
from app.models.budget_month import BudgetMonth
from app.models.merchant_category_rule import MerchantCategoryRule
from app.models.transaction import OWN_AMOUNT, Transaction, TransactionType
from app.schemas.budget import (
    BudgetOut,
    BudgetRename,
    BudgetStatusItem,
    BudgetStatusResponse,
    BudgetUpsert,
)
from app.services.budget_month import load_limits, spent_for
from app.services.budget_status import budget_alert_status, budget_pct

router = APIRouter(prefix="/budgets", tags=["budgets"])


async def _override(db, user_id, category: str, month: str) -> BudgetMonth | None:
    result = await db.execute(
        select(BudgetMonth).where(
            BudgetMonth.user_id == user_id,
            BudgetMonth.category == category,
            BudgetMonth.month == month,
        )
    )
    return result.scalar_one_or_none()


@router.get("", response_model=list[BudgetOut])
async def list_budgets(current_user: CurrentUser, db: DbSession) -> list[BudgetOut]:
    result = await db.execute(
        select(Budget).where(Budget.user_id == current_user.id).order_by(Budget.category)
    )
    return [BudgetOut.model_validate(b) for b in result.scalars().all()]


@router.put("/{category}", response_model=BudgetOut)
async def upsert_budget(
    category: str,
    payload: BudgetUpsert,
    current_user: CurrentUser,
    db: DbSession,
    month: str | None = Query(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
) -> BudgetOut:
    result = await db.execute(
        select(Budget).where(
            Budget.user_id == current_user.id, Budget.category == category
        )
    )
    budget = result.scalar_one_or_none()
    if month is not None and budget is not None:
        override = await _override(db, current_user.id, category, month)
        if override is None:
            db.add(
                BudgetMonth(
                    user_id=current_user.id,
                    category=category,
                    month=month,
                    monthly_limit=payload.monthly_limit,
                )
            )
        else:
            override.monthly_limit = payload.monthly_limit
        await db.commit()
        return BudgetOut.model_validate(budget)
    # No budget yet: that first limit is also the general one.
    if budget is None:
        budget = Budget(
            user_id=current_user.id,
            category=category,
            monthly_limit=payload.monthly_limit,
        )
        db.add(budget)
    else:
        budget.monthly_limit = payload.monthly_limit
    await db.commit()
    await db.refresh(budget)
    return BudgetOut.model_validate(budget)


@router.patch("/{category}", response_model=BudgetOut)
async def rename_budget_category(
    category: str,
    payload: BudgetRename,
    current_user: CurrentUser,
    db: DbSession,
) -> BudgetOut:
    """Rename a CUSTOM category — moves its budget and its transactions.

    System categories are fixed (parsers/categorizer emit them), so both the
    source and the target must be outside that set.
    """
    if category in ALLOWED_CATEGORIES or payload.new_category in ALLOWED_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="system_category",
        )

    result = await db.execute(
        select(Budget).where(
            Budget.user_id == current_user.id, Budget.category == category
        )
    )
    budget = result.scalar_one_or_none()
    if budget is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="budget_not_found"
        )

    if payload.new_category != category:
        collision = await db.execute(
            select(Budget).where(
                Budget.user_id == current_user.id,
                Budget.category == payload.new_category,
            )
        )
        if collision.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="category_exists"
            )
        budget.category = payload.new_category
        await db.execute(
            update(BudgetMonth)
            .where(BudgetMonth.user_id == current_user.id, BudgetMonth.category == category)
            .values(category=payload.new_category)
        )
        await db.execute(
            update(Transaction)
            .where(
                Transaction.user_id == current_user.id,
                Transaction.category == category,
            )
            .values(category=payload.new_category)
        )
        # Merchant rules follow the category, or they'd recreate the old one.
        await db.execute(
            update(MerchantCategoryRule)
            .where(
                MerchantCategoryRule.user_id == current_user.id,
                MerchantCategoryRule.category == category,
            )
            .values(category=payload.new_category)
        )
    await db.commit()
    await db.refresh(budget)
    return BudgetOut.model_validate(budget)


@router.delete("/{category}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_budget(
    category: str,
    current_user: CurrentUser,
    db: DbSession,
    month: str | None = Query(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
) -> None:
    if month is not None:
        override = await _override(db, current_user.id, category, month)
        if override is not None:
            await db.delete(override)
            await db.commit()
        return

    result = await db.execute(
        select(Budget).where(
            Budget.user_id == current_user.id, Budget.category == category
        )
    )
    budget = result.scalar_one_or_none()
    if budget is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="budget_not_found"
        )
    await db.delete(budget)
    await db.execute(
        delete(BudgetMonth).where(
            BudgetMonth.user_id == current_user.id, BudgetMonth.category == category
        )
    )

    # A custom category only exists through the rows that reference it —
    # deleting its budget deletes the category, so linked transactions fall
    # back to uncategorized ("Otros") and its merchant rules go too. System categories keep their
    # transactions: removing the budget just removes the limit.
    if category not in ALLOWED_CATEGORIES:
        await db.execute(
            update(Transaction)
            .where(
                Transaction.user_id == current_user.id,
                Transaction.category == category,
            )
            .values(category=None)
        )
        # Its merchant rules would keep filing new emails under it.
        await db.execute(
            delete(MerchantCategoryRule).where(
                MerchantCategoryRule.user_id == current_user.id,
                MerchantCategoryRule.category == category,
            )
        )
    await db.commit()


@router.get("/status", response_model=BudgetStatusResponse)
async def budgets_status(
    current_user: CurrentUser,
    db: DbSession,
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
) -> BudgetStatusResponse:
    resolved_month = month or current_month_local()
    month_clauses = month_filter(resolved_month)

    budgets_result = await db.execute(
        select(Budget).where(Budget.user_id == current_user.id).order_by(Budget.category)
    )
    budgets = budgets_result.scalars().all()

    spent_rows = await db.execute(
        select(
            Transaction.category,
            func.coalesce(func.sum(OWN_AMOUNT), 0).label("total"),
        )
        .where(
            Transaction.user_id == current_user.id,
            Transaction.transaction_type == TransactionType.debit,
            *month_clauses,
        )
        .group_by(Transaction.category)
    )
    spent_by_category: dict[str | None, Decimal] = {
        row.category: Decimal(row.total) for row in spent_rows.all()
    }

    limits = await load_limits(db, current_user.id, resolved_month)
    items = []
    for budget in budgets:
        spent = spent_for(budget.category, spent_by_category)
        limit = limits[budget.category]
        items.append(
            BudgetStatusItem(
                category=budget.category,
                monthly_limit=limit,
                default_limit=budget.monthly_limit,
                spent=spent,
                pct=budget_pct(spent, limit),
                status=budget_alert_status(spent, limit),
            )
        )

    return BudgetStatusResponse(month=resolved_month, items=items)
