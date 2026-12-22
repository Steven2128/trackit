from datetime import date
from decimal import Decimal

from app.services.daily_allowance import daily_allowance, is_discretionary

D = Decimal
TODAY = date(2026, 12, 22)
PAYDAY = date(2027, 1, 5)  # 14 days, today counts


def test_free_is_spread_over_the_days_until_payday() -> None:
    a = daily_allowance(D("1120000"), TODAY, PAYDAY, D("0"))
    assert (a.days_left, a.per_day, a.left_today, a.over) == (14, D("80000"), D("80000"), False)


def test_spending_today_lowers_what_is_left_of_today_not_tomorrow() -> None:
    # 100.000 spent: free fell by 100.000 too, so tomorrow's pace barely moves.
    before = daily_allowance(D("1120000"), TODAY, PAYDAY, D("0"))
    after = daily_allowance(D("1020000"), TODAY, PAYDAY, D("100000"))
    assert after.per_day == before.per_day == D("80000")
    assert after.left_today == D("-20000") and after.over
    # Tomorrow (13 days left, nothing spent yet) it is a bit lower: the 20.000 came out of it.
    tomorrow = daily_allowance(D("1020000"), date(2026, 12, 23), PAYDAY, D("0"))
    assert tomorrow.per_day == D("78461")


def test_no_room_when_free_is_negative() -> None:
    a = daily_allowance(D("-50000"), TODAY, PAYDAY, D("0"))
    assert a.per_day == D("0") and a.left_today == D("0") and not a.over
    # Spending anyway shows as over.
    b = daily_allowance(D("-90000"), TODAY, PAYDAY, D("40000"))
    assert b.per_day == D("0") and b.left_today == D("-40000") and b.over


def test_payday_tomorrow_or_today_still_counts_one_day() -> None:
    assert daily_allowance(D("90000"), TODAY, date(2026, 12, 23), D("0")).per_day == D("90000")
    assert daily_allowance(D("90000"), TODAY, TODAY, D("0")).days_left == 1


def test_per_day_rounds_down_to_whole_pesos() -> None:
    assert daily_allowance(D("100"), TODAY, date(2026, 12, 25), D("0")).per_day == D("33")


def test_only_treats_count_as_discretionary() -> None:
    for basic in ("mercado", "food", "transport"):
        assert not is_discretionary(basic)
    for moving in ("transfer", "cash_withdrawal", "debt_payment", "reimbursement", "bills"):
        assert not is_discretionary(moving)
    for treat in (None, "shopping", "entertainment", "cosmo", "otros"):
        assert is_discretionary(treat)
