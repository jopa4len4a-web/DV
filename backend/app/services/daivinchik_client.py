"""Telethon client for Leonardo Daivinchik (@leomatchbot) automation."""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from telethon import TelegramClient, events
from telethon.tl.custom.message import Message

from app.config import get_settings
from app.services.bot_parser import (
    ACK_FALLBACK_TEXTS,
    BTN_ACCEPT,
    BTN_CONFIRM_YES,
    BTN_CONFIRM_PROFILE,
    BTN_DECLINE,
    BTN_DISLIKE,
    BTN_DONE,
    BTN_EDIT_PROFILE,
    BTN_GENDER_F,
    BTN_GENDER_M,
    BTN_LANGUAGE_EN,
    BTN_LANGUAGE_RU,
    BTN_LETS_START,
    BTN_LIKE,
    BTN_LOOKING_F,
    BTN_LOOKING_M,
    BTN_MENU_FEED,
    BTN_MENU_INCOMING,
    BTN_MY_PROFILE,
    BTN_REGISTER,
    detect_signal,
    extract_username,
    is_ack_button,
    is_bot_error,
    is_incoming_prompt,
    is_info_screen,
    is_language_prompt,
    is_main_menu,
    is_mutual_message,
    is_profile_card,
    is_verification_prompt,
    is_welcome_prompt,
    parse_profile_card,
    wants_female_gender,
    wants_male,
)
from app.services.profile_filter import ParsedProfile

logger = logging.getLogger(__name__)


@dataclass
class BotState:
    in_feed: bool = False
    last_profile: ParsedProfile | None = None
    last_signal: str | None = None
    feed_enter_attempts: int = 0


@dataclass
class SwipeResult:
    action: str
    profile: ParsedProfile | None = None
    mutual: bool = False
    contact_username: str = ""
    error: str = ""
    signal: str | None = None


