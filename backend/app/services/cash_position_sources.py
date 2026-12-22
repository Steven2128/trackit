"""Turn what the app stores into cash_position inputs.

Pure: the route (``GET /cashflow/position``) loads rows and passes them in.

- balance: the computed account balances (services/net_worth.py), minus
  ``fund_holds`` (money kept for someone else);
- expected income: each ``income_sources`` row on its day of each month,
  weekend paydays on the Friday before, skipped once a matching deposit
  shows up in the movements;
- obligations: each ``planned_payments`` row — on ``due_day`` every month
  or every ``every_months`` (water: every 2, counted from ``first_month``),
  or once on ``due_date`` (money owed to a friend); bills whose amount
  varies are never guessed: until the user types the month's amount
  (``obligation_amounts``) they reserve the last known one and ask for it
  ("falta escribir el monto") — and each debt's next due
  date for the larger of its minimum and what the user plans to pay.
  What's already paid toward a due date = ``obligation_payments`` for it
  (partial or ahead); the old monthly check-off still counts as paid in
  full, and card payments read from email count when nothing was recorded.
  A card read by email also gets an estimate of its *next* statement: what
  was bought on it since the last one, due a month after that one's date.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Mapping, Protocol, Sequence

from app.services.cash_position import (
    AmountStatus,
    Essential,
    ExpectedIncome,
    Hold,
    Obligation,
    PositionInputs,
    fortnight_bounds,
    payday,
)
from app.services.daily_allowance import ESSENTIAL_CATEGORIES

ZERO = Decimal("0")
# A deposit counts as the expected one if it lands this close to its day
# and is at least this share of the expected amount.
RECEIVED_DAYS_BEFORE = 5
RECEIVED_DAYS_AFTER = 4
RECEIVED_MIN_SHARE = Decimal("0.90")
# Only deposits expected this far back are still awaited (late), not lost.
LATE_LOOKBACK_DAYS = 5
# A bill whose amount changes every time is asked for from this day of the
# month it falls due (the utilities' bills come out around then).
ASK_AMOUNT_FROM_DAY = 7
# How far back the route loads card payments and payment records.
STATEMENT_WINDOW_DAYS = 35



class IncomeSourceLike(Protocol):
    name: str
    amount: Decimal
    expected_day: int
    # Optional: may arrive from this day of the previous month.
    # Optional: one-off income expected only on this date (``expected_date``).


class PlannedPaymentLike(Protocol):
    id: object
    name: str
    amount: Decimal
    due_day: int | None
    due_date: date | None
    paid_month: str | None


class DebtLike(Protocol):
    id: object
    bank_name: str
    minimum_payment: Decimal | None
    planned_payment: Decimal | None
    payment_due_date: date | None
    email_format: str | None
    # Optional: ``statement_at``, when the last statement email arrived, and
    # ``next_installments``, installments already known for the next one.


class FundHoldLike(Protocol):
    name: str
    amount: Decimal


@dataclass(frozen=True)
class Credit:
    """A deposit already in the movements (local date)."""

    on: date
    amount: Decimal


@dataclass(frozen=True)
class DebtPayment:
    """A card payment read from email (debt_payment movement)."""

    debt_id: object
    on: date
    amount: Decimal


@dataclass(frozen=True)
class CardPurchase:
    """A purchase on a card read from email."""

    debt_id: object
    at: datetime
    amount: Decimal


@dataclass(frozen=True)
class PaymentRecord:
    """An obligation_payments row: money put toward one due date."""

    due_date: date
    amount: Decimal
    planned_payment_id: object = None
    debt_id: object = None


@dataclass(frozen=True)
class AmountEntry:
    """An obligation_amounts row: the real amount of one due date."""

    due_date: date
    amount: Decimal
    planned_payment_id: object = None
    debt_id: object = None


def _entered(
    amounts: Sequence[AmountEntry], due: date, *, planned=None, debt=None
) -> Decimal | None:
    for a in amounts:
        if a.due_date == due and (
            (planned is not None and a.planned_payment_id == planned)
            or (debt is not None and a.debt_id == debt)
        ):
            return a.amount
    return None


def _recorded(records: Sequence[PaymentRecord], due: date, *, planned=None, debt=None) -> Decimal:
    return sum(
        (
            r.amount
            for r in records
            if r.due_date == due
            and (
                (planned is not None and r.planned_payment_id == planned)
                or (debt is not None and r.debt_id == debt)
            )
        ),
        ZERO,
    )


def default_horizon(today: date) -> date:
    """Through the payday after the next one: on the 19th → the 5th, on
    the 20th → the 20th of next month."""
    return fortnight_bounds(fortnight_bounds(today)[1])[1]


def _months(start: date, end: date) -> list[tuple[int, int]]:
    out = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _earliest_arrival(on: date, src: object) -> date:
    """First day a deposit can count as this expected one: a few days
    before, or from ``early_from_day`` of the previous month for income
    that's sometimes paid early (the bonus after the 20th)."""
    default = on - timedelta(days=RECEIVED_DAYS_BEFORE)
    early = getattr(src, "early_from_day", None)
    if not early:
        return default
    y, m = (on.year - 1, 12) if on.month == 1 else (on.year, on.month - 1)
    return min(default, date(y, m, min(early, calendar.monthrange(y, m)[1])))


