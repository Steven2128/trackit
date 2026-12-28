"""Spending diary: the current fortnight day by day. Pure, DB-free.

The day's cap is half of the month's spending budgets spread over the days of
the fortnight. A grocery "sobre" (cash handed to whoever does the shopping) is
shown apart and takes groceries out of the daily cap.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal

from app.services.budget_month import GUSTOS, GUSTOS_CATEGORIES
from app.services.cash_position import fortnight_bounds
from app.services.daily_allowance import NOT_DISCRETIONARY

ZERO = Decimal("0")
_GROUPS = ("mercado", "food", "transport")
# Paid on the day but not daily spending: listed apart, outside the cap.
_FIXED = ("bills", "arriendo", "debt_payment")
_SOBRE = re.compile(r"^sobre (de )?mercado", re.IGNORECASE)


def is_sobre(name: str | None) -> bool:
    return bool(name and _SOBRE.match(name))


@dataclass(frozen=True)
class DiaryTx:
    day: date
    category: str | None
    amount: Decimal  # the user's own part
    merchant: str | None
    fixed: bool = False  # recorded as the payment of a fixed bill


@dataclass
class DiaryDay:
    day: date
    total: Decimal = ZERO
    groups: dict[str, Decimal] = field(default_factory=dict)
    fixed: dict[str, Decimal] = field(default_factory=dict)
    note: str | None = None


@dataclass(frozen=True)
class Gustos:
    limit: Decimal  # this fortnight
    spent: Decimal
    left: Decimal


@dataclass(frozen=True)
class Diary:
    start: date
    end: date
    cap_per_day: Decimal | None
    balance: Decimal | None  # cap × days so far − spent; negative = over
    sobre: Decimal
    gustos: Gustos | None
    days: list[DiaryDay]  # newest first


def build_diary(
    today: date,
    txs: Sequence[DiaryTx],
    limits: Mapping[str, Decimal],
    notes: Mapping[date, str],
    *,
    has_sobre: bool,
) -> Diary:
    start, next_start = fortnight_bounds(today)
    end = next_start - timedelta(days=1)
    days = {
        start + timedelta(days=i): DiaryDay(start + timedelta(days=i), note=notes.get(start + timedelta(days=i)))
        for i in range((today - start).days + 1)
    }
    sobre = ZERO
    gustos_spent = ZERO
    for tx in txs:
        entry = days.get(tx.day)
        if entry is None:
            continue
        if tx.category in _FIXED or (tx.fixed and not is_sobre(tx.merchant)):
            key = tx.category if tx.category in _FIXED else "bills"
            entry.fixed[key] = entry.fixed.get(key, ZERO) + tx.amount
            continue
        if tx.category in NOT_DISCRETIONARY:
            continue
        if is_sobre(tx.merchant):
            sobre += tx.amount
            continue
        if tx.category in GUSTOS_CATEGORIES:
            group = GUSTOS
            gustos_spent += tx.amount
        else:
            group = tx.category if tx.category in _GROUPS else "otros"
        entry.total += tx.amount
        entry.groups[group] = entry.groups.get(group, ZERO) + tx.amount

    daily = sum(
        (
            v
            for k, v in limits.items()
            if k not in NOT_DISCRETIONARY and not (has_sobre and k == "mercado")
        ),
        ZERO,
    )
    cap = (
        (daily / 2 / ((end - start).days + 1)).quantize(Decimal("1"), rounding=ROUND_DOWN)
        if daily
        else None
    )
    gustos = None
    if GUSTOS in limits:
        half = (limits[GUSTOS] / 2).quantize(Decimal("1"))
        gustos = Gustos(half, gustos_spent, half - gustos_spent)
    return Diary(
        start=start,
        end=end,
        cap_per_day=cap,
        balance=None if cap is None else cap * len(days) - sum((d.total for d in days.values()), ZERO),
        sobre=sobre,
        gustos=gustos,
        days=sorted(days.values(), key=lambda d: d.day, reverse=True),
    )
