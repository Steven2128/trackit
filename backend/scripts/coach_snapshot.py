"""Print the coach's JSON snapshot of the user's finances (read-only).

Used by the `/coach` Claude Code skill so the coach runs on a Claude
subscription instead of the paid API. Run from the repo root:

    PYTHONPATH=backend python backend/scripts/coach_snapshot.py

Uses DATABASE_URL from the root .env (prod Neon). Never writes.
"""

import asyncio
import sys
import types

# Local dev machines may lack python-jose and run a newer FastAPI than the
# project pins; neither affects the snapshot being built.
if "jose" not in sys.modules:
    try:
        import jose  # noqa: F401
    except ModuleNotFoundError:
        _jose = types.ModuleType("jose")
        _jose.JWTError = Exception
        _jose.jwt = types.SimpleNamespace()
        sys.modules["jose"] = _jose
import fastapi.routing as _routing  # noqa: E402

_routing.is_body_allowed_for_status_code = lambda code: True

from sqlalchemy import select  # noqa: E402

from app.api.routes.coach import _load_snapshot  # noqa: E402
from app.db.session import AsyncSessionLocal  # noqa: E402
from app.models.user import User  # noqa: E402


async def main() -> None:
    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User))).scalars().first()
        if user is None:
            sys.exit("no user")
        sys.stdout.reconfigure(encoding="utf-8")
        print(await _load_snapshot(user, db))


if __name__ == "__main__":
    asyncio.run(main())