class DaivinchikClient:
    """User-account Telethon session talking to Daivinchik bot."""

    def __init__(self, session_path: str, bot_username: str | None = None) -> None:
        s = get_settings()
        self.session_path = session_path
        self.bot = (bot_username or s.daivinchik_bot).lstrip("@")
        self.api_id = s.telegram_api_id
        self.api_hash = s.telegram_api_hash
        self._client: TelegramClient | None = None
        self._bot_id: int | None = None
        self.state = BotState()
        self._bot_queue: asyncio.Queue[Message] = asyncio.Queue()
        self._dm_queue: asyncio.Queue[tuple[int, str, str]] = asyncio.Queue()
        self._acked_msg_ids: set[int] = set()

    async def connect(self) -> None:
        if not self.api_id or not self.api_hash:
            raise RuntimeError("TELEGRAM_API_ID and TELEGRAM_API_HASH required")
        from app.config import resolve_session_path

        path = resolve_session_path(self.session_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        session_file = Path(str(path) + ".session")
        if not session_file.exists():
            raise RuntimeError("Сессия Telegram недоступна")
        self._client = TelegramClient(str(path), self.api_id, self.api_hash)
        # SQLite session: ждать при busy вместо мгновенного database is locked
        try:
            conn = getattr(self._client.session, "_conn", None)
            if conn is not None:
                conn.execute("PRAGMA busy_timeout=30000")
        except Exception:
            pass
        await self._client.connect()
        try:
            conn = getattr(self._client.session, "_conn", None)
            if conn is not None:
                conn.execute("PRAGMA busy_timeout=30000")
        except Exception:
            pass
        if not await self._client.is_user_authorized():
            raise RuntimeError("Сессия Telegram не авторизована")

        entity = await self._client.get_entity(self.bot)
        self._bot_id = entity.id
        bot_id = self._bot_id

        @self._client.on(events.NewMessage(from_users=bot_id))
        async def _on_bot(event: events.NewMessage.Event) -> None:
            await self._bot_queue.put(event.message)
            sig = detect_signal(event.raw_text or "")
            if sig:
                self.state.last_signal = sig

        @self._client.on(events.NewMessage(incoming=True))
        async def _on_dm(event: events.NewMessage.Event) -> None:
            if not event.is_private or not event.sender_id:
                return
            if event.sender_id == bot_id:
                return
            sender = await event.get_sender()
            if sender and getattr(sender, "bot", False):
                return
            uname = getattr(sender, "username", "") or ""
            display = uname or getattr(sender, "first_name", "") or str(event.sender_id)
            await self._dm_queue.put((event.sender_id, display, event.raw_text or ""))

        logger.debug("Connected session %s → @%s", self.session_path, self.bot)

    async def disconnect(self) -> None:
        if self._client:
            try:
                await self._client.disconnect()
            finally:
                # Закрыть SQLite session явно — иначе Windows держит .session-journal
                try:
                    session = getattr(self._client, "session", None)
                    if session is not None and hasattr(session, "close"):
                        session.close()
                except Exception:
                    pass
                self._client = None

    @property
    def client(self) -> TelegramClient:
        if not self._client:
            raise RuntimeError("Client not connected")
        return self._client

    async def _drain_queue(self) -> None:
        while not self._bot_queue.empty():
            try:
                self._bot_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    async def send_bot(self, text: str) -> Message:
        await self._drain_queue()
        msg = await self.client.send_message(self.bot, text)
        await asyncio.sleep(1.0 + len(text) * 0.01)
        return msg

    async def wait_bot_reply(self, timeout: float = 14.0) -> Message | None:
        try:
            return await asyncio.wait_for(self._bot_queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    async def _wait_bot_burst(self, timeout: float = 12.0, idle: float = 1.4) -> Message | None:
        """Ждёт пачку сообщений бота и возвращает ПОСЛЕДНЕЕ (не старое с кнопками)."""
        first = await self.wait_bot_reply(timeout=timeout)
        if not first:
            return await self._latest_bot_message()
        latest = first
        loop = asyncio.get_running_loop()
        deadline = loop.time() + idle
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            nxt = await self.wait_bot_reply(timeout=remaining)
            if not nxt:
                break
            latest = nxt
            deadline = loop.time() + idle
        return latest

    def _buttons_from_markup(self, markup) -> list[tuple[str, bytes | None, str]]:
        out: list[tuple[str, bytes | None, str]] = []
        if not markup:
            return out
        rows = getattr(markup, "rows", None) or []
        is_inline = "Inline" in markup.__class__.__name__
        for row in rows:
            for btn in getattr(row, "buttons", []) or []:
                text = getattr(btn, "text", None) or ""
                if not isinstance(text, str):
                    text = getattr(text, "text", "") or str(text or "")
                data = getattr(btn, "data", None)
                if is_inline and data is not None:
                    out.append((text, data, "inline"))
                else:
                    out.append((text, None, "reply"))
        return out

    def _all_buttons(self, msg: Message) -> list[tuple[str, bytes | None, str]]:
        """Кнопки сообщения: Telethon .buttons + reply_markup."""
        out: list[tuple[str, bytes | None, str]] = []
        seen: set[str] = set()

        def add(text: str, data: bytes | None, kind: str) -> None:
            t = (text or "").strip()
            if not t or t in seen:
                return
            seen.add(t)
            out.append((t, data, kind))

        try:
            rows = getattr(msg, "buttons", None)
            if rows:
                for row in rows:
                    for btn in row:
                        text = getattr(btn, "text", "") or ""
                        data = getattr(btn, "data", None)
                        kind = "inline" if data is not None else "reply"
                        add(text, data, kind)
        except Exception:
            logger.debug("msg.buttons parse failed", exc_info=True)

        for text, data, kind in self._buttons_from_markup(getattr(msg, "reply_markup", None)):
            add(text, data, kind)
        return out

    async def _recent_bot_messages(self, limit: int = 8) -> list[Message]:
        msgs = await self.client.get_messages(self.bot, limit=limit)
        return [m for m in msgs if m]

    async def _refresh_message(self, msg: Message | None) -> Message | None:
        """Перечитывает сообщение из истории — на NewMessage часто нет reply-клавиатуры."""
        if not msg:
            return await self._latest_bot_message()
        try:
            mid = getattr(msg, "id", None)
            if mid is not None:
                fetched = await self.client.get_messages(self.bot, ids=mid)
                if fetched:
                    return fetched
        except Exception:
            logger.debug("refresh by id failed", exc_info=True)
        # Ищем то же текст среди последних
        text = self._msg_text(msg)
        for m in await self._recent_bot_messages(10):
            if self._msg_text(m) == text and self._all_buttons(m):
                return m
        latest = await self._latest_bot_message()
        return latest or msg

    async def _prefer_message_with_buttons(self, msg: Message | None) -> Message | None:
        # Больше не подменяем последнее сообщение старым с кнопками — ломает возраст/пол
        return msg

    async def _send_choice(self, msg: Message, labels: list[str]) -> bool:
        """Клик по кнопке выбора или отправка её текста (Я девушка / Парни)."""
        refreshed = await self._refresh_message(msg)
        if refreshed:
            msg = refreshed
        # Не слать «Парни» текстом, если бот уже ждёт био/имя/возраст
        prompt = self._msg_text(msg).lower()
        if self._is_bio_prompt(prompt) or self._is_name_prompt(prompt) or self._is_age_prompt(
            prompt
        ):
            logger.warning(
                "Choice aborted — prompt is text field, not choice: %r", prompt[:80]
            )
            return False
        if await self._click_labeled(msg, labels, allow_stale=False):
            return True
        # Клавиатура могла остаться от предыдущего сообщения
        if await self._click_labeled(msg, labels, allow_stale=True):
            return True
        label = labels[0]
        logger.info("Choice fallback send: %r", label)
        await self.send_bot(label)
        return True

    async def _collect_visible_buttons(
        self, msg: Message | None, *, allow_stale: bool = True
    ) -> tuple[Message | None, list[tuple[str, bytes | None, str]]]:
        """Кнопки текущего сообщения. stale — только если на сообщении нет своей клавиатуры."""
        if msg:
            current = self._all_buttons(msg)
            if current:
                return msg, current
        if not allow_stale:
            return msg, []

        merged: list[tuple[str, bytes | None, str]] = []
        seen: set[str] = set()
        best: Message | None = msg
        try:
            recent = await self._recent_bot_messages(8)
        except Exception:
            recent = []
        for m in recent:
            btns = self._all_buttons(m)
            if not btns:
                continue
            if best is None or best is msg:
                best = m
            for text, data, kind in btns:
                if text in seen:
                    continue
                seen.add(text)
                merged.append((text, data, kind))
            if merged:
                break
        return best, merged

    async def _press_button(
        self, msg: Message, text: str, data: bytes | None, kind: str
    ) -> bool:
        """Жмёт кнопку. Для reply — сначала btn.click(), текст только как запасной вариант."""
        try:
            if kind == "inline" and data is not None:
                await msg.click(data=data)
                await asyncio.sleep(1.2)
                return True
        except Exception:
            logger.debug("inline click failed", exc_info=True)
        try:
            rows = getattr(msg, "buttons", None) or []
            for row in rows:
                for btn in row:
                    if (getattr(btn, "text", "") or "") == text:
                        await btn.click()
                        await asyncio.sleep(1.2)
                        return True
        except Exception:
            logger.debug("btn.click failed for %r", text, exc_info=True)
        # ReplyKeyboard: отправка текста кнопки = нажатие (только если это не меню 1/2/start)
        try:
            await self.send_bot(text)
            await asyncio.sleep(1.2)
            return True
        except Exception:
            logger.warning("Failed to press button %r", text, exc_info=True)
            return False

    async def find_feed_profile_message(self) -> Message | None:
        """Ищет анкету ленты в недавних сообщениях (не своё превью / не меню)."""
        try:
            recent = await self._recent_bot_messages(15)
        except Exception:
            recent = []
        for m in recent:
            text = self._msg_text(m)
            if not text:
                continue
            if is_main_menu(text) or is_verification_prompt(text):
                continue
            if not is_profile_card(text):
                continue
            # Своя анкета после /start — пропускаем, если рядом нет ❤️/👎
            buttons = self._all_buttons(m)
            labels = " ".join(t for t, _, _ in buttons)
            if buttons and not (BTN_LIKE.search(labels) or BTN_DISLIKE.search(labels)):
                # Может быть reply-клавиатура на другом сообщении — всё равно ок, если карточка чужая
                pass
            return m
        return None

    async def open_feed(self, *, allow_start: bool = False) -> Message | None:
        """Открыть ленту. /start — только если allow_start и иначе никак."""
        profile_msg = await self.find_feed_profile_message()
        if profile_msg:
            self.state.in_feed = True
            return profile_msg

        msg = await self._latest_bot_message()
        raw = self._msg_text(msg).lower() if msg else ""

        if msg and is_verification_prompt(raw):
            self.state.last_signal = "captcha"
            return msg

        # Уже главное меню — один раз жмём пункт 1 (текст «1», не «1 🚀» спамом)
        if msg and is_main_menu(raw):
            clicked = await self._click(msg, BTN_MENU_FEED, allow_stale=False)
            if not clicked:
                await self.send_bot("1")
            await asyncio.sleep(2.0)
            profile_msg = await self.find_feed_profile_message()
            if profile_msg:
                self.state.in_feed = True
                return profile_msg
            burst = await self._wait_bot_burst(timeout=8)
            if burst and is_profile_card(self._msg_text(burst)):
                self.state.in_feed = True
                return burst
            self.state.in_feed = False
            return burst

        if not allow_start:
            logger.info("open_feed: no profile/menu, skip /start to avoid spam")
            self.state.in_feed = False
            return None

        # Редкий холодный старт
        await self.send_bot("/start")
        await asyncio.sleep(2.0)
        msg = await self._wait_bot_burst(timeout=10)
        raw = self._msg_text(msg).lower() if msg else ""
        if msg and is_main_menu(raw):
            await self.send_bot("1")
            await asyncio.sleep(2.0)
            profile_msg = await self.find_feed_profile_message()
            if profile_msg:
                self.state.in_feed = True
                return profile_msg
        return await self.find_feed_profile_message()

    async def open_incoming(self) -> Message | None:
        """Входящие без /start — только из меню, если оно уже на экране."""
        msg = await self._latest_bot_message()
        raw = self._msg_text(msg).lower() if msg else ""
        if msg and (is_incoming_prompt(raw) or ("лайк" in raw and "нет" in raw)):
            return msg
        if msg and is_main_menu(raw):
            if not await self._click(msg, BTN_MENU_INCOMING, allow_stale=False):
                await self.send_bot("2")
            return await self._wait_bot_burst(timeout=10)
        logger.info("open_incoming: skip — not on menu (no /start)")
        return None

    async def _click(
        self,
        msg: Message,
        pattern: re.Pattern[str],
        *,
        allow_stale: bool = True,
    ) -> bool:
        target, buttons = await self._collect_visible_buttons(msg, allow_stale=allow_stale)
        msg = target or msg
        for text, data, kind in buttons:
            if not pattern.search(text):
                continue
            return await self._press_button(msg, text, data, kind)
        try:
            rows = getattr(msg, "buttons", None) or []
            for row in rows:
                for btn in row:
                    text = getattr(btn, "text", "") or ""
                    if pattern.search(text):
                        await btn.click()
                        await asyncio.sleep(1.2)
                        return True
        except Exception:
            logger.debug("button.click failed", exc_info=True)
        return False

    async def _click_labeled(
        self,
        msg: Message,
        labels: list[str],
        *,
        allow_stale: bool = False,
    ) -> bool:
        """Жмёт кнопку по точному/почти точному тексту (Парни / Девушки / Я девушка)."""
        target, buttons = await self._collect_visible_buttons(msg, allow_stale=allow_stale)
        msg = target or msg
        norms = [(lab.lower().strip(), lab) for lab in labels if lab.strip()]
        # 1) точное совпадение (без учёта регистра)
        for text, data, kind in buttons:
            tl = text.lower().strip()
            for lab, _ in norms:
                if tl == lab or tl.endswith(lab) or lab == tl:
                    logger.info("Click labeled exact: %r (want %r)", text, lab)
                    return await self._press_button(msg, text, data, kind)
        # 2) кнопка содержит ярлык целиком как слово
        for text, data, kind in buttons:
            tl = text.lower().strip()
            for lab, _ in norms:
                if lab in tl and not tl.startswith("я "):
                    logger.info("Click labeled soft: %r (want %r)", text, lab)
                    return await self._press_button(msg, text, data, kind)
        # 3) для пола — «Я …»
        for text, data, kind in buttons:
            tl = text.lower().strip()
            for lab, _ in norms:
                if lab in tl:
                    logger.info("Click labeled any: %r (want %r)", text, lab)
                    return await self._press_button(msg, text, data, kind)
        logger.warning(
            "Labeled buttons not found. want=%s have=%s",
            labels,
            [t for t, _, _ in buttons],
        )
        return False

    async def _click_any(
        self,
        msg: Message,
        patterns: list[re.Pattern[str]],
        *,
        allow_stale: bool = True,
    ) -> bool:
        for pat in patterns:
            if await self._click(msg, pat, allow_stale=allow_stale):
                return True
        return False

    def _has_button(self, msg: Message, pattern: re.Pattern[str]) -> bool:
        return any(pattern.search(text) for text, _, _ in self._all_buttons(msg))

    @staticmethod
    def _msg_text(msg: Message | None) -> str:
        if not msg:
            return ""
        return (getattr(msg, "message", None) or getattr(msg, "raw_text", None) or "").strip()

    async def _latest_bot_message(self) -> Message | None:
        msgs = await self._recent_bot_messages(8)
        for m in msgs:
            if self._msg_text(m) or self._all_buttons(m):
                return m
        return None

    async def _pick_language(self, msg: Message) -> bool:
        if await self._click(msg, BTN_LANGUAGE_RU):
            return True
        _, buttons = await self._collect_visible_buttons(msg)
        for text, data, kind in buttons:
            if BTN_LANGUAGE_RU.search(text):
                return await self._press_button(msg, text, data, kind)
        return await self._click(msg, BTN_LANGUAGE_EN)

    async def _click_ack(self, msg: Message, *, force_text: bool = False) -> bool:
        """Жмёт Ok / Скрыть / Давай начнем. Никогда на вопросах анкеты."""
        text = self._msg_text(msg)
        if self._is_wizard_prompt(text) or self._is_age_prompt(text) or self._is_name_prompt(text):
            logger.info("Skip ack on wizard prompt: %r", text[:80])
            return False
        if self._is_gender_self_prompt(text) or self._is_looking_prompt(text):
            logger.info("Skip ack on choice prompt: %r", text[:80])
            return False

        # Только кнопки ЭТОГО сообщения — не достаём старый 👌 Ok с прошлого шага
        target, buttons = await self._collect_visible_buttons(msg, allow_stale=False)
        msg = target or msg
        mid = getattr(msg, "id", None)
        if mid is not None and mid in self._acked_msg_ids:
            logger.info("Skip ack, already clicked msg id=%s", mid)
            return False

        priority = [
            BTN_LETS_START,
            re.compile(r"(?:ok(?:ay)?|ок)", re.I),
            re.compile(r"скрыть|hide|закрыть|close", re.I),
            re.compile(r"мне\s+не\s+интересн|not\s+interested", re.I),
            re.compile(r"понятно|ясно|хорошо|понял|got\s+it|согласен|принимаю", re.I),
        ]
        for pat in priority:
            for btext, data, kind in buttons:
                if is_ack_button(btext) and pat.search(btext):
                    logger.info("Ack click: %r", btext)
                    ok = await self._press_button(msg, btext, data, kind)
                    if ok and mid is not None:
                        self._acked_msg_ids.add(mid)
                    return ok

        for btext, data, kind in buttons:
            if is_ack_button(btext):
                logger.info("Ack click (any): %r", btext)
                ok = await self._press_button(msg, btext, data, kind)
                if ok and mid is not None:
                    self._acked_msg_ids.add(mid)
                return ok

        # Текст только на явном инфо-экране и только один раз Ok
        if force_text and is_info_screen(text):
            if mid is not None and mid in self._acked_msg_ids:
                return False
            logger.info("Ack fallback send: Ok")
            await self.send_bot("Ok")
            if mid is not None:
                self._acked_msg_ids.add(mid)
            reply = await self._wait_bot_burst(timeout=6, idle=1.0)
            if reply and not is_bot_error(self._msg_text(reply)):
                # Если бот всё ещё на том же инфо — не считаем успехом зацикливания
                if is_info_screen(self._msg_text(reply)) and self._msg_text(reply)[:40] == text[:40]:
                    return False
                return True
        return False

    async def _advance_dialog(self, msg: Message | None, *, for_profile: bool = False) -> Message | None:
        """Язык, инфо-экраны (Ok/Скрыть), меню — без слепой отправки имени."""
        for _ in range(20):
            if not msg:
                msg = await self._latest_bot_message()
            if not msg:
                return None

            text = self._msg_text(msg)
            lower = text.lower()
            buttons = self._all_buttons(msg)  # только текущее сообщение
            has_ack = any(is_ack_button(t) for t, _, _ in buttons)
            info = is_info_screen(text) or is_welcome_prompt(text)
            wizard = self._is_wizard_prompt(lower) or self._looks_like_choice_step(msg, text)

            logger.info(
                "Advance: text=%r buttons=%s info=%s wizard=%s",
                text[:120],
                [t for t, _, _ in buttons],
                info,
                wizard,
            )

            if is_language_prompt(text) or any(
                BTN_LANGUAGE_RU.search(t) or BTN_LANGUAGE_EN.search(t) for t, _, _ in buttons
            ):
                if await self._pick_language(msg):
                    msg = await self._wait_bot_burst(timeout=12)
                    continue
                return msg

            # Вопросы мастера анкеты — сразу отдаём заполнялке, без Ok
            if wizard:
                return msg

            # Инфо / дисклеймер — один раз на сообщение
            if info and has_ack:
                if await self._click_ack(msg, force_text=False):
                    msg = await self._wait_bot_burst(timeout=12)
                    continue
                # Уже жали это сообщение — тянем свежее из истории
                msg = await self._latest_bot_message()
                if msg and self._msg_text(msg)[:40] == text[:40]:
                    break
                continue
            if info and not has_ack:
                if await self._click_ack(msg, force_text=True):
                    msg = await self._wait_bot_burst(timeout=12)
                    continue
                msg = await self._latest_bot_message()
                continue

            if is_bot_error(text):
                logger.warning("Daivinchik bot error: %s", text[:120])
                # Меню 1–5 после ошибки — выходим, не крутимся
                if any(
                    re.match(r"^\d", t.strip()) for t, _, _ in buttons
                ) and any(
                    "смотреть" in (self._msg_text(msg) or "").lower()
                    or t.strip() in {"1", "2", "3", "4", "5"}
                    or "🚀" in t
                    for t, _, _ in buttons
                ):
                    break
                if await self._click_any(
                    msg,
                    [
                        BTN_REGISTER,
                        BTN_EDIT_PROFILE,
                        BTN_MY_PROFILE,
                        BTN_MENU_FEED,
                    ],
                    allow_stale=False,
                ):
                    msg = await self._wait_bot_burst(timeout=10)
                    continue
                break

            if for_profile:
                # На «Все верно?» — только Да, никогда «Изменить анкету»
                if self._is_confirm_prompt(text):
                    return msg
                if await self._click_any(
                    msg,
                    [
                        BTN_REGISTER,
                        BTN_MY_PROFILE,
                        BTN_EDIT_PROFILE,
                    ],
                    allow_stale=False,
                ):
                    msg = await self._wait_bot_burst(timeout=10)
                    continue
            elif await self._click(msg, BTN_MENU_FEED, allow_stale=False):
                msg = await self._wait_bot_burst(timeout=10)
                continue

            break
        return msg

    async def start_bot(self, *, for_profile: bool = False) -> Message | None:
        await self.send_bot("/start")
        msg = await self._wait_bot_burst()
        return await self._advance_dialog(msg, for_profile=for_profile)

    @staticmethod
    def _is_wizard_prompt(text: str) -> bool:
        t = (text or "").lower()
        # Главное меню бота — не мастер анкеты
        if re.search(
            r"смотреть\s+анкет|заполнить\s+анкету\s+заново|изменить\s+фото|изменить\s+текст",
            t,
        ):
            return False
        keys = (
            "имя",
            "зовут",
            "называть",
            "звать",
            "возраст",
            "сколько тебе",
            "сколько лет",
            "только цифры",
            "укажи правильный",
            "город",
            "кто ты",
            "ты парень",
            "ты девуш",
            "твой пол",
            "с полом",
            "полом",
            "определимся",
            "кого ищешь",
            "кого хочешь",
            "кого показывать",
            "кого мне",
            "показывать",
            "о себе",
            "расскаж",
            "пришли",
            "своё фото",
            "свое фото",
            "запиши видео",
            "телефон",
            "номер телефона",
            "your name",
            "your age",
            "your city",
            "как мне тебя",
            "как тебя",
            "все верно",
            "всё верно",
            "так выглядит",
            "подтверди",
        )
        return any(k in t for k in keys)

    @staticmethod
    def _is_name_prompt(text: str) -> bool:
        t = (text or "").lower()
        return any(
            k in t
            for k in (
                "имя",
                "зовут",
                "называть",
                "звать",
                "your name",
                "call you",
                "как тебя",
                "как меня",
                "как мне тебя",
            )
        )

    @staticmethod
    def _is_age_prompt(text: str) -> bool:
        t = (text or "").lower()
        if "возраст" in t or "your age" in t or "how old" in t:
            return True
        if "только цифры" in t or "укажи правильный" in t:
            return True
        if "лет" in t and ("сколько" in t or "твой" in t or "тебе" in t):
            return True
        return "сколько тебе" in t or "сколько лет" in t

    @staticmethod
    def _is_gender_self_prompt(text: str) -> bool:
        t = (text or "").lower()
        if re.search(r"\bпол(?:ом|а|у)?\b", t) and (
            "определ" in t or "выбер" in t or "твой" in t or "ваш" in t or "кто" in t
        ):
            return True
        return any(
            k in t
            for k in (
                "кто ты",
                "ты парень",
                "ты девуш",
                "твой пол",
                "ваш пол",
                "с полом",
                "полом",
                "определимся",
                "выбери пол",
                "you a guy",
                "you a girl",
                "your gender",
            )
        )

    @staticmethod
    def _is_looking_prompt(text: str) -> bool:
        t = (text or "").lower()
        # Не путать с био «расскажи… кого хочешь найти»
        if any(k in t for k in ("расскаж", "о себе", "опис", "чем предлага")):
            return False
        return any(
            k in t
            for k in (
                "кого показывать",
                "кого мне показывать",
                "кого мне",
                "кого искать",
                "кого ищешь",
                "кого показать",
                "показывать?",
                "who to show",
                "interested in",
            )
        ) or (t.strip().startswith("кого ") and "найти" not in t)

    @staticmethod
    def _is_bio_prompt(text: str) -> bool:
        t = (text or "").lower()
        return any(
            k in t
            for k in (
                "расскаж",
                "о себе",
                "опис",
                "чем предлага",
                "поможет лучше",
                "about yourself",
            )
        )

    @staticmethod
    def _is_confirm_prompt(text: str) -> bool:
        t = (text or "").lower()
        return any(
            k in t
            for k in (
                "все верно",
                "всё верно",
                "верно?",
                "всё правильно",
                "все правильно",
                "так выглядит",
                "подтверди",
            )
        )

    @staticmethod
    def _is_phone_prompt(text: str) -> bool:
        t = (text or "").lower()
        return any(
            k in t
            for k in (
                "номер телефона",
                "свой номер",
                "отправь номер",
                "поделись номером",
                "телефон",
                "phone number",
                "share your phone",
                "отправить номер",
                "укажи номер",
            )
        ) or ("номер" in t and ("отправ" in t or "подел" in t or "укаж" in t))

    def _looks_like_choice_step(self, msg: Message | None, text: str = "") -> bool:
        """Пол / кого показывать — по тексту или по кнопкам Я парень / Парни."""
        if self._is_gender_self_prompt(text) or self._is_looking_prompt(text):
            return True
        if not msg:
            return False
        labels = " ".join(t.lower() for t, _, _ in self._all_buttons(msg))
        if "я парень" in labels or "я девуш" in labels:
            return True
        if re.search(r"(^|\s)парни(\s|$)", labels) or re.search(r"(^|\s)девуш", labels):
            return True
        return False

    async def _enter_profile_wizard(self) -> Message | None:
        self._acked_msg_ids.clear()
        msg = await self.start_bot(for_profile=True)
        msg = await self._advance_dialog(msg, for_profile=True)
        for _ in range(12):
            if not msg:
                break
            raw = self._msg_text(msg)
            text = raw.lower()
            if self._is_wizard_prompt(text) or self._looks_like_choice_step(msg, text):
                return msg
            if is_info_screen(raw) or is_language_prompt(raw) or is_bot_error(raw):
                msg = await self._advance_dialog(msg, for_profile=True)
                continue
            confirm = any(w in text for w in ("заново", "уверен", "точно", "изменить анкет"))
            clicked = False
            if confirm:
                clicked = await self._click(msg, BTN_CONFIRM_YES, allow_stale=False)
            if not clicked:
                clicked = await self._click_any(
                    msg,
                    [BTN_EDIT_PROFILE, BTN_MY_PROFILE, BTN_REGISTER],
                    allow_stale=False,
                )
            if clicked:
                msg = await self._wait_bot_burst(timeout=10)
                msg = await self._advance_dialog(msg, for_profile=True)
                continue
            if is_info_screen(raw):
                if await self._click_ack(msg, force_text=True):
                    msg = await self._wait_bot_burst(timeout=10)
                    msg = await self._advance_dialog(msg, for_profile=True)
                    continue
            break

        if msg and (
            self._is_wizard_prompt(self._msg_text(msg))
            or self._looks_like_choice_step(msg, self._msg_text(msg))
        ):
            return msg

        if msg and await self._click_any(
            msg, [BTN_MY_PROFILE, BTN_EDIT_PROFILE, BTN_REGISTER], allow_stale=False
        ):
            msg = await self._wait_bot_burst(timeout=10) or msg
            msg = await self._advance_dialog(msg, for_profile=True)
        return msg

    async def _fill_profile_wizard(
        self,
        msg: Message | None,
        name: str,
        age: int,
        city: str,
        bio: str,
        gender: str = "female",
        looking_for: str = "male",
        photo_paths: list[str] | None = None,
    ) -> bool:
        female = wants_female_gender(gender)
        look_male = wants_male(looking_for)
        gender_labels = ["Я девушка", "Девушка"] if female else ["Я парень", "Парень"]
        looking_labels = ["Парни", "Парней"] if look_male else ["Девушки", "Девушек"]
        logger.info(
            "Fill profile: name=%r age=%s looking_for=%r -> %s gender=%r -> %s",
            name,
            age,
            looking_for,
            looking_labels,
            gender,
            gender_labels,
        )
        photos_done = False
        phone_done = False
        looking_done = False
        gender_done = False

        for step in range(28):
            if not msg:
                msg = await self._latest_bot_message()
            if not msg:
                break
            raw = self._msg_text(msg)
            text = raw.lower()
            buttons = self._all_buttons(msg)
            logger.info(
                "Profile wizard step %s: %r buttons=%s",
                step,
                raw[:160],
                [t for t, _, _ in buttons],
            )

            if not self._is_wizard_prompt(text) and not self._looks_like_choice_step(msg, text):
                if is_bot_error(raw):
                    # После подтверждения бот мог ответить ошибкой, но меню уже есть
                    labels = " ".join(t for t, _, _ in buttons)
                    if re.search(r"смотреть|заполнить|изменить|🚀", labels, re.I) or any(
                        t.strip() in {"1", "2", "3", "4", "5"} for t, _, _ in buttons
                    ):
                        logger.info("Bot error but main menu visible — profile likely done")
                        return True
                    msg = await self._advance_dialog(msg, for_profile=True)
                    continue
                if is_language_prompt(raw) or is_info_screen(raw):
                    msg = await self._advance_dialog(msg, for_profile=True)
                    continue

            answered = False

            # Био важнее кнопок: reply-клавиатура «Парни» часто остаётся на шаге «О себе»
            if self._is_bio_prompt(text):
                value = (bio or "").strip() or " "
                logger.info("Send bio: %r", value[:120])
                await self.send_bot(value)
                answered = True
                prev = raw
                msg = await self._wait_bot_burst(timeout=12)
                if msg and self._msg_text(msg) == prev:
                    fresh = await self._latest_bot_message()
                    if fresh:
                        msg = fresh
                continue

            is_gender = (not gender_done) and (
                self._is_gender_self_prompt(text)
                or any(
                    "я парень" in t.lower() or "я девуш" in t.lower() for t, _, _ in buttons
                )
            )
            # Looking — только по тексту вопроса, НЕ по кнопкам (они залипают на био)
            is_looking = (not looking_done) and self._is_looking_prompt(text)
            wants_phone = self._is_phone_prompt(text) or any(
                re.search(r"отправить мой номер|поделиться номером|request.*phone", t, re.I)
                for t, _, _ in buttons
            )
            # Только шаг загрузки фото, не меню «Изменить фото»
            is_photo = (
                "пришли" in text
                or "добавлено" in text
                or ("своё фото" in text or "свое фото" in text)
                or ("отправ" in text and ("фото" in text or "видео" in text))
                or ("запиши видео" in text)
            ) and "изменить фото" not in text and "смотреть анкет" not in text

            if self._is_confirm_prompt(text):
                # Кнопки могут быть на следующем сообщении после превью
                has_yes = any(BTN_CONFIRM_YES.search(t) or BTN_CONFIRM_PROFILE.search(t) for t, _, _ in buttons)
                has_edit = any(BTN_EDIT_PROFILE.search(t) for t, _, _ in buttons)
                if not has_yes and not has_edit and not buttons:
                    logger.info("Confirm preview without buttons — wait next")
                    msg = await self._wait_bot_burst(timeout=8)
                    continue
                logger.info("Confirm profile → Да (not Изменить)")
                if await self._confirm_profile_yes(msg):
                    answered = True
                else:
                    await self.send_bot("Да")
                    answered = True
            elif is_gender:
                logger.info("Gender step -> %s", gender_labels)
                answered = await self._send_choice(msg, gender_labels)
                gender_done = answered
            elif is_looking:
                logger.info("Looking step -> %s", looking_labels)
                answered = await self._send_choice(msg, looking_labels)
                looking_done = answered
            elif self._is_name_prompt(text):
                value = (name or "").strip() or "Аня"
                logger.info("Send name: %r", value)
                await self.send_bot(value)
                answered = True
            elif self._is_age_prompt(text):
                logger.info("Send age: %s", age)
                await self.send_bot(str(age))
                answered = True
            elif "город" in text or "city" in text:
                await self.send_bot(city or "Москва")
                answered = True
            elif wants_phone:
                if phone_done:
                    # После телефона часто сразу превью — не зацикливаемся
                    logger.info("Phone done, waiting for next bot message")
                    msg = await self._wait_bot_burst(timeout=8)
                    continue
                logger.info("Phone step — share contact (request_phone)")
                answered = await self._share_phone_contact(msg)
                phone_done = True
                if not answered:
                    return False
            elif is_photo:
                if photos_done:
                    if not await self._click_photo_done(msg):
                        await self.send_bot("Это все, сохранить фото")
                    answered = True
                else:
                    answered = await self._send_profile_photos(msg, photo_paths or [])
                    photos_done = True
            elif re.search(r"смотреть анкет|заполнить анкету заново|изменить фото|изменить текст", text):
                # Главное меню после анкеты — успех, выходим
                logger.info("Reached main menu — profile done")
                return True
            elif phone_done and sum(
                1 for t, _, _ in buttons if re.match(r"^\d", (t or "").strip())
            ) >= 3:
                logger.info("Numbered main menu after phone/confirm — profile done")
                return True
            elif is_profile_card(raw) or re.search(r",\s*\d{1,2}\s*,", raw):
                # Превью «Аня, 23, Москва – Парни» между «Так выглядит» и «Все верно?»
                logger.info("Profile preview card — wait for confirm")
                msg = await self._wait_bot_burst(timeout=8)
                continue
            elif "готов" in text or "сохран" in text or "создан" in text:
                if await self._click(msg, BTN_DONE, allow_stale=False):
                    await self.wait_bot_reply(timeout=8)
                return True
            # НИКОГДА не жмём «Изменить анкету» в мастере заполнения

            if not answered:
                logger.warning(
                    "Unrecognized wizard prompt: %r buttons=%s", raw[:160], buttons
                )
                return False

            prev = raw
            msg = await self._wait_bot_burst(timeout=12)
            if not msg or self._msg_text(msg) == prev:
                fresh = await self._latest_bot_message()
                if fresh and self._msg_text(fresh) != prev:
                    msg = fresh
                elif msg and self._msg_text(msg) == prev:
                    logger.warning("Bot did not advance after step %s", step)
                    await asyncio.sleep(1.5)
                    msg = await self._latest_bot_message()

        return False

    async def _click_photo_done(self, msg: Message) -> bool:
        patterns = [
            re.compile(r"готов|это\s+вс[её]|сохран|достаточно|дальше|✅", re.I),
            BTN_DONE,
        ]
        for pat in patterns:
            if await self._click(msg, pat, allow_stale=True):
                return True
        return await self._click_labeled(
            msg, ["Готово", "Это всё", "Это все", "Достаточно"], allow_stale=True
        )

    async def _send_profile_photos(self, msg: Message, photo_paths: list[str]) -> bool:
        """Одно фото (первое существующее), затем Готово — без тройной отправки."""
        sent = False
        seen: set[str] = set()
        for p in photo_paths:
            fp = Path(p)
            key = str(fp.resolve()) if fp.exists() else str(p)
            if key in seen:
                continue
            seen.add(key)
            if fp.exists():
                logger.info("Send photo once: %s", fp.name)
                await self.client.send_file(self.bot, str(fp))
                await asyncio.sleep(2.0)
                sent = True
                break
        if not sent:
            logger.warning("No photo file to send, paths=%s", photo_paths)
            if not await self._click_photo_done(msg):
                await self.send_bot("Пропустить")
            return True
        await asyncio.sleep(1.0)
        reply = await self._wait_bot_burst(timeout=8, idle=1.2)
        target = reply or msg
        if not await self._click_photo_done(target):
            await self.send_bot("Готово")
        return True

    async def _share_phone_contact(self, msg: Message) -> bool:
        """Жмёт Telegram-кнопку request_phone или шлёт контакт — НЕ текст кнопки."""
        from telethon.tl.types import ButtonTypeRequestPhone, InputMediaContact

        msg = await self._refresh_message(msg) or msg

        def _is_request_phone(btn_obj) -> bool:
            if btn_obj is None:
                return False
            if getattr(btn_obj, "request_phone", False):
                return True
            btype = getattr(btn_obj, "type", None)
            if btype is None:
                return False
            if isinstance(btype, ButtonTypeRequestPhone):
                return True
            return "RequestPhone" in type(btype).__name__

        # 1) Настоящий клик по request_phone (Telethon MessageButton.click шлёт контакт)
        candidates = [msg]
        try:
            candidates.extend(await self._recent_bot_messages(8))
        except Exception:
            pass
        for m in candidates:
            if not m:
                continue
            rows = getattr(m, "buttons", None) or []
            for row in rows:
                for btn in row:
                    text = (getattr(btn, "text", "") or "").strip()
                    raw_btn = getattr(btn, "button", None)
                    is_req = _is_request_phone(btn) or _is_request_phone(raw_btn)
                    looks_phone = bool(
                        re.search(r"номер|телефон|phone|contact", text, re.I)
                    )
                    if not (is_req or looks_phone):
                        continue
                    try:
                        logger.info(
                            "Click phone button: %r request_phone=%s", text, is_req
                        )
                        # Telethon: для ButtonTypeRequestPhone нужен share_phone=True
                        await btn.click(share_phone=True)
                        await asyncio.sleep(2.0)
                        return True
                    except TypeError:
                        # Старый Telethon без share_phone
                        try:
                            await btn.click()
                            await asyncio.sleep(2.0)
                            return True
                        except Exception:
                            logger.warning(
                                "phone button click failed, will send contact",
                                exc_info=True,
                            )
                    except Exception:
                        logger.warning(
                            "phone button click failed, will send contact",
                            exc_info=True,
                        )

        # 2) Отправить контакт вручную (как после нажатия системной кнопки)
        me = await self.client.get_me()
        phone = (getattr(me, "phone", None) or "").strip()
        if phone and not phone.startswith("+"):
            phone = f"+{phone}"
        if not phone:
            logger.warning("No phone on Telegram account — cannot share contact")
            return False
        first = (getattr(me, "first_name", None) or "User").strip() or "User"
        last = (getattr(me, "last_name", None) or "").strip()
        logger.info("Share contact media %s (%s)", phone, first)
        await self._drain_queue()
        await self.client.send_file(
            self.bot,
            InputMediaContact(
                phone_number=phone,
                first_name=first,
                last_name=last,
                vcard="",
            ),
        )
        await asyncio.sleep(2.0)
        return True

    async def apply_profile(
        self,
        name: str,
        age: int,
        city: str,
        bio: str,
        gender: str = "female",
        looking_for: str = "male",
        photo_paths: list[str] | None = None,
        *,
        mode: str = "register",
        force_refill: bool = True,
    ) -> bool:
        """mode=register — с /start; mode=update — через меню. force_refill=False — не спамить бота."""
        if mode == "update":
            return await self._update_profile(
                name=name,
                age=age,
                city=city,
                bio=bio,
                gender=gender,
                looking_for=looking_for,
                photo_paths=photo_paths,
                force_refill=force_refill,
            )
        msg = await self._enter_profile_wizard()
        return await self._fill_profile_wizard(
            msg,
            name=name,
            age=age,
            city=city,
            bio=bio,
            gender=gender,
            looking_for=looking_for,
            photo_paths=photo_paths,
        )

    async def _confirm_profile_yes(self, msg: Message) -> bool:
        """Только подтверждение анкеты. Никогда не жмёт «Изменить анкету»."""
        target, buttons = await self._collect_visible_buttons(msg, allow_stale=False)
        msg = target or msg
        # Сначала явные «Да» / «Верно»
        for text, data, kind in buttons:
            if BTN_EDIT_PROFILE.search(text):
                continue
            if BTN_CONFIRM_YES.search(text) or BTN_CONFIRM_PROFILE.search(text):
                return await self._press_button(msg, text, data, kind)
        for label in ("Да", "Верно", "Всё верно", "Все верно", "✅"):
            for text, data, kind in buttons:
                if BTN_EDIT_PROFILE.search(text):
                    continue
                if text.lower().strip() == label.lower():
                    return await self._press_button(msg, text, data, kind)
        await self.send_bot("Да")
        return True

    async def _update_profile(
        self,
        name: str,
        age: int,
        city: str,
        bio: str,
        gender: str = "female",
        looking_for: str = "male",
        photo_paths: list[str] | None = None,
        *,
        force_refill: bool = True,
    ) -> bool:
        """Уже зарегистрирован. Без изменений — только подтвердить/выйти. С изменениями — заново."""
        self._acked_msg_ids.clear()
        await self.send_bot("/start")
        msg = await self._wait_bot_burst()
        msg = await self._advance_dialog(msg, for_profile=True)

        async def _do_refill(start_msg: Message | None) -> bool:
            return await self._fill_profile_wizard(
                start_msg,
                name=name,
                age=age,
                city=city,
                bio=bio,
                gender=gender,
                looking_for=looking_for,
                photo_paths=photo_paths,
            )

        for _ in range(15):
            if not msg:
                msg = await self._latest_bot_message()
            if not msg:
                return False
            raw = self._msg_text(msg)
            text = raw.lower()
            logger.info(
                "Update profile step (refill=%s): %r", force_refill, raw[:120]
            )

            if self._is_confirm_prompt(text):
                if not force_refill:
                    await self._confirm_profile_yes(msg)
                    await self._wait_bot_burst(timeout=8)
                    return True
                # Есть изменения — жмём «Изменить анкету», не Да
                if await self._click(msg, BTN_EDIT_PROFILE, allow_stale=False) or await self._click_labeled(
                    msg, ["Изменить анкету", "Изменить"], allow_stale=False
                ):
                    msg = await self._wait_bot_burst(timeout=10)
                    continue
                msg = await self._wait_bot_burst(timeout=6)
                continue

            if re.search(
                r"смотреть анкет|заполнить анкету заново|изменить фото|изменить текст",
                text,
            ):
                if not force_refill:
                    logger.info("Update: no changes — leave menu without spam")
                    return True
                if await self._click_labeled(
                    msg,
                    ["2. Заполнить анкету заново", "Заполнить анкету заново"],
                    allow_stale=False,
                ) or await self._click(
                    msg,
                    re.compile(r"заполнить\s+анкету\s+заново|\bзаново\b", re.I),
                    allow_stale=False,
                ):
                    msg = await self._wait_bot_burst(timeout=12)
                    return await _do_refill(msg)
                await self.send_bot("2")
                msg = await self._wait_bot_burst(timeout=12)
                return await _do_refill(msg)

            if self._is_wizard_prompt(text) or self._looks_like_choice_step(msg, text):
                if force_refill:
                    return await _do_refill(msg)
                return True

            if is_info_screen(raw) or is_language_prompt(raw):
                msg = await self._advance_dialog(msg, for_profile=True)
                continue

            if await self._click_any(
                msg, [BTN_MY_PROFILE, BTN_EDIT_PROFILE], allow_stale=False
            ):
                msg = await self._wait_bot_burst(timeout=10)
                continue
            if await self._click_ack(msg, force_text=is_info_screen(raw)):
                msg = await self._wait_bot_burst(timeout=10)
                continue
            break

        if not force_refill:
            return True
        logger.warning(
            "Update profile: stuck on %r",
            self._msg_text(msg)[:120] if msg else None,
        )
        return False

    async def register_profile(
        self,
        name: str,
        age: int,
        city: str,
        bio: str,
        gender: str = "female",
        looking_for: str = "male",
        photo_paths: list[str] | None = None,
    ) -> bool:
        return await self.apply_profile(
            name=name,
            age=age,
            city=city,
            bio=bio,
            gender=gender,
            looking_for=looking_for,
            photo_paths=photo_paths,
            mode="register",
        )

    async def read_current_profile(self) -> ParsedProfile | None:
        msg = await self.find_feed_profile_message()
        if not msg:
            return None
        text = self._msg_text(msg)
        if not is_profile_card(text):
            return None
        profile = parse_profile_card(text)
        self.state.last_profile = profile
        return profile

    async def swipe(self, like: bool) -> SwipeResult:
        """Только ❤️ / 👎. Никакого /start, 1, меню."""
        msg = await self.find_feed_profile_message()
        if not msg:
            return SwipeResult(action="error", error="no_profile")

        text = self._msg_text(msg)
        if is_verification_prompt(text):
            return SwipeResult(action="error", error="captcha", signal="captcha")

        sig = detect_signal(text)
        if sig:
            return SwipeResult(action="error", error=sig, signal=sig)

        if not is_profile_card(text):
            return SwipeResult(action="error", error="not_profile_card")

        profile = parse_profile_card(text)
        # Свежие кнопки с сообщения
        refreshed = await self._refresh_message(msg)
        if refreshed:
            msg = refreshed

        emoji = "❤️" if like else "👎"
        pattern = BTN_LIKE if like else BTN_DISLIKE
        clicked = await self._click(msg, pattern, allow_stale=True)

        if not clicked:
            # Не кликаем первую попавшуюся кнопку меню — только эмодзи
            logger.info("Swipe: send emoji %s", emoji)
            await self.send_bot(emoji)

        await asyncio.sleep(1.8)
        reply = await self.wait_bot_reply(timeout=10)
        mutual = False
        username = ""
        if reply and reply.message:
            rt = reply.message
            if is_verification_prompt(rt):
                return SwipeResult(
                    action="error",
                    error="captcha",
                    signal="captcha",
                    profile=profile,
                )
            if is_mutual_message(rt):
                mutual = True
                username = extract_username(rt)
            elif is_profile_card(rt):
                self.state.last_profile = parse_profile_card(rt)

        self.state.in_feed = True
        return SwipeResult(
            action="like" if like else "skip",
            profile=profile,
            mutual=mutual,
            contact_username=username,
            signal=self.state.last_signal,
        )

    async def process_incoming_likes(self, accept: bool) -> SwipeResult:
        reply = await self.open_incoming()
        if not reply or not reply.message:
            return SwipeResult(action="error", error="no_incoming")

        if not is_incoming_prompt(reply.message) and not is_profile_card(reply.message):
            if "нет" in reply.message.lower() and "лайк" in reply.message.lower():
                return SwipeResult(action="none", error="no_incoming_likes")
            # Might already show a profile to accept
            if not is_profile_card(reply.message):
                return SwipeResult(action="none", error="no_incoming_likes")

        pattern = BTN_ACCEPT if accept else BTN_DECLINE
        if not await self._click(reply, pattern):
            await self.send_bot("❤️" if accept else "👎")

        await asyncio.sleep(1.5)
        result_msg = await self.wait_bot_reply(timeout=8)
        mutual = False
        username = ""
        profile = None
        if result_msg and result_msg.message:
            if is_mutual_message(result_msg.message):
                mutual = True
                username = extract_username(result_msg.message)
            if is_profile_card(result_msg.message):
                profile = parse_profile_card(result_msg.message)

        return SwipeResult(
            action="accept_incoming" if accept else "decline",
            profile=profile,
            mutual=mutual,
            contact_username=username,
            signal=self.state.last_signal,
        )

    async def poll_dm(self) -> tuple[int, str, str] | None:
        try:
            return self._dm_queue.get_nowait()
        except asyncio.QueueEmpty:
            return None

    async def send_dm(self, user_id: int, text: str, username: str = "") -> None:
        uname = (username or "").lstrip("@")
        last_err: Exception | None = None
        if user_id:
            try:
                await self.client.send_message(user_id, text)
                return
            except Exception as e:
                last_err = e
        if uname:
            await self.client.send_message(uname, text)
            return
        if last_err:
            raise last_err
        raise RuntimeError("Нет Telegram ID и username у лида")

    async def get_me_info(self) -> dict:
        from app.config import ROOT

        me = await self.client.get_me()
        photo_url = ""
        try:
            dest = ROOT / "uploads" / f"tg_me_{me.id}.jpg"
            dest.parent.mkdir(exist_ok=True)
            saved = await self.client.download_profile_photo(me, file=str(dest))
            if saved:
                photo_url = f"/uploads/{dest.name}"
        except Exception:
            logger.debug("No telegram photo for %s", me.id)

        about = ""
        try:
            from telethon.tl.functions.users import GetFullUserRequest

            full = await self.client(GetFullUserRequest(me))
            full_user = getattr(full, "full_user", None)
            about = (getattr(full_user, "about", None) or "") if full_user else ""
        except Exception:
            logger.debug("No telegram about for %s", me.id)

        last_online_at = None
        status = getattr(me, "status", None)
        if status is not None:
            was = getattr(status, "was_online", None)
            if was is not None:
                last_online_at = was.isoformat() if hasattr(was, "isoformat") else str(was)
            elif type(status).__name__ == "UserStatusOnline":
                from datetime import datetime, timezone

                last_online_at = datetime.now(timezone.utc).isoformat()

        return {
            "user_id": me.id,
            "username": me.username or "",
            "first_name": me.first_name or "",
            "last_name": me.last_name or "",
            "phone": me.phone or "",
            "photo_url": photo_url,
            "about": about,
            "last_online_at": last_online_at,
        }

    async def ping_online(self) -> None:
        from telethon.tl.functions.account import UpdateStatusRequest

        await self.client(UpdateStatusRequest(offline=False))

    async def set_profile_name(
        self, first_name: str, last_name: str = "", about: str | None = None
    ) -> None:
        from telethon.tl.functions.account import UpdateProfileRequest

        name = (first_name or "").strip()[:64]
        if not name:
            raise RuntimeError("Укажите имя")
        kwargs: dict = {
            "first_name": name,
            "last_name": (last_name or "").strip()[:64],
        }
        if about is not None:
            kwargs["about"] = (about or "").strip()[:70]
        await self.client(UpdateProfileRequest(**kwargs))

    async def set_profile_photo(self, photo_path: str) -> None:
        from telethon.tl.functions.photos import UploadProfilePhotoRequest

        fp = Path(photo_path)
        if not fp.exists():
            raise RuntimeError(f"Файл не найден: {fp}")
        uploaded = await self.client.upload_file(str(fp))
        await self.client(UploadProfilePhotoRequest(file=uploaded))