def expected_incomes(
    sources: Sequence[IncomeSourceLike],
    credits: Sequence[Credit],
    today: date,
    horizon_end: date,
) -> list[ExpectedIncome]:
    """Expected deposits still to come. A deposit near the day and close in
    amount confirms one (and only one) expected income; the closest amounts
    pair first, so a 1.050.905 bonus doesn't pass for a 1.136.548 payroll
    paid the same week."""
    start = today - timedelta(days=LATE_LOOKBACK_DAYS + RECEIVED_DAYS_BEFORE)
    expected: list[tuple[date, IncomeSourceLike]] = []
    for src in sources:
        once = getattr(src, "expected_date", None)
        days = [once] if once else [payday(y, m, src.expected_day) for y, m in _months(start, horizon_end)]
        for on in days:
            if today - timedelta(days=LATE_LOOKBACK_DAYS) <= on <= horizon_end:
                expected.append((on, src))
    expected.sort(key=lambda e: e[0])

    pairs = []
    for ei, (on, src) in enumerate(expected):
        earliest = _earliest_arrival(on, src)
        for ci, c in enumerate(credits):
            near = earliest <= c.on <= on + timedelta(days=RECEIVED_DAYS_AFTER)
            gap = abs(c.amount - src.amount) / src.amount
            # A bigger deposit still confirms it: the payroll can come in one
            # transfer together with a one-off (quinquenio, prima). Treating
            # an income as received only ever lowers "free", never raises it;
            # exact amounts pair first (the sort by gap), so a big deposit
            # only takes what no closer one claimed.
            if near and c.amount >= src.amount * RECEIVED_MIN_SHARE:
                pairs.append((gap, abs((c.on - on).days), ei, ci))
    received: set[int] = set()
    used: set[int] = set()
    for _gap, _days, ei, ci in sorted(pairs):
        if ei not in received and ci not in used:
            received.add(ei)
            used.add(ci)

    return [
        ExpectedIncome(f"{src.name} ({on.day}/{on.month})", src.amount, on)
        for ei, (on, src) in sorted(enumerate(expected), key=lambda e: e[1][0])
        if ei not in received
    ]


def is_due_month(p: object, year: int, month: int) -> bool:
    """Whether a recurring planned payment is due in this month: every
    month by default, or every N months counted from its first month (the
    water bill comes every two). Rows without the columns (older fakes) are
    monthly."""
    every = getattr(p, "every_months", 1) or 1
    if every == 1:
        return True
    anchor = getattr(p, "first_month", None)
    if anchor is None:
        created = getattr(p, "created_at", None)
        if created is None:
            return True
        anchor = f"{created:%Y-%m}"
    ay, am = (int(x) for x in anchor.split("-"))
    return ((year * 12 + month) - (ay * 12 + am)) % every == 0


