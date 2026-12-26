"""Дедупликация лидов по username — не должна плодить дубли на @ivan и ivan."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import func, select

from app.database import Base, SessionLocal, engine
from app.db import models  # noqa: F401
from app.db.models import Lead, TgAccount
from app.services.lead_handler import LeadHandler
from tools._console import setup as setup_console

setup_console()


async def main() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    tag = uuid4().hex[:8]
    uname = f"ivan_{tag}"

    async with SessionLocal() as db:
        acc = TgAccount(label=f"t-{tag}", session_path=f"sessions/t-{tag}")
        db.add(acc)
        await db.flush()
        acc_id = acc.id

        h = LeadHandler(db)
        first = await h.get_or_create_lead(acc_id, 0, uname, "Ivan")
        second = await h.get_or_create_lead(acc_id, 0, f"@{uname}", "Ivan")
        assert first.id == second.id, "Должен склеить ivan и @ivan"

        with_id = await h.get_or_create_lead(acc_id, 12345, uname, "Ivan")
        assert with_id.id == first.id
        assert with_id.tg_user_id == 12345

        other = await h.get_or_create_lead(acc_id, 0, f"maria_{tag}", "Maria")
        assert other.id != first.id, "Разные username — разные лиды"

        from app.services.worker import worker

        try:
            await worker.send_lead_message(db, first.id, "   ")
            raise AssertionError("пустое сообщение должно отбрасываться")
        except ValueError:
            pass

        try:
            await worker.send_lead_message(db, 999999999, "hi")
            raise AssertionError("несуществующий лид должен давать KeyError")
        except KeyError:
            pass

        await db.commit()

    async with SessionLocal() as db:
        count = (
            await db.execute(select(func.count(Lead.id)).where(Lead.account_id == acc_id))
        ).scalar()
        assert count == 2, f"Ожидали 2 лида у тестового аккаунта, получили {count}"

    print("Lead dedup tests passed")


if __name__ == "__main__":
    asyncio.run(main())
