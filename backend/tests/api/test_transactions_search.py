"""GET /transactions?q= searches every month: merchant, note, amount and the
categories whose label matched in the app."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.routes import transactions


class _Result:
    def scalar_one(self):
        return 0

    def scalars(self):
        return SimpleNamespace(all=lambda: [])


class _Session:
    def __init__(self):
        self.sql: list[str] = []

    async def execute(self, stmt):
        self.sql.append(str(stmt.compile(compile_kwargs={"literal_binds": True})))
        return _Result()


def _sql(**params) -> str:
    session = _Session()
    app = FastAPI()
    app.include_router(transactions.router)
    app.dependency_overrides[deps.get_current_user] = lambda: SimpleNamespace(id=uuid.uuid4())
    app.dependency_overrides[deps.get_db] = lambda: session
    assert TestClient(app).get("/transactions", params=params).status_code == 200
    return " ".join(session.sql)


def test_text_matches_merchant_and_note_without_accents_or_month() -> None:
    sql = _sql(q="Compañía")
    assert "'%compania%'" in sql
    assert "translate(lower(transactions.merchant)" in sql
    assert "translate(lower(transactions.note)" in sql
    # No month given: every month is searched.
    assert "occurred_at >=" not in sql
    # Not a number: the amount isn't compared.
    assert "round(" not in sql


def test_amount_matches_its_digits() -> None:
    sql = _sql(q="$50.000")
    assert "round(transactions.amount)" in sql
    assert "'%50000%'" in sql


def test_matched_categories_are_included() -> None:
    sql = _sql(q="merc", q_categories="mercado,__none__")
    assert "transactions.category IN ('mercado')" in sql
    assert "transactions.category IS NULL" in sql


def test_blank_search_adds_nothing() -> None:
    assert "translate(" not in _sql(q="   ")


def test_debt_movements_span_every_month() -> None:
    sql = _sql(debt_id=str(uuid.uuid4()))
    assert "transactions.debt_id =" in sql
    assert "occurred_at >=" not in sql


def test_debt_movements_respect_an_explicit_month() -> None:
    assert "occurred_at >=" in _sql(debt_id=str(uuid.uuid4()), month="2026-11")


def test_plain_list_defaults_to_current_month() -> None:
    assert "occurred_at >=" in _sql()
