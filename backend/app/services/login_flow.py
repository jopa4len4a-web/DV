"""Интерактивный вход в Telegram через TDLib."""
from __future__ import annotations

import asyncio
import logging
import re
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import ROOT, get_settings, resolve_session_dir
from app.db.models import ActivityLog, TgAccount
from app.services.tdlib_adapter import TdlibSession, SessionPasswordNeeded

logger = logging.getLogger(__name__)

_TTL = timedelta(minutes=12)


@dataclass
class PendingLogin:
    login_id: str
    label: str
    phone: str
    session_stem: str
    client: TdlibSession
    created_at: datetime = field(default_factory=datetime.utcnow)
    code_length: int = 5


class LoginFlow:
    def __init__(self) -> None:
        self._pending: dict[str, PendingLogin] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock(self, login_id: str) -> asyncio.Lock:
        if login_id not in self._locks:
            self._locks[login_id] = asyncio.Lock()
        return self._locks[login_id]

    async def _expire(self) -> None:
        now = datetime.utcnow()
        for lid, item in list(self._pending.items()):
            if now - item.created_at > _TTL:
                await self.cancel(lid)

    def _require_api(self) -> tuple[int, str]:
        s = get_settings()
        if not s.telegram_api_id or not s.telegram_api_hash:
            raise ValueError("Заполните TELEGRAM_API_ID и TELEGRAM_API_HASH в .env")
        return s.telegram_api_id, s.telegram_api_hash

    async def start(self, label: str, phone: str) -> dict:
        await self._expire()
        name = label.strip()
        if not name:
            raise ValueError("Укажите название аккаунта")
        normalized = normalize_phone(phone)
        if not normalized:
            raise ValueError("Некорректный номер телефона")
        api_id, api_hash = self._require_api()

        stem = unique_session_stem(name)
        session_dir = resolve_session_dir(stem)
        client = TdlibSession(str(session_dir), api_id, api_hash)
        try:
            await client.connect()
            if await client.is_user_authorized():
                await client.disconnect()
                raise ValueError("Эта сессия уже авторизована — выберите другое название")
            await client.send_code_request(normalized)
        except BaseException:
            try:
                await client.disconnect()
            except (Exception, asyncio.CancelledError):
                pass
            _remove_session_dir(session_dir)
            raise

        login_id = uuid.uuid4().hex
        self._pending[login_id] = PendingLogin(
            login_id=login_id,
            label=name,
            phone=normalized,
            session_stem=stem,
            client=client,
        )
        return {
            "login_id": login_id,
            "phone": normalized,
            "phone_masked": mask_phone(normalized),
            "code_length": 5,
        }

    async def resend(self, login_id: str) -> dict:
        item = self._require(login_id)
        async with self._lock(login_id):
            await item.client.send_code_request(item.phone)
            item.created_at = datetime.utcnow()
        return {"ok": True, "phone_masked": mask_phone(item.phone)}

    async def verify(
        self, db: AsyncSession, login_id: str, code: str, password: str = ""
    ) -> dict:
        item = self._require(login_id)
        digits = re.sub(r"\D", "", code or "")
        if len(digits) < 4:
            raise InvalidCode("Введите код из Telegram")

        async with self._lock(login_id):
            try:
                await item.client.sign_in(code=digits)
            except SessionPasswordNeeded:
                if not password:
                    return {"ok": False, "needs_password": True}
                await item.client.sign_in(password=password)
            except Exception as e:
                if "PASSWORD_REQUIRED" in str(e) or "password" in str(e).lower():
                    if not password:
                        return {"ok": False, "needs_password": True}
                    await item.client.sign_in(password=password)
                else:
                    raise
            account = await self._commit_client(db, item)
            await self._drop(login_id, disconnect=False)
            return {"ok": True, "needs_password": False, "account": account}

    async def verify_password(self, db: AsyncSession, login_id: str, password: str) -> dict:
        item = self._require(login_id)
        if not (password or "").strip():
            raise ValueError("Введите облачный пароль")
        async with self._lock(login_id):
            await item.client.sign_in(password=password.strip())
            account = await self._commit_client(db, item)
            await self._drop(login_id, disconnect=False)
            return {"ok": True, "account": account}

    async def cancel(self, login_id: str) -> None:
        item = self._pending.get(login_id)
        if not item:
            return
        await self._drop(login_id, disconnect=True)
        _remove_session_dir(resolve_session_dir(item.session_stem))

    def _require(self, login_id: str) -> PendingLogin:
        item = self._pending.get(login_id)
        if not item:
            raise KeyError("Сессия входа истекла — запросите код заново")
        if datetime.utcnow() - item.created_at > _TTL:
            raise KeyError("Сессия входа истекла — запросите код заново")
        return item

    async def _drop(self, login_id: str, disconnect: bool) -> None:
        item = self._pending.pop(login_id, None)
        self._locks.pop(login_id, None)
        if item and disconnect:
            try:
                await item.client.disconnect()
            except Exception:
                pass

    async def _commit_client(self, db: AsyncSession, item: PendingLogin) -> TgAccount:
        me = await item.client.get_me()
        await item.client.disconnect()
        phone = item.phone
        if getattr(me, "phone", None):
            phone = "+" + re.sub(r"\D", "", str(me.phone))
        account = TgAccount(
            label=item.label,
            phone=phone,
            session_path=f"sessions/{item.session_stem}",
            status="idle",
        )
        db.add(account)
        uname = f"@{me.username}" if getattr(me, "username", None) else (me.first_name or "")
        db.add(
            ActivityLog(
                level="info",
                source="accounts",
                message=f"Аккаунт добавлен: {item.label} {uname}".strip(),
            )
        )
        await db.flush()
        await db.refresh(account)
        return account


class InvalidCode(ValueError):
    """Неверный код подтверждения — отдельный сигнал для UI."""


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) < 10 or len(digits) > 15:
        return ""
    return "+" + digits


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 6:
        return phone
    return f"+{digits[:1 + max(0, len(digits) - 10)]} ••• ••• {digits[-4:-2]} {digits[-2:]}"


def unique_session_stem(label: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9_-]+", "-", (label or "").lower()).strip("-")[:32] or "acc"
    stem = base
    n = 2
    while (ROOT / "sessions" / stem).exists():
        stem = f"{base}-{n}"
        n += 1
    return stem


def _remove_session_dir(path: Path) -> None:
    try:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
    except OSError:
        pass


def describe_auth_error(exc: Exception) -> tuple[str, str]:
    """(code, message) для HTTP-ответа."""
    if isinstance(exc, InvalidCode):
        return "invalid_code", "Неверный код"
    text = str(exc).strip() or exc.__class__.__name__
    low = text.lower()
    if "invalid" in low and "code" in low:
        return "invalid_code", "Неверный код"
    if "expired" in low:
        return "expired", "Код устарел — запросите новый"
    if "invalid" in low and "phone" in low:
        return "bad_phone", "Некорректный номер телефона"
    if "banned" in low:
        return "banned", "Этот номер заблокирован в Telegram"
    if "flood" in low:
        return "flood", "Слишком много попыток. Подождите и попробуйте снова"
    if "password" in low:
        return "bad_password", "Неверный облачный пароль"
    if isinstance(exc, KeyError):
        return "expired", str(exc)
    return "error", text[:300]


login_flow = LoginFlow()