def _previous_month_start(today: date) -> date:
    return date(today.year - 1, 12, 1) if today.month == 1 else date(today.year, today.month - 1, 1)


def records_since(today: date) -> date:
    """Oldest due date whose payment records the route must load: the
    statement window, and all of last month (its unpaid bills carry over)."""
    return min(today - timedelta(days=STATEMENT_WINDOW_DAYS), _previous_month_start(today))


def planned_obligations(
    payments: Sequence[PlannedPaymentLike],
    today: date,
    horizon_end: date,
    records: Sequence[PaymentRecord] = (),
    amounts: Sequence[AmountEntry] = (),
) -> list[Obligation]:
    """Each planned payment's due dates up to the horizon. A recurring one
    left unpaid last month (November's rent still owed on 5-Dec) stays on
    the plan as overdue until it's paid; older months are not looked at, so
    bills nobody ticked long ago don't pile up."""
    out = []
    current = f"{today.year:04d}-{today.month:02d}"
    for p in payments:
        if p.due_date is not None:
            # One-off: the check-off (any month) or recorded payments settle it.
            due = p.due_date
            if due > horizon_end:
                continue
            paid = p.amount if p.paid_month else _recorded(records, due, planned=p.id)
            if paid >= p.amount and due < today:
                continue  # settled and past: off the plan
            out.append(
                Obligation(p.name, due, p.amount, paid=paid, ref=f"planned:{p.id}:{due}")
            )
            continue
        if p.due_day is None:
            paid = p.amount if p.paid_month == current else ZERO
            out.append(Obligation(p.name, None, p.amount, paid=paid, ref=f"planned:{p.id}:"))
            continue
        created = getattr(p, "created_at", None)
        for y, m in _months(_previous_month_start(today), horizon_end):
            if not is_due_month(p, y, m):
                continue
            due = date(y, m, min(p.due_day, calendar.monthrange(y, m)[1]))
            if due > horizon_end:
                continue
            if (y, m) < (today.year, today.month) and (
                created is None or due < created.date()
            ):
                # Last month's bill only counts if it existed back then (a
                # payment typed in today didn't go unpaid in November).
                continue
            checked = p.amount if p.paid_month == f"{y:04d}-{m:02d}" else ZERO
            recorded = _recorded(records, due, planned=p.id)
            paid = max(checked, recorded)
            amount, status = p.amount, AmountStatus.confirmed
            # A typed amount wins for any payment (a fixed plan whose price
            # went up keeps last month's at the old price).
            entered = _entered(amounts, due, planned=p.id)
            if entered is not None:
                amount = entered
            elif getattr(p, "amount_varies", False):
                # A bill that changes every time is never guessed: what was
                # paid toward it (that was the bill), else the last known
                # one while asking for it.
                if recorded > 0:
                    amount = recorded
                elif not checked:
                    # The bill isn't out before the 7th: until then the last
                    # amount stays reserved as an estimate, without asking.
                    # Never later than its own due date.
                    ask_from = min(date(due.year, due.month, ASK_AMOUNT_FROM_DAY), due)
                    status = (
                        AmountStatus.to_enter if today >= ask_from else AmountStatus.estimated
                    )
            # Past due this month and not fully paid: still owed (overdue).
            if due < today and paid >= amount:
                continue
            out.append(
                Obligation(
                    f"{p.name} ({due.day}/{due.month})",
                    due,
                    amount,
                    status=status,
                    paid=paid,
                    ref=f"planned:{p.id}:{due}",
                )
            )
    return out


