from __future__ import annotations

from decimal import Decimal as D
from types import SimpleNamespace as NS

from app.services.budget_month import effective_limits, spent_for

BASE = [NS(category="food", monthly_limit=D("200000")), NS(category="gustos", monthly_limit=D("100000"))]


def test_month_override_replaces_the_general_limit_only_that_month() -> None:
    over = [NS(category="food", month="2027-01", monthly_limit=D("150000"))]
    assert effective_limits(BASE, over, "2027-01") == {"food": D("150000"), "gustos": D("100000")}
    assert effective_limits(BASE, over, "2027-02")["food"] == D("200000")


def test_override_without_a_general_budget_is_ignored() -> None:
    over = [NS(category="health", month="2027-01", monthly_limit=D("1"))]
    assert "health" not in effective_limits(BASE, over, "2027-01")


def test_gustos_also_takes_entertainment() -> None:
    spent = {"gustos": D("10000"), "entertainment": D("40000"), "food": D("5000")}
    assert spent_for("gustos", spent) == D("50000")
    assert spent_for("food", spent) == D("5000")
    assert spent_for("health", spent) == D("0")
