from __future__ import annotations

from datetime import date
from decimal import Decimal as D

from app.services.diary import DiaryTx, build_diary, is_sobre

LIMITS = {
    "mercado": D("300000"),
    "food": D("200000"),
    "transport": D("150000"),
    "gustos": D("100000"),
    "bills": D("180000"),
}
# 5–19 Jan: 15 days.
TODAY = date(2027, 1, 7)


def diary(txs, sobre=False, notes=None):
    return build_diary(TODAY, txs, LIMITS, notes or {}, has_sobre=sobre)


def test_covers_the_fortnight_up_to_today_newest_first() -> None:
    d = diary([])
    assert (d.start, d.end) == (date(2027, 1, 5), date(2027, 1, 19))
    assert [x.day for x in d.days] == [date(2027, 1, 7), date(2027, 1, 6), date(2027, 1, 5)]


def test_cap_is_half_the_spending_budgets_over_the_days_of_the_fortnight() -> None:
    # (300+200+150+100) / 2 / 15; bills are a fixed cost, not daily spending.
    assert diary([]).cap_per_day == D("25000")


def test_day_totals_by_group_and_accumulated_balance() -> None:
    d = diary(
        [
            DiaryTx(date(2027, 1, 5), "food", D("10000"), "Almuerzo"),
            DiaryTx(date(2027, 1, 5), "entertainment", D("40000"), "Cine"),
            DiaryTx(date(2027, 1, 6), None, D("5000"), "Barra"),
            DiaryTx(date(2027, 1, 6), "bills", D("45000"), "Internet"),
            DiaryTx(date(2027, 1, 6), "transfer", D("999999"), "Propia"),
        ]
    )
    first = d.days[-1]
    assert first.total == D("50000")
    assert first.groups == {"food": D("10000"), "gustos": D("40000")}
    assert d.days[1].total == D("5000")
    assert d.days[1].groups == {"otros": D("5000")}
    # 3 days × 25.000 − 55.000 spent.
    assert d.balance == D("20000")


def test_gustos_left_this_fortnight() -> None:
    d = diary([DiaryTx(date(2027, 1, 5), "entertainment", D("20000"), "Cine")])
    assert d.gustos is not None
    assert (d.gustos.limit, d.gustos.spent, d.gustos.left) == (D("50000"), D("20000"), D("30000"))


def test_sobre_is_listed_apart_and_mercado_leaves_the_cap() -> None:
    d = diary([DiaryTx(date(2027, 1, 5), "mercado", D("200000"), "Sobre mercado")], sobre=True)
    assert d.sobre == D("200000")
    assert d.days[-1].total == D("0")
    assert d.cap_per_day == D("15000")


def test_without_budgets_there_is_no_cap_and_notes_show() -> None:
    d = build_diary(TODAY, [], {}, {TODAY: "paseo"}, has_sobre=False)
    assert d.cap_per_day is None and d.balance is None and d.gustos is None
    assert d.days[0].note == "paseo"


def test_sobre_is_recognised_by_name() -> None:
    assert is_sobre("Sobre mercado · quincena 5")
    assert not is_sobre("Sobre de temporada")
    assert not is_sobre(None)


def test_fixed_bills_show_on_their_day_without_touching_the_cap() -> None:
    d = diary(
        [
            DiaryTx(date(2027, 1, 5), "bills", D("43000"), "Internet"),
            DiaryTx(date(2027, 1, 5), None, D("17000"), "Gas", fixed=True),
            DiaryTx(date(2027, 1, 5), "debt_payment", D("171000"), "Banco"),
            DiaryTx(date(2027, 1, 5), "transfer", D("500000"), "Propia"),
        ]
    )
    day = d.days[-1]
    assert day.fixed == {"bills": D("60000"), "debt_payment": D("171000")}
    assert day.total == D("0")
    assert d.balance == D("75000")