def _add_month(d: date) -> date:
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _sub_month(d: date) -> date:
    y, m = (d.year - 1, 12) if d.month == 1 else (d.year, d.month - 1)
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _next_statement(
    d: DebtLike,
    purchases: Sequence[CardPurchase],
    today: date,
    horizon_end: date,
    records: Sequence[PaymentRecord],
    amounts: Sequence[AmountEntry] = (),
) -> Obligation | None:
    """What the next statement of a card read by email will ask for, before
    it arrives, as one payment: everything bought since the last one, in
    full (the conservative guess — purchases split in installments bill
    less), plus the installments of older purchases that fall in it."""
    statement_at = getattr(d, "statement_at", None)
    if d.email_format is None or statement_at is None or d.payment_due_date is None:
        return None
    due = _add_month(d.payment_due_date)
    if not today <= due <= horizon_end:
        return None
    spent = sum(
        (p.amount for p in purchases if p.debt_id == d.id and p.at >= statement_at), ZERO
    )
    amount = spent + (getattr(d, "next_installments", None) or ZERO)
    entered = _entered(amounts, due, debt=d.id)
    if entered is None and amount == 0:
        return None
    return Obligation(
        f"Próximo extracto {d.bank_name}",
        due,
        entered if entered is not None else amount,
        # Until the statement email arrives (the sync reads it on its own),
        # the estimate stands; the user can still type the real amount.
        status=AmountStatus.confirmed if entered is not None else AmountStatus.estimated,
        paid=_recorded(records, due, debt=d.id),
        ref=f"debt:{d.id}:{due}",
    )


def debt_obligations(
    debts: Sequence[DebtLike],
    payments: Sequence[DebtPayment],
    today: date,
    horizon_end: date | None = None,
    records: Sequence[PaymentRecord] = (),
    purchases: Sequence[CardPurchase] = (),
    amounts: Sequence[AmountEntry] = (),
) -> list[Obligation]:
    """Each debt's due dates in the horizon, for max(minimum, planned).

    Cards read by email: the latest statement's date (an old one means the
    next statement hasn't arrived) plus an estimate of the next statement
    from the purchases made since. Debts typed by hand (no email): the
    date repeats monthly — rolled past dates are flagged as estimated, the
    user should confirm them against the statement.
    """
    horizon_end = horizon_end or today
    out = []
    for d in debts:
        upcoming = _next_statement(d, purchases, today, horizon_end, records, amounts)
        if upcoming is not None:
            out.append(upcoming)
        amount = max(d.minimum_payment or ZERO, d.planned_payment or ZERO)
        if amount == 0:
            continue
        planned = d.planned_payment is not None and d.planned_payment > (d.minimum_payment or 0)
        name = f"{'Abono' if planned else 'Mínimo'} {d.bank_name}"
        due = d.payment_due_date
        if due is None:
            out.append(Obligation(name, None, amount, ref=f"debt:{d.id}:"))
            continue
        dues = [due]
        rolled = False
        if d.email_format is None:
            while dues[-1] < today:
                dues[-1] = _add_month(dues[-1])
                rolled = True
            while _add_month(dues[-1]) <= horizon_end:
                dues.append(_add_month(dues[-1]))
        elif due < today:
            continue  # an old statement: the next one hasn't arrived yet
        for i, when in enumerate(dues):
            recorded = _recorded(records, when, debt=d.id)
            if recorded:
                paid = recorded
            else:
                # Only what was paid for *this* statement: after the previous
                # due date (a payment on that day settled the previous one)
                # and not before this statement was issued.
                since = _sub_month(when) + timedelta(days=1)
                statement_at = getattr(d, "statement_at", None)
                if statement_at is not None and i == 0:
                    since = max(since, statement_at.date())
                paid = sum(
                    (p.amount for p in payments if p.debt_id == d.id and since <= p.on <= when),
                    ZERO,
                )
            # Dates rolled past the typed one have no statement behind them:
            # the user types each month's amount (the last known one is
            # reserved meanwhile).
            entered = _entered(amounts, when, debt=d.id)
            status = AmountStatus.to_enter if rolled or i else AmountStatus.confirmed
            if entered is not None:
                status = AmountStatus.confirmed
            out.append(
                Obligation(
                    name,
                    when,
                    entered if entered is not None else amount,
                    status=status,
                    paid=paid,
                    ref=f"debt:{d.id}:{when}",
                )
            )
    return out


