"""Centralized TDLib session pool with reconnect logic."""
from __future__ import annotations

import asyncio
import logging

from app.db.models import TgAccount
from app.services.daivinchik_client import DaivinchikClient

logger = logging.getLogger(__name__)


class SessionManager:
    def __init__(self) -> None:
        self._clients: dict[int, DaivinchikClient] = {}
        self._locks: dict[int, asyncio.Lock] = {}

    def _lock(self, account_id: int) -> asyncio.Lock:
        if account_id not in self._locks:
            self._locks[account_id] = asyncio.Lock()
        return self._locks[account_id]

    async def get(self, account: TgAccount) -> DaivinchikClient:
        async with self._lock(account.id):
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

        client = DaivinchikClient(account.session_path)
        try:
            await client.connect()
            self._clients[account.id] = client
            logger.info("Session connected: account %s", account.id)
            return client
        except RuntimeError as e:
            # Don't let reconnect failures destroy the session files
            if "не авторизована" in str(e):
                logger.warning(
                    "Session for account %s not authorized — keeping files, "
                    "removing from pool",
                    account.id,
                )
            try:
                await client.disconnect()
            except Exception:
                pass
            raise
        except Exception:
            try:
                await client.disconnect()
            except Exception:
                pass
            raise

    async def release(self, account_id: int) -> None:
        client = self._clients.pop(account_id, None)
        if client:
            try:
                await client.disconnect()
            except Exception:
                pass
        self._locks.pop(account_id, None)

    async def release_all(self) -> None:
        for aid in list(self._clients.keys()):
            await self.release(aid)


session_manager = SessionManager()
