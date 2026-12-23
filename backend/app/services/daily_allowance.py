"""How much of the free money is today's to spend, and whether the day is
already over it.

Pure, DB-free (same shape as cash_position). ``free`` (cash_position) is what
can be spent until the next payday without any later window going negative;
this spreads it over the days left:

    start_of_day = free + spent_today      (today's treats already lowered free)
    per_day      = start_of_day / days_left          (today counts)
    left_today   = per_day − spent_today

Only discretionary spending counts as "spent today": the basics (groceries,
food, transport) are already reserved inside ``free`` (spending them leaves it
unchanged), and debts, transfers and fixed bills aren't spending a treat.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, Decimal

ZERO = Decimal("0")

# Basics reserved by cash_position (per fortnight = half the monthly budget).
ESSENTIAL_CATEGORIES = ("mercado", "food", "transport")
# Money that moves or is owed, never "spent for the sake of spending".
NOT_DISCRETIONARY = (
    "transfer",
    "cash_withdrawal",
    "debt_payment",
    "reimbursement",
    "bills",
    "arriendo",
)


@dataclass(frozen=True)
class DailyAllowance:
    next_payday: date
    days_left: int
    per_day: Decimal  # what each day can take; 0 when there's no room
    spent_today: Decimal  # treats today (own part)
    left_today: Decimal  # per_day − spent_today; negative = over

    @property
    def over(self) -> bool:
        return self.left_today < 0


def is_discretionary(category: str | None) -> bool:
    return category not in ESSENTIAL_CATEGORIES and category not in NOT_DISCRETIONARY


def daily_allowance(
    free: Decimal, today: date, next_payday: date, spent_today: Decimal
) -> DailyAllowance:
    days_left = max((next_payday - today).days, 1)
    start_of_day = max(free + spent_today, ZERO)
    per_day = (start_of_day / days_left).quantize(Decimal("1"), rounding=ROUND_DOWN)
    return DailyAllowance(
        next_payday=next_payday,
        days_left=days_left,
        per_day=per_day,
        spent_today=spent_today,
        left_today=per_day - spent_today,
    )
