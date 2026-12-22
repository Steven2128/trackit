import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.services.coach import (
    CoachNotConfigured,
    CoachUnavailable,
    Turn,
    ask_coach,
    extract_reply,
    sanitize_turns,
)
from app.services.coach_context import build_snapshot, system_prompt


def test_snapshot_is_json_without_nulls_and_decimals_as_numbers():
    snap = build_snapshot(
        today=date(2026, 12, 22),
        position={"free": Decimal("1115905"), "deficit": None},
        accounts=[{"nombre": "Davivienda", "saldo": Decimal("2506602.50")}],
        debts=[],
        goals=[],
        budgets=[],
        spending_by_month={"2026-12": {"mercado": Decimal("400000")}},
        recent=[{"fecha": date(2026, 12, 21), "monto_propio": Decimal("60000"), "comercio": None}],
    )
    data = json.loads(snap)
    assert data["hoy"] == "2026-12-22"
    assert data["posicion_quincena"] == {"free": 1115905}
    assert data["cuentas"][0]["saldo"] == 2506602.5
    assert data["gasto_propio_por_mes_y_categoria"]["2026-12"]["mercado"] == 400000
    assert "comercio" not in data["movimientos_recientes"][0]


def test_snapshot_caps_recent_movements():
    snap = build_snapshot(
        today=date(2026, 12, 22), position=None, accounts=[], debts=[], goals=[],
        budgets=[], spending_by_month={}, recent=[{"i": i} for i in range(500)],
    )
    assert len(json.loads(snap)["movimientos_recientes"]) == 60


def test_system_prompt_embeds_snapshot():
    assert '{"x":1}' in system_prompt('{"x":1}')


def test_sanitize_starts_with_user_and_trims():
    turns = [Turn("assistant", "hola")] + [Turn("user", "a" * 5000)]
    out = sanitize_turns(turns)
    assert [m["role"] for m in out] == ["user"]
    assert len(out[0]["content"]) == 2000


def test_sanitize_keeps_only_last_20():
    turns = [Turn("user" if i % 2 == 0 else "assistant", str(i)) for i in range(40)]
    out = sanitize_turns(turns)
    assert len(out) <= 20 and out[0]["role"] == "user"


def test_extract_reply_text_refusal_and_empty():
    text = SimpleNamespace(
        stop_reason="end_turn",
        content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=" hola ")],
    )
    assert extract_reply(text) == "hola"
    assert "reformular" in extract_reply(SimpleNamespace(stop_reason="refusal", content=[]))
    assert "de nuevo" in extract_reply(SimpleNamespace(stop_reason="end_turn", content=[]))


class FakeClient:
    def __init__(self, response=None, error=None):
        self.calls = []
        self._response, self._error = response, error
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return self._response


@pytest.mark.asyncio
async def test_ask_coach_sends_system_and_messages():
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="ok")])
    client = FakeClient(resp)
    reply = await ask_coach("SYS", [Turn("user", "¿me pasé?")], client=client)
    assert reply == "ok"
    call = client.calls[0]
    assert call["system"] == "SYS"
    assert call["messages"] == [{"role": "user", "content": "¿me pasé?"}]
    assert call["fallbacks"] == "default"


@pytest.mark.asyncio
async def test_ask_coach_without_key_not_configured(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "anthropic_api_key", "")
    with pytest.raises(CoachNotConfigured):
        await ask_coach("SYS", [Turn("user", "hola")])


@pytest.mark.asyncio
async def test_ask_coach_maps_upstream_errors():
    import anthropic
    import httpx

    req = httpx.Request("POST", "https://api.anthropic.com")
    err = anthropic.RateLimitError(
        "slow down", response=httpx.Response(429, request=req), body=None
    )
    with pytest.raises(CoachUnavailable, match="rate_limit"):
        await ask_coach("SYS", [Turn("user", "hola")], client=FakeClient(error=err))
