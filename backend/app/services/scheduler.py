"""Background scheduler — daily counter reset."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from sqlalchemy import update

from app.database import SessionLocal
from app.db.models import ActivityLog, TgAccount

logger = logging.getLogger(__name__)


class BackgroundScheduler:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._last_reset_date: datetime | None = None

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._task = asyncio.create_task(self._loop())
        logger.info("Scheduler started")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        while True:
            try:
                await self._maybe_reset_daily()
            except Exception as e:
                logger.exception("Scheduler error: %s", e)
            await asyncio.sleep(60)

    async def _maybe_reset_daily(self) -> None:
        now = datetime.utcnow()
        if self._last_reset_date and self._last_reset_date.date() == now.date():
            return
        # Reset once per day around midnight UTC
        if now.hour == 0 and now.minute < 2:
            await self._reset_daily_counters()
            self._last_reset_date = now

    async def _reset_daily_counters(self) -> None:
        async with SessionLocal() as db:
            await db.execute(
                update(TgAccount).values(
                    likes_sent_today=0,
                    likes_received_today=0,
                    mutual_today=0,
                )
            )
            db.add(
                ActivityLog(
                    level="info",
                    source="scheduler",
                    message="Daily counters reset",
                )
            )
            await db.commit()
        logger.info("Daily account counters reset")


scheduler = BackgroundScheduler()
