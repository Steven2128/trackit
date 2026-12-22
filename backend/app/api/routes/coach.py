"""Financial coach chat: POST /coach/chat.

Stateless. The client sends the conversation; the backend builds a fresh
snapshot of the user's finances and asks Claude (services/coach.py). The
snapshot leaves the server toward Anthropic on every question — by the
user's choice when they use this feature.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.api.routes.plan import cash_position
from app.core.time_utils import current_month_local, month_bounds, user_tz
from app.models.budget import Budget
from app.models.debt import Debt
from app.models.savings_goal import SavingsGoal
from app.models.transaction import OWN_AMOUNT, Transaction, TransactionType
from app.services.budget_status import budget_pct
from app.services.coach import (
    MAX_CONTENT_CHARS,
    MAX_MESSAGES,
    CoachNotConfigured,
    CoachUnavailable,
    Turn,
    ask_coach,
)
from app.services.coach_context import build_snapshot, system_prompt
from app.services.net_worth import net_worth

router = APIRouter(prefix="/coach", tags=["coach"])

_NOT_SPENDING = ("transfer",)
_MONTHS_BACK = 3
_RECENT_DAYS = 60


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_CONTENT_CHARS)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_MESSAGES)


class ChatResponse(BaseModel):
    reply: str


def _month_back(month: str, n: int) -> str:
    year, m = (int(x) for x in month.split("-"))
    idx = year * 12 + (m - 1) - n
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


async def _load_snapshot(current_user, db) -> str:
    tz = user_tz()
    now = datetime.now(tz)
    today = now.date()
    this_month = current_month_local()

    position = (await cash_position(current_user, db, until=None, pay_due_on_payday=True)).model_dump(
        mode="json", exclude={"notes", "later"}
    )
    snap = await net_worth(db, current_user.id)
    accounts = [
        {"nombre": a.account.name, "saldo": a.balance} for a in snap.accounts
    ]
    debts = [
        {
            "nombre": d.bank_name,
            "saldo": d.total_amount,
            "tasa_anual_pct": d.interest_rate,
            "pago_minimo": d.minimum_payment,
            "vence": d.payment_due_date,
        }
        for d in (await db.execute(select(Debt).where(Debt.user_id == current_user.id)))
        .scalars()
        .all()
    ]
    goals = [
        {
            "nombre": g.name,
            "meta": g.target_amount,
            "ahorrado": g.current_amount,
            "fecha": g.target_date,
        }
        for g in (
            await db.execute(select(SavingsGoal).where(SavingsGoal.user_id == current_user.id))
        )
        .scalars()
        .all()
    ]

    start, _ = month_bounds(_month_back(this_month, _MONTHS_BACK - 1))
    month_expr = func.to_char(func.timezone(str(tz), Transaction.occurred_at), "YYYY-MM")
    spent_rows = (
        await db.execute(
            select(
                month_expr,
                Transaction.category,
                func.coalesce(func.sum(OWN_AMOUNT), 0),
            )
            .where(
                Transaction.user_id == current_user.id,
                Transaction.transaction_type == TransactionType.debit,
                Transaction.occurred_at >= start,
                Transaction.category.is_distinct_from("transfer"),
            )
            .group_by(month_expr, Transaction.category)
        )
    ).all()
    by_month: dict[str, dict[str, Decimal]] = defaultdict(dict)
    for month, category, total in spent_rows:
        by_month[month][category or "sin_categoria"] = Decimal(total)

    budgets = [
        {
            "categoria": b.category,
            "limite": b.monthly_limit,
            "gastado": (spent := by_month.get(this_month, {}).get(b.category, Decimal("0"))),
            "pct": budget_pct(spent, b.monthly_limit),
        }
        for b in (await db.execute(select(Budget).where(Budget.user_id == current_user.id)))
        .scalars()
        .all()
    ]

    recent_rows = (
        await db.execute(
            select(Transaction)
            .where(
                Transaction.user_id == current_user.id,
                Transaction.occurred_at >= now.replace(hour=0, minute=0) - timedelta(days=_RECENT_DAYS),
                Transaction.category.is_distinct_from("transfer"),
            )
            .order_by(Transaction.occurred_at.desc())
            .limit(120)
        )
    ).scalars().all()
    recent = [
        {
            "fecha": t.occurred_at.astimezone(tz).date(),
            "tipo": "ingreso" if t.transaction_type == TransactionType.credit else "gasto",
            "monto_propio": t.amount - (t.shared_amount or Decimal("0")),
            "comercio": t.merchant,
            "categoria": t.category,
        }
        for t in recent_rows
    ]

    return build_snapshot(
        today=today,
        position=position,
        accounts=accounts,
        debts=debts,
        goals=goals,
        budgets=budgets,
        spending_by_month=dict(sorted(by_month.items())),
        recent=recent,
    )


@router.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, current_user: CurrentUser, db: DbSession) -> ChatResponse:
    snapshot = await _load_snapshot(current_user, db)
    turns = [Turn(m.role, m.content) for m in payload.messages]
    try:
        reply = await ask_coach(system_prompt(snapshot), turns)
    except CoachNotConfigured:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="coach_not_configured")
    except CoachUnavailable as exc:
        code = (
            status.HTTP_429_TOO_MANY_REQUESTS
            if str(exc) == "rate_limit"
            else status.HTTP_502_BAD_GATEWAY
        )
        raise HTTPException(code, detail=f"coach_{exc}")
    return ChatResponse(reply=reply)
