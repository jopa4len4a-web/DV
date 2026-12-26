"""Centralized Telethon session pool with reconnect logic."""
from __future__ import annotations

import asyncio
import logging
import sqlite3

from app.db.models import TgAccount
from app.services.daivinchik_client import DaivinchikClient

logger = logging.getLogger(__name__)


class SessionManager:
    def __init__(self) -> None:
        self._clients: dict[int, DaivinchikClient] = {}
        self._locks: dict[int, asyncio.Lock] = {}
        self._path_locks: dict[str, asyncio.Lock] = {}

    def _lock(self, account_id: int) -> asyncio.Lock:
        if account_id not in self._locks:
            self._locks[account_id] = asyncio.Lock()
        return self._locks[account_id]

    def _path_lock(self, session_path: str) -> asyncio.Lock:
        key = (session_path or "").lower()
        if key not in self._path_locks:
            self._path_locks[key] = asyncio.Lock()
        return self._path_locks[key]

    async def get(self, account: TgAccount) -> DaivinchikClient:
        async with self._lock(account.id):
            async with self._path_lock(account.session_path):
                return await self._get_unlocked(account)

    async def _get_unlocked(self, account: TgAccount) -> DaivinchikClient:
        client = self._clients.get(account.id)
        if client and client._client and client._client.is_connected():
            return client
        if client:
            try:
                await client.disconnect()
            except Exception:
                logger.debug("disconnect before reconnect failed", exc_info=True)
            self._clients.pop(account.id, None)
            # Windows SQLite: lock может держаться долю секунды после disconnect
            await asyncio.sleep(0.4)

        last_err: Exception | None = None
        for attempt in range(6):
            client = DaivinchikClient(account.session_path)
            try:
                await client.connect()
                self._clients[account.id] = client
                logger.info("Session connected: account %s", account.id)
                return client
            except (sqlite3.OperationalError, OSError) as e:
                last_err = e
                msg = str(e).lower()
                try:
                    await client.disconnect()
                except Exception:
                    pass
                if "locked" in msg or "busy" in msg:
                    wait = 0.5 * (attempt + 1)
                    logger.warning(
                        "Session DB locked for account %s (try %s), wait %.1fs",
                        account.id,
                        attempt + 1,
                        wait,
                    )
                    await asyncio.sleep(wait)
                    continue
                raise
            except Exception:
                try:
                    await client.disconnect()
                except Exception:
                    pass
                raise
        assert last_err is not None
        raise last_err

    async def release(self, account_id: int) -> None:
        client = self._clients.pop(account_id, None)
        if client:
            try:
                await client.disconnect()
            except Exception:
                pass
            await asyncio.sleep(0.2)
        self._locks.pop(account_id, None)

    async def release_all(self) -> None:
        for aid in list(self._clients.keys()):
            await self.release(aid)


session_manager = SessionManager()
