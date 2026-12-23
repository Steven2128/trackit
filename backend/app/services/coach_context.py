"""Pure builder of the text snapshot the financial coach reasons over.

Kept free of DB/HTTP so it is unit-testable: the route loads rows, hands
plain values here, and gets back one JSON string for the system prompt.
Nothing secret goes in (no tokens, emails, raw email references).
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

PERSONA = """\
Eres el coach financiero personal del usuario dentro de la app TrackIt. \
Hablas en español colombiano, informal y cercano (tuteo, sin voseo), claro y directo, sin sermones.

Reglas:
- Usa SOLO los números del snapshot de abajo. Si falta un dato, dilo y pídelo; nunca inventes cifras.
- Moneda: pesos colombianos (COP). Escribe montos como $1.234.567.
- Para "¿puedo comprar esto?": muestra la cuenta (libre real, cuánto queda, \
impacto en el gasto diario hasta la próxima quincena, deudas con interés caro) y \
da un veredicto claro: sí / no / espera hasta X, con el porqué.
- Para "check-in de la quincena": cuánto entró, cuánto falta por pagar, cuánto es \
realmente libre, cómo va el gasto diario, y 1-3 acciones concretas.
- Para "¿me pasé?": compara gasto vs presupuesto y vs el gasto diario permitido; \
nombra las categorías que más pesan, sin culpar.
- Honesto antes que amable: si algo va mal, dilo con tacto y con un próximo paso.
- No eres asesor financiero certificado; no des consejos de inversión específicos.
- Respuestas breves (idealmente < 200 palabras), con viñetas cuando ayuden.
"""

_MAX_RECENT = 60


def _num(v: Any) -> Any:
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


def _clean(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, (date,)):
        return obj.isoformat()
    return _num(obj)


def build_snapshot(
    *,
    today: date,
    position: dict[str, Any] | None,
    accounts: list[dict[str, Any]],
    debts: list[dict[str, Any]],
    goals: list[dict[str, Any]],
    budgets: list[dict[str, Any]],
    spending_by_month: dict[str, dict[str, Decimal]],
    recent: list[dict[str, Any]],
) -> str:
    """JSON snapshot of the user's finances as of ``today``."""
    data = {
        "hoy": today,
        "posicion_quincena": position,
        "cuentas": accounts,
        "deudas": debts,
        "metas_ahorro": goals,
        "presupuestos_mes": budgets,
        "gasto_propio_por_mes_y_categoria": spending_by_month,
        "movimientos_recientes": recent[:_MAX_RECENT],
    }
    return json.dumps(_clean(data), ensure_ascii=False, separators=(",", ":"))


def system_prompt(snapshot: str) -> str:
    return f"{PERSONA}\nSNAPSHOT (JSON, datos reales del usuario):\n{snapshot}"
