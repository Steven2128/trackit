"""Monthly plan: income calendar, planned payments (apartados/reminders)
and projected cash flow.

Cash flow is computed on the fly like /dashboard — no persisted state.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.core.time_utils import current_month_local, user_tz
from app.models.account import AccountKind
from app.models.debt import Debt
from app.models.fund_hold import FundHold
from app.models.income_source import IncomeSource
from app.models.obligation_amount import ObligationAmount
from app.models.obligation_payment import ObligationPayment
from app.models.planned_payment import PlannedPayment
from app.models.transaction import OWN_AMOUNT, Transaction, TransactionType
from app.schemas.plan import (
    CashFlowResponse,
    CashPositionResponse,
    DailyAllowanceOut,
    FundHoldIn,
    FundHoldOut,
    FundHoldUpdate,
    IncomeSourceCreate,
    IncomeSourceOut,
    IncomeSourceUpdate,
    ObligationAmountIn,
    ObligationAmountOut,
    ObligationPaymentIn,
    ObligationPaymentOut,
    PlannedPaymentCreate,
    PlannedPaymentOut,
    PlannedPaymentUpdate,
    PositionDeficitOut,
    PositionLineOut,
    PositionWindowOut,
    UpcomingPaymentOut,
)
from app.services.budget_month import load_limits
from app.services.cash_flow import IncomeLike, PaymentLike, compute_cash_flow
from app.services.cash_position import AmountStatus, compute_position, fortnight_bounds
from app.services.cash_position_sources import (
    STATEMENT_WINDOW_DAYS,
    AmountEntry,
    CardPurchase,
    Credit,
    DebtPayment,
    PaymentRecord,
    build_inputs,
    default_horizon,
    essentials_from_budgets,
    held_by_line,
    is_due_month,
    later_obligations,
    records_since,
)
from app.services.daily_allowance import ESSENTIAL_CATEGORIES, daily_allowance, is_discretionary
from app.services.diary import is_sobre
from app.services.net_worth import keep_cash_reconciled, net_worth
from app.services.partner_money import hold_name

router = APIRouter(tags=["plan"])


# --- Income sources ---


@router.get("/income-sources", response_model=list[IncomeSourceOut])
async def list_income_sources(
    current_user: CurrentUser, db: DbSession
) -> list[IncomeSourceOut]:
    result = await db.execute(
        select(IncomeSource)
        .where(IncomeSource.user_id == current_user.id)
        .order_by(IncomeSource.expected_day)
    )
    return [IncomeSourceOut.model_validate(i) for i in result.scalars().all()]


@router.post(
    "/income-sources", response_model=IncomeSourceOut, status_code=status.HTTP_201_CREATED
)
async def create_income_source(
    payload: IncomeSourceCreate, current_user: CurrentUser, db: DbSession
) -> IncomeSourceOut:
    income = IncomeSource(user_id=current_user.id, **payload.model_dump())
    db.add(income)
    await db.commit()
    await db.refresh(income)
    return IncomeSourceOut.model_validate(income)


@router.patch("/income-sources/{income_id}", response_model=IncomeSourceOut)
async def update_income_source(
    income_id: uuid.UUID,
    payload: IncomeSourceUpdate,
    current_user: CurrentUser,
    db: DbSession,
) -> IncomeSourceOut:
    income = await _get_own(IncomeSource, income_id, current_user.id, db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(income, field, value)
    await db.commit()
    await db.refresh(income)
    return IncomeSourceOut.model_validate(income)


@router.delete("/income-sources/{income_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_income_source(
    income_id: uuid.UUID, current_user: CurrentUser, db: DbSession
) -> None:
    income = await _get_own(IncomeSource, income_id, current_user.id, db)
    await db.delete(income)
    await db.commit()


# --- Planned payments ---


@router.get("/planned-payments", response_model=list[PlannedPaymentOut])
async def list_planned_payments(
    current_user: CurrentUser, db: DbSession
) -> list[PlannedPaymentOut]:
    result = await db.execute(
        select(PlannedPayment)
        .where(PlannedPayment.user_id == current_user.id)
        .order_by(PlannedPayment.due_day.nulls_last(), PlannedPayment.name)
    )
    return [PlannedPaymentOut.model_validate(p) for p in result.scalars().all()]


@router.post(
    "/planned-payments",
    response_model=PlannedPaymentOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_planned_payment(
    payload: PlannedPaymentCreate, current_user: CurrentUser, db: DbSession
) -> PlannedPaymentOut:
    payment = PlannedPayment(user_id=current_user.id, **payload.model_dump())
    db.add(payment)
    await db.commit()
    await db.refresh(payment)
    return PlannedPaymentOut.model_validate(payment)


@router.patch("/planned-payments/{payment_id}", response_model=PlannedPaymentOut)
async def update_planned_payment(
    payment_id: uuid.UUID,
    payload: PlannedPaymentUpdate,
    current_user: CurrentUser,
    db: DbSession,
) -> PlannedPaymentOut:
    payment = await _get_own(PlannedPayment, payment_id, current_user.id, db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(payment, field, value)
    await db.commit()
    await db.refresh(payment)
    return PlannedPaymentOut.model_validate(payment)


@router.delete("/planned-payments/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_planned_payment(
    payment_id: uuid.UUID, current_user: CurrentUser, db: DbSession
) -> None:
    payment = await _get_own(PlannedPayment, payment_id, current_user.id, db)
    await db.delete(payment)
    await db.commit()


# --- Cash flow ---


@router.get("/cashflow", response_model=CashFlowResponse)
async def cash_flow(current_user: CurrentUser, db: DbSession) -> CashFlowResponse:
    incomes_result = await db.execute(
        select(IncomeSource).where(
            IncomeSource.user_id == current_user.id, IncomeSource.expected_date.is_(None)
        )
    )
    payments_result = await db.execute(
        select(PlannedPayment).where(PlannedPayment.user_id == current_user.id)
    )

    incomes = [
        IncomeLike(name=i.name, amount=i.amount, expected_day=i.expected_day)
        for i in incomes_result.scalars().all()
    ]
    this_month = current_month_local()
    payments = [
        PaymentLike(
            name=p.name,
            amount=p.amount,
            due_day=_monthly_due_day(p, this_month),
            grace_days=p.grace_days,
            is_debt_payment=p.is_debt_payment,
            id=p.id,
            # Check-off is per local month; an old paid_month means unpaid now.
            is_paid=p.paid_month == this_month,
        )
        for p in payments_result.scalars().all()
        # A one-off belongs to this month's plan only in (or past) its month;
        # a bill every N months only in the months it comes.
        if (
            f"{p.due_date:%Y-%m}" <= this_month
            if p.due_date is not None
            else is_due_month(p, *(int(x) for x in this_month.split("-")))
        )
    ]

    today = datetime.now(user_tz()).date()
    result = compute_cash_flow(incomes, payments, today)

    def _out(items) -> list[UpcomingPaymentOut]:
        return [
            UpcomingPaymentOut(
                id=u.id,
                name=u.name,
                amount=u.amount,
                deadline=u.deadline,
                days_left=u.days_left,
                is_debt_payment=u.is_debt_payment,
                is_paid=u.is_paid,
            )
            for u in items
        ]

    return CashFlowResponse(
        monthly_income=result.monthly_income,
        monthly_committed=result.monthly_committed,
        available=result.available,
        next_income_date=result.next_income_date,
        next_income_name=result.next_income_name,
        next_income_amount=result.next_income_amount,
        upcoming=_out(result.upcoming),
        checklist=_out(result.checklist),
    )


# Deposits that are the user's own money moving, never income.
_NOT_INCOME = ("transfer", "debt_payment", "reimbursement")


@router.get("/cashflow/position", response_model=CashPositionResponse)
async def cash_position(
    current_user: CurrentUser,
    db: DbSession,
    until: date | None = Query(default=None),
    pay_due_on_payday: bool = Query(default=True),
) -> CashPositionResponse:
    """Fortnight cash position: balance → what's due before the next
    payday → what later paydays can't cover → free. Read-only, computed on
    the fly from accounts, income sources, planned payments and debts.

    ``pay_due_on_payday`` (default on — the user's rule) pays what is due on
    a payday with that payday's money; off = conservative, pay it before.
    """
    tz = user_tz()
    today = datetime.now(tz).date()
    horizon_end = until or default_horizon(today)
    if horizon_end < today:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="past_until")

    snap = await net_worth(db, current_user.id)
    fund_holds = (
        (await db.execute(select(FundHold).where(FundHold.user_id == current_user.id)))
        .scalars()
        .all()
    )
    records = [
        PaymentRecord(r.due_date, r.amount, r.planned_payment_id, r.debt_id)
        for r in (
            await db.execute(
                select(ObligationPayment).where(
                    ObligationPayment.user_id == current_user.id,
                    ObligationPayment.due_date >= records_since(today),
                )
            )
        )
        .scalars()
        .all()
    ]
    amounts = [
        AmountEntry(r.due_date, r.amount, r.planned_payment_id, r.debt_id)
        for r in (
            await db.execute(
                select(ObligationAmount).where(
                    ObligationAmount.user_id == current_user.id,
                    ObligationAmount.due_date >= records_since(today),
                )
            )
        )
        .scalars()
        .all()
    ]
    sources = (
        (await db.execute(select(IncomeSource).where(IncomeSource.user_id == current_user.id)))
        .scalars()
        .all()
    )
    payments = (
        (
            await db.execute(
                select(PlannedPayment).where(PlannedPayment.user_id == current_user.id)
            )
        )
        .scalars()
        .all()
    )
    debts = (
        (await db.execute(select(Debt).where(Debt.user_id == current_user.id))).scalars().all()
    )

    # Enough history to spot late deposits and card payments made against a
    # statement that is due up to a month ahead.
    since = datetime.now(tz) - timedelta(days=STATEMENT_WINDOW_DAYS + 10)
    rows = (
        await db.execute(
            select(
                Transaction.occurred_at,
                Transaction.amount,
                Transaction.category,
                Transaction.debt_id,
                Transaction.source,
            ).where(
                Transaction.user_id == current_user.id,
                Transaction.transaction_type == TransactionType.credit,
                Transaction.occurred_at >= since,
            )
        )
    ).all()
    credits = [
        Credit(r.occurred_at.astimezone(tz).date(), r.amount)
        for r in rows
        # Card receipts (source "card") and own transfers aren't income.
        if r.source != "card" and (r.category is None or r.category not in _NOT_INCOME)
    ]
    debt_payments = [
        DebtPayment(r.debt_id, r.occurred_at.astimezone(tz).date(), r.amount)
        for r in rows
        if r.debt_id is not None and r.category == "debt_payment"
    ]

    # Purchases on each card since its last statement: the next one's estimate.
    statement_ats = [d.statement_at for d in debts if d.statement_at is not None]
    card_purchases: list[CardPurchase] = []
    if statement_ats:
        card_purchases = [
            CardPurchase(r.debt_id, r.occurred_at, r.amount)
            for r in (
                await db.execute(
                    select(Transaction.debt_id, Transaction.occurred_at, Transaction.amount).where(
                        Transaction.user_id == current_user.id,
                        Transaction.transaction_type == TransactionType.debit,
                        Transaction.source == "card",
                        Transaction.debt_id.is_not(None),
                        Transaction.occurred_at >= min(statement_ats),
                    )
                )
            ).all()
        ]

    # The basics to keep apart (groceries, food, transport): the user's own
    # monthly budgets, halved per fortnight, minus what this fortnight took.
    limits = {
        category: limit
        for category, limit in (await load_limits(db, current_user.id, f"{today:%Y-%m}")).items()
        if category in ESSENTIAL_CATEGORIES
    }
    # With a grocery sobre among the payments, it is the grocery money: also
    # keeping the budget apart would reserve it twice.
    if any(is_sobre(p.name) for p in payments):
        limits.pop("mercado", None)
    fortnight_start = datetime.combine(fortnight_bounds(today)[0], time.min, tz)
    spent_this_fortnight = {
        category: Decimal(total)
        for category, total in (
            await db.execute(
                select(Transaction.category, func.coalesce(func.sum(OWN_AMOUNT), 0)).where(
                    Transaction.user_id == current_user.id,
                    Transaction.transaction_type == TransactionType.debit,
                    Transaction.occurred_at >= fortnight_start,
                    Transaction.category.in_(ESSENTIAL_CATEGORIES),
                ).group_by(Transaction.category)
            )
        ).all()
    }
    spent_today = await _treats_spent_today(db, current_user.id, today, tz)

    inputs = build_inputs(
        today=today,
        horizon_end=horizon_end,
        balance=snap.total_assets,
        income_sources=sources,
        credits=credits,
        planned_payments=payments,
        debts=debts,
        debt_payments=debt_payments,
        pay_due_on_payday=pay_due_on_payday,
        fund_holds=fund_holds,
        records=records,
        card_purchases=card_purchases,
        amounts=amounts,
        essentials=essentials_from_budgets(limits, spent_this_fortnight),
    )
    pos = compute_position(inputs)
    allowance = daily_allowance(
        pos.free, today, pos.windows[0].end or horizon_end, spent_today
    )
    later = later_obligations(
        today=today,
        horizon_end=horizon_end,
        planned_payments=payments,
        debts=debts,
        debt_payments=debt_payments,
        records=records,
        card_purchases=card_purchases,
        amounts=amounts,
    )
    shared_pct = {f"planned:{p.id}": p.shared_pct for p in payments if p.shared_pct}
    held = held_by_line(
        fund_holds,
        [o.ref for w in pos.windows for o in w.obligations] + [o.ref for o in later],
    )

    def line_out(name, amount, estimated, due, total, ref, needs_amount=False) -> PositionLineOut:
        return PositionLineOut(
            name=name,
            amount=amount,
            estimated=estimated,
            due=due,
            total=total,
            ref=ref,
            needs_amount=needs_amount,
            shared_pct=shared_pct.get(":".join((ref or "").split(":")[:2])),
            held=held.get(ref) if ref else None,
        )

    later_lines = []
    for o in later:
        owed = o.amount if o.amount is not None else o.upper_bound
        if owed is None:
            continue
        later_lines.append(
            line_out(
                o.name,
                max(owed - o.paid, Decimal("0")),
                o.amount is None or o.status is not AmountStatus.confirmed,
                o.due,
                owed,
                o.ref,
                o.status is AmountStatus.to_enter,
            )
        )
    notes: list[str] = []
    if not snap.accounts:
        notes.insert(0, "No hay cuentas cargadas en Patrimonio: el saldo es 0.")

    return CashPositionResponse(
        status=pos.status.value,
        today=today,
        horizon_end=horizon_end,
        pay_due_on_payday=pay_due_on_payday,
        balance=pos.balance,
        held_for_others=pos.held_for_others,
        own=pos.own,
        due_before_next_income=pos.due_before_next_income,
        essentials_until_next_income=pos.essentials_until_next_income,
        reserve_for_later=pos.reserve_for_later,
        free=pos.free,
        spendable_now=pos.spendable_now,
        windows=[
            PositionWindowOut(
                start=w.start,
                end=w.end,
                income=w.income,
                income_names=w.income_names,
                obligations=[
                    line_out(
                        o.name, o.amount, o.estimated, o.due, o.total, o.ref, o.needs_amount
                    )
                    for o in w.obligations
                ],
                essentials=w.essentials,
                balance_after=w.balance_after,
            )
            for w in pos.windows
        ],
        deficit=(
            PositionDeficitOut(
                window_start=pos.deficit.window_start,
                amount=pos.deficit.amount,
                obligations=pos.deficit.obligations,
            )
            if pos.deficit
            else None
        ),
        later=later_lines,
        allowance=DailyAllowanceOut(
            next_payday=allowance.next_payday,
            days_left=allowance.days_left,
            per_day=allowance.per_day,
            spent_today=allowance.spent_today,
            left_today=allowance.left_today,
            over=allowance.over,
        ),
        missing=pos.missing,
        estimated=pos.estimated,
        late_incomes=pos.late_incomes,
        overdue=pos.overdue,
        no_plan=pos.no_plan,
        notes=notes,
    )


async def _treats_spent_today(db, user_id: uuid.UUID, today: date, tz) -> Decimal:
    """What the user spent today on treats (their own part): not the basics
    (reserved already), debts, transfers or bills, and not the payment of a
    fixed bill — recorded against it, or a bank debit of the same amount."""
    day_start = datetime.combine(today, time.min, tz)
    rows = (
        await db.execute(
            select(
                Transaction.id, Transaction.category, Transaction.amount, OWN_AMOUNT.label("own")
            ).where(
                Transaction.user_id == user_id,
                Transaction.transaction_type == TransactionType.debit,
                Transaction.occurred_at >= day_start,
                Transaction.occurred_at < day_start + timedelta(days=1),
            )
        )
    ).all()
    paid = (
        await db.execute(
            select(ObligationPayment.transaction_id, ObligationPayment.amount).where(
                ObligationPayment.user_id == user_id, ObligationPayment.paid_on == today
            )
        )
    ).all()
    fixed_ids = {r.transaction_id for r in paid if r.transaction_id is not None}
    fixed_amounts = [r.amount for r in paid if r.transaction_id is None]
    spent = Decimal("0")
    for r in rows:
        if not is_discretionary(r.category) or r.id in fixed_ids:
            continue
        if r.amount in fixed_amounts:
            fixed_amounts.remove(r.amount)
            continue
        spent += Decimal(r.own)
    return spent


def _monthly_due_day(p: PlannedPayment, this_month: str) -> int | None:
    if p.due_date is None:
        return p.due_day
    # One-off: its day in its own month; overdue ones show without a date.
    return p.due_date.day if f"{p.due_date:%Y-%m}" == this_month else None


# --- Money held for others ---


@router.get("/fund-holds", response_model=list[FundHoldOut])
async def list_fund_holds(current_user: CurrentUser, db: DbSession) -> list[FundHoldOut]:
    rows = await db.execute(
        select(FundHold).where(FundHold.user_id == current_user.id).order_by(FundHold.created_at)
    )
    return [FundHoldOut.model_validate(h) for h in rows.scalars().all()]


@router.post("/fund-holds", response_model=FundHoldOut, status_code=status.HTTP_201_CREATED)
async def create_fund_hold(
    payload: FundHoldIn, current_user: CurrentUser, db: DbSession
) -> FundHoldOut:
    if payload.planned_payment_id is not None:
        await _get_own(PlannedPayment, payload.planned_payment_id, current_user.id, db)
    hold = FundHold(user_id=current_user.id, **payload.model_dump())
    db.add(hold)
    await db.commit()
    await db.refresh(hold)
    return FundHoldOut.model_validate(hold)


@router.patch("/fund-holds/{hold_id}", response_model=FundHoldOut)
async def update_fund_hold(
    hold_id: uuid.UUID, payload: FundHoldUpdate, current_user: CurrentUser, db: DbSession
) -> FundHoldOut:
    hold = await _get_own(FundHold, hold_id, current_user.id, db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(hold, field, value)
    await db.commit()
    await db.refresh(hold)
    return FundHoldOut.model_validate(hold)


@router.delete("/fund-holds/{hold_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_fund_hold(hold_id: uuid.UUID, current_user: CurrentUser, db: DbSession) -> None:
    """When that money was handed over or used for what it was for."""
    hold = await _get_own(FundHold, hold_id, current_user.id, db)
    await db.delete(hold)
    await db.commit()


# --- The real amount of a due date ---


@router.put("/obligation-amounts", response_model=ObligationAmountOut)
async def set_obligation_amount(
    payload: ObligationAmountIn, current_user: CurrentUser, db: DbSession
) -> ObligationAmountOut:
    """Type how much one due date asks for (this month's electricity bill).
    Replaces an earlier one for the same date. For a bill that varies, it
    also becomes the amount reserved next month until that one is typed."""
    if (payload.planned_payment_id is None) == (payload.debt_id is None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="one_parent_required"
        )
    if payload.planned_payment_id is not None:
        parent = await _get_own(PlannedPayment, payload.planned_payment_id, current_user.id, db)
        parent_col = ObligationAmount.planned_payment_id
    else:
        parent = await _get_own(Debt, payload.debt_id, current_user.id, db)
        parent_col = ObligationAmount.debt_id
    row = (
        await db.execute(
            select(ObligationAmount).where(
                ObligationAmount.user_id == current_user.id,
                parent_col == parent.id,
                ObligationAmount.due_date == payload.due_date,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = ObligationAmount(
            user_id=current_user.id,
            planned_payment_id=payload.planned_payment_id,
            debt_id=payload.debt_id,
            due_date=payload.due_date,
            amount=payload.amount,
        )
        db.add(row)
    else:
        row.amount = payload.amount
    if (
        isinstance(parent, PlannedPayment)
        and parent.amount_varies
        and parent.due_date is None
        and payload.due_date >= datetime.now(user_tz()).date().replace(day=1)
    ):
        parent.amount = payload.amount
    await db.commit()
    await db.refresh(row)
    return ObligationAmountOut.model_validate(row)


# --- Payments toward a due date ---


@router.get("/obligation-payments", response_model=list[ObligationPaymentOut])
async def list_obligation_payments(
    current_user: CurrentUser,
    db: DbSession,
    since: date | None = Query(default=None),
) -> list[ObligationPaymentOut]:
    query = select(ObligationPayment).where(ObligationPayment.user_id == current_user.id)
    if since is not None:
        query = query.where(ObligationPayment.due_date >= since)
    rows = await db.execute(query.order_by(ObligationPayment.due_date))
    return [ObligationPaymentOut.model_validate(r) for r in rows.scalars().all()]


@router.post(
    "/obligation-payments",
    response_model=ObligationPaymentOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_obligation_payment(
    payload: ObligationPaymentIn, current_user: CurrentUser, db: DbSession
) -> ObligationPaymentOut:
    """Record money put toward one due date (all of it, part, or ahead).

    ``from_cash`` also logs the cash expense: the cash position subtracts
    what's paid from what's owed, so the balance has to drop by the same
    amount or the payment would show up as free money.
    """
    if (payload.planned_payment_id is None) == (payload.debt_id is None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="one_parent_required"
        )
    if payload.planned_payment_id is not None:
        parent = await _get_own(PlannedPayment, payload.planned_payment_id, current_user.id, db)
        # The grocery sobre is spending, filed where groceries go.
        merchant, category = parent.name, "mercado" if is_sobre(parent.name) else None
    else:
        parent = await _get_own(Debt, payload.debt_id, current_user.id, db)
        # Paying a card isn't spending: its purchases already were.
        merchant, category = f"Pago {parent.bank_name}", "debt_payment"

    tz = user_tz()
    today = datetime.now(tz).date()
    paid_on = payload.paid_on or today
    if paid_on > today:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="future_paid_on")

    # Someone else's part kept for this payment goes out with it.
    held = Decimal("0")
    if payload.use_held and payload.planned_payment_id is not None:
        held_rows = (
            (
                await db.execute(
                    select(FundHold).where(
                        FundHold.user_id == current_user.id,
                        FundHold.planned_payment_id == parent.id,
                    )
                )
            )
            .scalars()
            .all()
        )
        for h in held_rows:
            held += h.amount
            await db.delete(h)

    tx_id = None
    if payload.from_cash:
        occurred_at = (
            datetime.now(tz)
            if paid_on == today
            else datetime.combine(paid_on, datetime.min.time(), tz).replace(hour=12)
        )
        tx = Transaction(
            user_id=current_user.id,
            provider_connection_id=None,
            # The cash that left: the user's part plus what was held. Only
            # the user's part is their spending.
            amount=payload.amount + held,
            shared_amount=held or None,
            merchant=merchant,
            category=category,
            transaction_type=TransactionType.debit,
            currency="COP",
            occurred_at=occurred_at,
            source=AccountKind.cash.value,
        )
        db.add(tx)
        await db.flush()
        await keep_cash_reconciled(db, current_user.id, None, (tx.amount, tx.occurred_at))
        tx_id = tx.id

    record = ObligationPayment(
        user_id=current_user.id,
        planned_payment_id=payload.planned_payment_id,
        debt_id=payload.debt_id,
        due_date=payload.due_date,
        amount=payload.amount,
        paid_on=paid_on,
        transaction_id=tx_id,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return ObligationPaymentOut.model_validate(record)


@router.delete("/obligation-payments/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_obligation_payment(
    payment_id: uuid.UUID, current_user: CurrentUser, db: DbSession
) -> None:
    """Undo a recorded payment; the cash expense it created goes with it."""
    record = await _get_own(ObligationPayment, payment_id, current_user.id, db)
    if record.transaction_id is not None:
        tx = (
            await db.execute(
                select(Transaction).where(
                    Transaction.id == record.transaction_id,
                    Transaction.user_id == current_user.id,
                )
            )
        ).scalar_one_or_none()
        if tx is not None:
            await keep_cash_reconciled(db, current_user.id, (tx.amount, tx.occurred_at), None)
            if tx.shared_amount and record.planned_payment_id is not None:
                # The held money that left with it is back in the user's hands.
                db.add(
                    FundHold(
                        user_id=current_user.id,
                        name=hold_name(tx.merchant or "Pago"),
                        amount=tx.shared_amount,
                        planned_payment_id=record.planned_payment_id,
                    )
                )
            await db.delete(tx)
    await db.delete(record)
    await db.commit()


async def _get_own(model, obj_id: uuid.UUID, user_id: uuid.UUID, db: DbSession):
    result = await db.execute(
        select(model).where(model.id == obj_id, model.user_id == user_id)
    )
    obj = result.scalar_one_or_none()
    if obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not_found")
    return obj
