"""GET /transactions/categories: every category used on movements, budgets
and merchant rules, merged and sorted."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.routes import transactions


class _Session:
    def __init__(self, *answers):
        self._answers = list(answers)
        self.sql: list[str] = []

    async def execute(self, stmt):
        self.sql.append(str(stmt))
        rows = [(v,) for v in self._answers.pop(0)]
        return SimpleNamespace(all=lambda: rows)


def test_merges_movements_budgets_and_rules() -> None:
    session = _Session(["food", "mercado"], ["mercado", "otros"], ["gastos_mascota"])
    app = FastAPI()
    app.include_router(transactions.router)
    app.dependency_overrides[deps.get_current_user] = lambda: SimpleNamespace(id=uuid.uuid4())
    app.dependency_overrides[deps.get_db] = lambda: session
    res = TestClient(app).get("/transactions/categories")
    assert res.status_code == 200
    assert res.json() == ["food", "gastos_mascota", "mercado", "otros"]
    assert "transactions.category" in session.sql[0]
    assert "budgets.category" in session.sql[1]
    assert "merchant_category_rules.category" in session.sql[2]