def month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def later_obligations(
    *,
    today: date,
    horizon_end: date,
    planned_payments: Sequence[PlannedPaymentLike],
    debts: Sequence[DebtLike],
    debt_payments: Sequence[DebtPayment],
    records: Sequence[PaymentRecord] = (),
    card_purchases: Sequence[CardPurchase] = (),
    amounts: Sequence[AmountEntry] = (),
) -> list[Obligation]:
    """What's still to pay this month after the horizon (December's rent on
    the 24th when the horizon stops on the 20th). Shown so nothing pending
    disappears until it's paid, never counted in ``free``: the payday that
    precedes it covers it."""
    end = month_end(today)
    if end <= horizon_end:
        return []
    found = [
        *planned_obligations(planned_payments, today, end, records, amounts),
        *debt_obligations(debts, debt_payments, today, end, records, card_purchases, amounts),
    ]
    return sorted(
        (o for o in found if o.due is not None and o.due > horizon_end),
        key=lambda o: o.due,
    )


def holds(rows: Sequence[FundHoldLike]) -> tuple[Hold, ...]:
    return tuple(Hold(r.name, r.amount) for r in rows)


def held_by_line(
    fund_holds: Sequence[object], refs: Sequence[str | None]
) -> dict[str, Decimal]:
    """Someone else's money kept for a planned payment, by the line it shows
    on: the nearest due date of that payment (the brother's part of this
    month's rent goes with this month's rent). Display only."""
    out: dict[str, Decimal] = {}
    for h in fund_holds:
        target = getattr(h, "planned_payment_id", None)
        if target is None:
            continue
        lines = sorted(r for r in refs if r and r.startswith(f"planned:{target}:"))
        if lines:
            out[lines[0]] = out.get(lines[0], ZERO) + h.amount
    return out


def essentials_from_budgets(
    limits: Mapping[str, Decimal], spent_this_fortnight: Mapping[str, Decimal]
) -> tuple[Essential, ...]:
    """The basics to keep apart: the user's own monthly budget for groceries,
    food and transport, halved per fortnight. A basic with no budget isn't
    invented (nothing is reserved for it)."""
    return tuple(
        Essential(
            category,
            (limits[category] / 2).quantize(Decimal("1")),
            spent_this_fortnight.get(category, ZERO),
        )
        for category in ESSENTIAL_CATEGORIES
        if category in limits
    )


def build_inputs(
    *,
    today: date,
    horizon_end: date,
    balance: Decimal,
    income_sources: Sequence[IncomeSourceLike],
    credits: Sequence[Credit],
    planned_payments: Sequence[PlannedPaymentLike],
    debts: Sequence[DebtLike],
    debt_payments: Sequence[DebtPayment],
    pay_due_on_payday: bool,
    fund_holds: Sequence[FundHoldLike] = (),
    records: Sequence[PaymentRecord] = (),
    card_purchases: Sequence[CardPurchase] = (),
    amounts: Sequence[AmountEntry] = (),
    essentials: Sequence[Essential] = (),
) -> PositionInputs:
    return PositionInputs(
        today=today,
        horizon_end=horizon_end,
        balance=balance,
        holds=holds(fund_holds),
        incomes=tuple(expected_incomes(income_sources, credits, today, horizon_end)),
        obligations=(
            *planned_obligations(planned_payments, today, horizon_end, records, amounts),
            *debt_obligations(
                debts, debt_payments, today, horizon_end, records, card_purchases, amounts
            ),
        ),
        essentials=tuple(essentials),
        pay_due_on_payday=pay_due_on_payday,
    )
