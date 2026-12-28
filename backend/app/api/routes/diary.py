"""Spending diary of the current fortnight (services/diary.py)."""

from __future__ import annotations

from datetime import date, datetime, time

from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.time_utils import user_tz
from app.models.day_note import DayNote
from app.models.obligation_payment import ObligationPayment
from app.models.planned_payment import PlannedPayment
from app.models.transaction import OWN_AMOUNT, Transaction, TransactionType
from app.schemas.diary import DayNoteIn, DiaryOut
from app.services.budget_month import load_limits
from app.services.cash_position import fortnight_bounds
from app.services.diary import DiaryTx, build_diary, is_sobre

router = APIRouter(prefix="/cashflow/diary", tags=["diary"])


@router.get("", response_model=DiaryOut)
async def diary(current_user: CurrentUser, db: DbSession) -> DiaryOut:
    tz = user_tz()
    today = datetime.now(tz).date()
    start = fortnight_bounds(today)[0]
    # Payments recorded against a fixed bill aren't daily spending.
    bill_tx_ids = set(
        (
            await db.execute(
                select(ObligationPayment.transaction_id).where(
                    ObligationPayment.user_id == current_user.id,
                    ObligationPayment.transaction_id.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )
    rows = (
        await db.execute(
            select(
                Transaction.id,
                Transaction.occurred_at,
                Transaction.category,
                OWN_AMOUNT.label("own"),
                Transaction.merchant,
            ).where(
                Transaction.user_id == current_user.id,
                Transaction.transaction_type == TransactionType.debit,
                Transaction.occurred_at >= datetime.combine(start, time.min, tz),
            )
        )
    ).all()
    txs = [
        DiaryTx(
            r.occurred_at.astimezone(tz).date(),
            r.category,
            r.own,
            r.merchant,
            fixed=r.id in bill_tx_ids,
        )
        for r in rows
    ]
    names = (
        await db.execute(
            select(PlannedPayment.name).where(PlannedPayment.user_id == current_user.id)
        )
    ).scalars().all()
    notes = {
        n.day: n.note
        for n in (
            await db.execute(
                select(DayNote).where(DayNote.user_id == current_user.id, DayNote.day >= start)
            )
        )
        .scalars()
        .all()
    }
    result = build_diary(
        today,
        txs,
        await load_limits(db, current_user.id, f"{today:%Y-%m}"),
        notes,
        has_sobre=any(is_sobre(n) for n in names),
    )
    return DiaryOut.model_validate(result)


@router.put("/{day}/note", status_code=status.HTTP_204_NO_CONTENT)
async def set_day_note(day: date, payload: DayNoteIn, current_user: CurrentUser, db: DbSession) -> None:
    row = (
        await db.execute(
            select(DayNote).where(DayNote.user_id == current_user.id, DayNote.day == day)
        )
    ).scalar_one_or_none()
    text = payload.note.strip()
    if not text:
        if row is not None:
            await db.delete(row)
    elif row is None:
        db.add(DayNote(user_id=current_user.id, day=day, note=text))
    else:
        row.note = text
    await db.commit()
