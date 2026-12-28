"""Adapter: TDLib (aiotdlib) → Telethon-like interface.

Provides TdlibSession (drop-in for TelegramClient) and TdlibMessage
(drop-in for telethon.tl.custom.message.Message) so DaivinchikClient
needs minimal changes.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from aiotdlib import Client as TdClient
from aiotdlib.api import types as td
from aiotdlib.api import functions as td_fn

logger = logging.getLogger(__name__)

# Suppress noisy "Object class not found" from aiotdlib for unknown TDLib types
logging.getLogger("aiotdlib.utils").setLevel(logging.CRITICAL)


class SessionPasswordNeeded(Exception):
    """Raised when 2FA password is required after SMS code verification."""
    pass

# Global lock: TDLib C library crashes when two clients call Receive
# simultaneously. Serialize all connect() calls.
_tdlib_connect_lock = asyncio.Lock()


# ---------------------------------------------------------------------------
# TdlibMessage — mimics telethon Message
# ---------------------------------------------------------------------------

@dataclass
class _ButtonRow:
    """Single button row for TdlibMessage.buttons compatibility."""
    _buttons: list[TdlibButton]

    def __iter__(self):
        return iter(self._buttons)

    def __len__(self):
        return len(self._buttons)


class TdlibButton:
    """Single button — mimics Telethon's MessageButton."""

    def __init__(
        self,
        text: str,
        data: bytes | None,
        kind: str,
        *,
        session: TdlibSession | None = None,
        chat_id: int = 0,
        msg_id: int = 0,
    ):
        self.text = text
        self.data = data
        self.kind = kind  # "inline" | "reply"
        self._session = session
        self._chat_id = chat_id
        self._msg_id = msg_id

    async def click(self, *, share_phone: bool = False) -> None:
        if not self._session:
            raise RuntimeError("Button not bound to session")
        if self.kind == "inline" and self.data is not None:
            await self._session._click_inline(self._chat_id, self._msg_id, self.data)
        elif share_phone:
            await self._session._share_phone(self._chat_id)
        else:
            # Reply keyboard — just send the text
            await self._session.send_message(self._chat_id, self.text)


class TdlibMessage:
    """Mimics telethon.tl.custom.message.Message for DaivinchikClient."""

    def __init__(
        self,
        td_msg: td.Message,
        *,
        session: TdlibSession | None = None,
    ):
        self._td = td_msg
        self._session = session
        self.id = td_msg.id
        self.sender_id = self._extract_sender_id()

    def _extract_sender_id(self) -> int | None:
        s = self._td.sender_id
        if isinstance(s, td.MessageSenderUser):
            return s.user_id
        if isinstance(s, td.MessageSenderChat):
            return s.chat_id
        return None

    @property
    def message(self) -> str:
        return self._extract_text()

    @property
    def raw_text(self) -> str:
        return self._extract_text()

    def _extract_text(self) -> str:
        c = self._td.content
        if isinstance(c, td.MessageText):
            return c.text.text if c.text else ""
        if isinstance(c, td.MessagePhoto):
            return c.caption.text if c.caption else ""
        if isinstance(c, td.MessageVideo):
            return c.caption.text if c.caption else ""
        if isinstance(c, td.MessageDocument):
            return c.caption.text if c.caption else ""
        if isinstance(c, td.MessageContact):
            return f"{c.contact.first_name} {c.contact.last_name}".strip()
        return ""

    @property
    def is_private(self) -> bool:
        return True  # We only deal with private chats

    @property
    def reply_markup(self) -> Any:
        return self._td.reply_markup

    @property
    def buttons(self) -> list[_ButtonRow] | None:
        rm = self._td.reply_markup
        if rm is None:
            return None
        rows: list[_ButtonRow] = []
        if isinstance(rm, td.ReplyMarkupInlineKeyboard):
            for row in rm.rows:
                btns = []
                for btn in row:
                    data = None
                    kind = "inline"
                    if isinstance(btn.type_, td.InlineKeyboardButtonTypeCallback):
                        data = btn.type_.data
                    btns.append(TdlibButton(
                        text=btn.text,
                        data=data,
                        kind=kind,
                        session=self._session,
                        chat_id=self._td.chat_id,
                        msg_id=self.id,
                    ))
                rows.append(_ButtonRow(btns))
        elif isinstance(rm, td.ReplyMarkupShowKeyboard):
            for row in rm.rows:
                btns = []
                for btn in row:
                    btns.append(TdlibButton(
                        text=btn.text,
                        data=None,
                        kind="reply",
                        session=self._session,
                        chat_id=self._td.chat_id,
                        msg_id=self.id,
                    ))
                rows.append(_ButtonRow(btns))
        return rows if rows else None

    async def click(self, *, data: bytes | None = None) -> None:
        """Click inline button by data, like Telethon msg.click(data=...)."""
        if data is not None and self._session:
            await self._session._click_inline(self._td.chat_id, self.id, data)

    async def get_sender(self) -> _FakeSender | None:
        if not self._session or not self.sender_id:
            return None
        return await self._session._get_sender_info(self.sender_id)


@dataclass
class _FakeSender:
    """Mimics minimal sender info (Telethon User)."""
    id: int = 0
    username: str = ""
    first_name: str = ""
    last_name: str = ""
    phone: str = ""
    bot: bool = False


@dataclass
class _FakeMe:
    """Mimics get_me() result."""
    id: int = 0
    username: str = ""
    first_name: str = ""
    last_name: str = ""
    phone: str = ""
    status: Any = None


# ---------------------------------------------------------------------------
# TdlibSession — mimics TelegramClient
# ---------------------------------------------------------------------------

class TdlibSession:
    """Wraps aiotdlib.Client to look like a TelegramClient."""

    def __init__(
        self,
        session_dir: str,
        api_id: int,
        api_hash: str,
    ):
        self.session_dir = session_dir
        self.api_id = api_id
        self.api_hash = api_hash
        self._client: TdClient | None = None
        self._connected = False
        self._me_id: int = 0
        self._new_message_handlers: list[tuple[Callable, set[int] | None]] = []
        self._handler_tasks: list[asyncio.Task] = []
        self._auth_state: str = ""  # tracks current TDLib auth state

    def is_connected(self) -> bool:
        return self._connected and self._client is not None

    @staticmethod
    def _find_tdjson_library() -> str | None:
        """Find tdjson shared library on the system."""
        import platform
        import glob

        if platform.system() == "Windows":
            # Look in pip-installed tdjson package first
            search_dirs: list[str] = []
            try:
                import site
                search_dirs.extend(site.getsitepackages())
                search_dirs.append(site.getusersitepackages())
            except Exception:
                pass
            venv = os.environ.get("VIRTUAL_ENV")
            if venv:
                search_dirs.append(os.path.join(venv, "Lib", "site-packages"))

            for sp in search_dirs:
                libs_dir = os.path.join(sp, "tdjson.libs")
                pattern = os.path.join(libs_dir, "tdjson-*.dll")
                found = glob.glob(pattern)
                if found:
                    # Add tdjson.libs to DLL search path so dependencies
                    # (libcrypto, libssl, msvc runtime) are found
                    try:
                        os.add_dll_directory(libs_dir)
                    except (OSError, AttributeError):
                        # Fallback: add to PATH
                        os.environ["PATH"] = libs_dir + ";" + os.environ.get("PATH", "")
                    logger.info("Added DLL search dir: %s", libs_dir)
                    return found[0]
            # Check next to aiotdlib
            try:
                import aiotdlib as _aio
                aio_dir = os.path.dirname(_aio.__file__)
                dll_path = os.path.join(aio_dir, "tdjson.dll")
                if os.path.isfile(dll_path):
                    return dll_path
            except ImportError:
                pass
        else:
            # Linux/Mac — look for system-installed libtdjson
            for path in ["/usr/local/lib/libtdjson.so", "/usr/lib/libtdjson.so"]:
                if os.path.isfile(path):
                    return path
        return None

    async def connect(self) -> None:
        """Start TDLib client and wait for authorization."""
        async with _tdlib_connect_lock:
            await self._do_connect()

    async def _do_connect(self) -> None:
        """Internal connect — called under _tdlib_connect_lock.

        Bypasses aiotdlib's Client.start() entirely to avoid its broken
        lifecycle management (authorize() blocks, stop() called unexpectedly,
        interactive auth methods crash in headless mode).  We manage the
        update loop, auth state machine, and TDLib parameters ourselves.
        """
        import shutil

        # 1. Clear old TDLib session dir
        if os.path.isdir(self.session_dir):
            logger.info("Clearing old TDLib session dir: %s", self.session_dir)
            shutil.rmtree(self.session_dir, ignore_errors=True)
        os.makedirs(self.session_dir, exist_ok=True)

        tdjson_path = self._find_tdjson_library()
        if tdjson_path:
            logger.info("Using tdjson library: %s", tdjson_path)

        # 2. Fix CoreTDJson.__init__ — aiotdlib 0.27.x binds
        #    td_set_log_message_callback with WRONG 1-arg signature.
        #    TDLib 1.8.x expects (int max_verbosity_level, callback).
        import aiotdlib.tdjson as _tj
        from ctypes import CDLL, c_int, c_char_p, c_double
        import pathlib as _pl

        if not getattr(_tj.CoreTDJson, '_callback_fix_applied', False):
            def _patched_core_init(self_core, library_path):
                self_core.logger = logging.getLogger('aiotdlib.tdjson')
                if not bool(library_path):
                    raise ValueError("Library path must be provided")
                library_path = _pl.Path(library_path).resolve()
                if not library_path.exists():
                    raise FileNotFoundError(f"Library path {library_path} does not exist")
                if not library_path.is_file():
                    raise IsADirectoryError(f"Library path {library_path} must point to a binary file")
                self_core.logger.info('Using "%s" TDLib binary', library_path)
                self_core.library_path = library_path
                self_core._tdjson = CDLL(str(library_path))

                self_core._td_create_client_id = self_core._tdjson.td_create_client_id
                self_core._td_create_client_id.restype = c_int
                self_core._td_create_client_id.argtypes = []

                self_core._td_receive = self_core._tdjson.td_receive
                self_core._td_receive.restype = c_char_p
                self_core._td_receive.argtypes = [c_double]

                self_core._td_send = self_core._tdjson.td_send
                self_core._td_send.restype = None
                self_core._td_send.argtypes = [c_int, c_char_p]

                self_core._td_execute = self_core._tdjson.td_execute
                self_core._td_execute.restype = c_char_p
                self_core._td_execute.argtypes = [c_char_p]

                self_core._td_set_log_message_callback = self_core._tdjson.td_set_log_message_callback
                self_core._td_set_log_message_callback.restype = None
                self_core._td_set_log_message_callback.argtypes = [c_int, _tj.LogMessageCallback]

                cb = _tj.LogMessageCallback(self_core._CoreTDJson__log_message_callback)
                self_core._kept_callback = cb
                self_core._td_set_log_message_callback(1024, cb)

            _tj.CoreTDJson.__init__ = _patched_core_init
            _tj.CoreTDJson._callback_fix_applied = True

        # 3. Create TdClient instance
        try:
            from aiotdlib import ClientSettings
            kwargs = dict(
                api_id=self.api_id,
                api_hash=str(self.api_hash),
                database_encryption_key="charmflow",
                files_directory=os.path.join(self.session_dir, "files"),
                tdlib_verbosity=0,
                phone_number="+0",
            )
            if tdjson_path:
                kwargs["library_path"] = tdjson_path
            settings = ClientSettings(**kwargs)
            self._client = TdClient(settings=settings)
        except ImportError:
            self._client = TdClient(
                api_id=self.api_id,
                api_hash=str(self.api_hash),
                database_encryption_key="charmflow",
                files_directory=os.path.join(self.session_dir, "files"),
                tdlib_verbosity=0,
                phone_number="+0",
            )
        logger.info("TdClient created OK")

        # 4. Register new-message handler
        self._client.add_event_handler(
            self._on_update_new_message,
            update_type="updateNewMessage",
        )

        # 5. Build our own update loop — replaces aiotdlib's _updates_loop
        #    entirely.  Handles dict-typed packets (TDLib 1.8.60 types unknown
        #    to aiotdlib 0.27.x), auth state machine, pending requests, and
        #    event-handler dispatch — all without calling any aiotdlib method
        #    that could block or call ainput().

        _self = self  # capture for closures

        async def _safe_handle_auth_state_dict(auth: dict) -> None:
            """Process an auth state that arrived as a raw dict."""
            at = auth.get("@type", "")
            logger.info("Auth state → %s", at)
            if "WaitTdlibParameters" in at:
                try:
                    await _self._client._set_tdlib_parameters()
                except Exception as e:
                    logger.error("_set_tdlib_parameters failed: %s", e, exc_info=True)
            elif "WaitPhoneNumber" in at:
                _self._auth_state = "wait_phone"
            elif "WaitCode" in at:
                _self._auth_state = "wait_code"
            elif "WaitPassword" in at:
                _self._auth_state = "wait_password"
            elif "WaitRegistration" in at:
                _self._auth_state = "wait_registration"
            elif "Ready" in at:
                _self._auth_state = "ready"
                try:
                    _self._client._authorized_event.set()
                except Exception:
                    pass
            elif "Closing" in at:
                _self._auth_state = "closing"
            elif "Closed" in at:
                _self._auth_state = "closed"

        async def _safe_handle_auth_state_typed(auth_state) -> None:
            """Process an auth state that arrived as a typed aiotdlib object."""
            state_id = getattr(auth_state, 'ID', '') or type(auth_state).__name__
            logger.info("Auth state → %s", state_id)
            if 'WaitTdlibParameters' in state_id:
                try:
                    await _self._client._set_tdlib_parameters()
                except Exception as e:
                    logger.error("_set_tdlib_parameters failed: %s", e, exc_info=True)
            elif 'WaitPhoneNumber' in state_id:
                _self._auth_state = "wait_phone"
            elif 'WaitCode' in state_id:
                _self._auth_state = "wait_code"
            elif 'WaitPassword' in state_id:
                _self._auth_state = "wait_password"
            elif 'WaitRegistration' in state_id:
                _self._auth_state = "wait_registration"
            elif 'Ready' in state_id:
                _self._auth_state = "ready"
                try:
                    _self._client._authorized_event.set()
                except Exception:
                    pass
            elif 'Closing' in state_id:
                _self._auth_state = "closing"
            elif 'Closed' in state_id:
                _self._auth_state = "closed"

        def _resolve_pending_dict(packet: dict) -> None:
            """Resolve a pending request from a dict-typed TDLib response."""
            extra = packet.get("@extra")
            if not extra:
                return
            # aiotdlib stores pending requests by request_id from EXTRA dict
            if isinstance(extra, dict):
                request_id = extra.get("request_id")
            else:
                request_id = extra
            if request_id is None:
                return
            pr = _self._client._pending_requests.pop(request_id, None)
            if pr is None:
                return
            t = packet.get("@type", "")
            if t == "error":
                from aiotdlib.api.types import Error
                err = Error(code=packet.get("code", 0),
                            message=packet.get("message", ""))
                err.EXTRA = extra
                pr.set_update(err)
            else:
                # Try to parse as known aiotdlib type first
                _parse_fn = None
                for _mod in ("aiotdlib.utils", "aiotdlib.api"):
                    try:
                        import importlib
                        _m = importlib.import_module(_mod)
                        _parse_fn = getattr(_m, "parse_tdlib_object", None)
                        if _parse_fn:
                            break
                    except Exception:
                        pass
                parsed = packet
                if _parse_fn:
                    try:
                        parsed = _parse_fn(packet)
                    except Exception:
                        parsed = packet
                if isinstance(parsed, dict):
                    # Unknown type — pass raw dict so callers can handle it
                    pr.set_update(packet)
                else:
                    parsed.EXTRA = extra
                    pr.set_update(parsed)

        async def _robust_updates_loop():
            """Our own update loop — no aiotdlib lifecycle surprises."""
            logger.info("Update loop started")
            try:
                async for packet in _self._client.tdjson_client.receive():
                    if packet is None:
                        continue

                    # --- Dict-typed packet (TDLib type unknown to aiotdlib) ---
                    if isinstance(packet, dict):
                        _resolve_pending_dict(packet)
                        t = packet.get("@type", "")
                        if t == "updateAuthorizationState":
                            auth = packet.get("authorization_state", {})
                            await _safe_handle_auth_state_dict(auth)
                        elif t:
                            logger.debug("Dict update: @type=%s", t)
                        continue

                    # --- Typed packet ----------------------------------------
                    # Resolve pending requests (for Client.request() to work)
                    try:
                        await _self._client._handle_pending_request(packet)
                    except Exception:
                        logger.debug("Pending-request error", exc_info=True)

                    # Auth state updates
                    if isinstance(packet, td.UpdateAuthorizationState):
                        try:
                            await _safe_handle_auth_state_typed(
                                packet.authorization_state,
                            )
                        except Exception as e:
                            logger.error("Auth handler error: %s", e,
                                         exc_info=True)
                    else:
                        # Regular event handlers
                        try:
                            await _self._client._call_handlers(packet)
                        except Exception:
                            logger.debug("Handler error", exc_info=True)

            except (asyncio.CancelledError, KeyboardInterrupt):
                logger.info("Update loop cancelled (normal shutdown)")
                return
            except Exception as e:
                logger.error("Update loop error: %s — restarting", e, exc_info=True)
                await asyncio.sleep(0.2)
                _self._client._update_task = asyncio.create_task(_robust_updates_loop())

        # 6. Manual lifecycle — bypass start() entirely.
        #    start() does: create _update_task → _running=True → setup →
        #    authorize() → _authorized_event.wait() (BLOCKS).
        #    We skip authorize() and drive auth externally via login_flow.
        self._client._running = True
        self._client._update_task = asyncio.create_task(_robust_updates_loop())

        # Set log verbosity
        try:
            from aiotdlib.api import SetLogVerbosityLevel
            await self._client.request(SetLogVerbosityLevel(new_verbosity_level=0))
        except Exception as e:
            logger.debug("SetLogVerbosityLevel: %s", e)

        # Setup proxy (sends DisableProxy if none configured)
        try:
            await self._client._setup_proxy()
        except Exception as e:
            logger.debug("setup_proxy: %s", e)

        # Setup options (sends SetOption for each configured option)
        try:
            await self._client._setup_options()
        except Exception as e:
            logger.debug("setup_options: %s", e)

        # Kick off the auth flow — TDLib responds with
        # updateAuthorizationState which our loop processes.
        from aiotdlib.api import GetAuthorizationState
        await self._client.send(GetAuthorizationState())

        logger.info("TDLib client initialized — waiting for auth flow")

        # Wait until auth reaches waitPhoneNumber (or further)
        for _ in range(100):   # 10 s max
            await asyncio.sleep(0.1)
            if self._auth_state in ("wait_phone", "ready"):
                break

        if self._auth_state == "ready":
            logger.info("Account already authorized")
        elif self._auth_state == "wait_phone":
            logger.info("Waiting for phone number (login_flow)")
        else:
            logger.warning("Auth state after 10 s: %s (continuing anyway)",
                           self._auth_state)

        self._connected = True

    async def _on_update_new_message(self, client: TdClient, update: Any) -> None:
        """Route new messages to registered handlers."""
        if isinstance(update, dict) or not hasattr(update, "message"):
            return  # Safety: skip malformed updates
        msg = TdlibMessage(update.message, session=self)
        for handler_fn, from_users in self._new_message_handlers:
            if from_users is not None:
                sender = msg.sender_id
                if sender not in from_users:
                    continue
            try:
                await handler_fn(msg)
            except Exception:
                logger.debug("Message handler error", exc_info=True)

    def on_new_message(
        self,
        handler_fn: Callable,
        from_users: set[int] | None = None,
    ) -> None:
        """Register a handler for new messages (mimics @client.on(events.NewMessage))."""
        self._new_message_handlers.append((handler_fn, from_users))

    async def disconnect(self) -> None:
        self._connected = False
        self._new_message_handlers.clear()
        if self._client:
            try:
                await self._client.stop()
            except (Exception, asyncio.CancelledError):
                logger.debug("TDLib stop error (suppressed)", exc_info=True)
            finally:
                self._client = None
            # TDLib td_receive() blocks in a thread with 2s timeout.
            # Wait for it to finish before allowing a new client to call td_receive.
            await asyncio.sleep(3)

    async def is_user_authorized(self) -> bool:
        if not self._client:
            return False
        try:
            result = await self._client.request(td_fn.GetMe(), request_timeout=5.0)
            if isinstance(result, dict):
                return bool(result.get("id"))
            return result is not None and getattr(result, "id", 0) > 0
        except Exception:
            return False

    async def get_me(self) -> _FakeMe:
        if not self._client:
            raise RuntimeError("Not connected")
        result = await self._client.request(td_fn.GetMe(), request_timeout=10.0)
        # result may be a dict (unknown type) or a User object
        if isinstance(result, dict):
            uid = result.get("id", 0)
            unames = result.get("usernames", {})
            return _FakeMe(
                id=uid,
                username=unames.get("editable_username", "") if isinstance(unames, dict) else "",
                first_name=result.get("first_name", ""),
                last_name=result.get("last_name", ""),
                phone=result.get("phone_number", ""),
                status=result.get("status"),
            )
        phone = getattr(result, "phone_number", "") or ""
        status = getattr(result, "status", None)
        return _FakeMe(
            id=result.id,
            username=getattr(result, "usernames", None) and result.usernames.editable_username or "",
            first_name=result.first_name or "",
            last_name=result.last_name or "",
            phone=phone,
            status=status,
        )

    async def get_entity(self, username: str) -> _FakeSender:
        """Resolve username or user_id to sender info."""
        if not self._client:
            raise RuntimeError("Not connected")
        uname = username.lstrip("@")
        chat = await self._client.request(td_fn.SearchPublicChat(username=uname))
        if isinstance(chat, td.Chat):
            chat_type = chat.type_
            user_id = 0
            if isinstance(chat_type, td.ChatTypePrivate):
                user_id = chat_type.user_id
            elif isinstance(chat_type, td.ChatTypeSecret):
                user_id = chat_type.user_id
            return _FakeSender(
                id=user_id or chat.id,
                username=uname,
                first_name=chat.title or "",
                bot=False,
            )
        raise RuntimeError(f"Cannot resolve @{uname}")

    async def _get_sender_info(self, user_id: int) -> _FakeSender:
        if not self._client:
            return _FakeSender(id=user_id)
        try:
            user = await self._client.get_user(user_id)
            unames = getattr(user, "usernames", None)
            uname = unames.editable_username if unames else ""
            return _FakeSender(
                id=user.id,
                username=uname or "",
                first_name=user.first_name or "",
                last_name=user.last_name or "",
                phone=getattr(user, "phone_number", "") or "",
                bot=user.type_.ID == "userTypeBot" if user.type_ else False,
            )
        except Exception:
            return _FakeSender(id=user_id)

    async def send_message(
        self,
        chat: int | str,
        text: str,
    ) -> TdlibMessage:
        """Send text message. chat can be user_id, chat_id, or username."""
        if not self._client:
            raise RuntimeError("Not connected")
        chat_id = await self._resolve_chat_id(chat)
        result = await self._client.send_text(chat_id, text)
        return TdlibMessage(result, session=self)

    async def get_messages(
        self,
        chat: int | str,
        limit: int = 10,
        *,
        ids: int | None = None,
    ) -> list[TdlibMessage] | TdlibMessage | None:
        """Get messages from chat. If ids is set, get single message."""
        if not self._client:
            raise RuntimeError("Not connected")
        chat_id = await self._resolve_chat_id(chat)

        if ids is not None:
            result = await self._client.request(
                td_fn.GetMessage(chat_id=chat_id, message_id=ids)
            )
            if isinstance(result, td.Message):
                return TdlibMessage(result, session=self)
            return None

        # Get chat history
        msgs = []
        async for msg in self._client.iter_chat_history(chat_id, limit=limit):
            msgs.append(TdlibMessage(msg, session=self))
        return msgs

    async def send_file(
        self,
        chat: int | str,
        file: str | td.InputMessageContent,
        *,
        caption: str = "",
    ) -> TdlibMessage | None:
        """Send a file (photo/document) or contact."""
        if not self._client:
            raise RuntimeError("Not connected")
        chat_id = await self._resolve_chat_id(chat)

        if isinstance(file, str):
            path = Path(file)
            if not path.exists():
                raise RuntimeError(f"File not found: {path}")

            ext = path.suffix.lower()
            caption_ft = td.FormattedText(text=caption, entities=[]) if caption else None

            if ext in {".jpg", ".jpeg", ".png", ".gif", ".webp"}:
                content = td.InputMessagePhoto(
                    photo=td.InputFileLocal(path=str(path)),
                    caption=caption_ft,
                )
            else:
                content = td.InputMessageDocument(
                    document=td.InputFileLocal(path=str(path)),
                    caption=caption_ft,
                )
            result = await self._client.request(
                td_fn.SendMessage(
                    chat_id=chat_id,
                    input_message_content=content,
                )
            )
            if isinstance(result, td.Message):
                return TdlibMessage(result, session=self)
            return None

        if isinstance(file, td.InputMessageContact):
            result = await self._client.request(
                td_fn.SendMessage(
                    chat_id=chat_id,
                    input_message_content=file,
                )
            )
            if isinstance(result, td.Message):
                return TdlibMessage(result, session=self)
            return None

        return None

    async def _click_inline(
        self,
        chat_id: int,
        msg_id: int,
        data: bytes,
    ) -> None:
        """Click an inline button (callback query)."""
        if not self._client:
            return
        payload = td.CallbackQueryPayloadData(data=data)
        await self._client.request(
            td_fn.GetCallbackQueryAnswer(
                chat_id=chat_id,
                message_id=msg_id,
                payload=payload,
            )
        )

    async def _share_phone(self, chat_id: int) -> None:
        """Share our phone contact with a chat."""
        if not self._client:
            return
        me = await self.get_me()
        phone = me.phone
        if phone and not phone.startswith("+"):
            phone = f"+{phone}"
        if not phone:
            raise RuntimeError("No phone on account")
        contact = td.InputMessageContact(
            contact=td.Contact(
                phone_number=phone,
                first_name=me.first_name or "User",
                last_name=me.last_name or "",
                vcard="",
                user_id=me.id,
            ),
        )
        await self._client.request(
            td_fn.SendMessage(chat_id=chat_id, input_message_content=contact)
        )

    async def download_profile_photo(
        self,
        user: _FakeMe | int,
        file: str,
    ) -> str | None:
        """Download user's profile photo. user can be _FakeMe or int user_id."""
        if not self._client:
            return None
        try:
            user_id = user if isinstance(user, int) else user.id
            full = await self._client.get_user_full_info(user_id)
            photo = getattr(full, "photo", None) or getattr(full, "personal_photo", None)
            if not photo:
                return None
            # Try to get the big photo file
            big = getattr(photo, "big", None)
            if not big:
                return None
            file_id = getattr(big, "id", None) or getattr(big, "remote", None)
            if not file_id:
                return None
            result = await self._client.request(
                td_fn.DownloadFile(
                    file_id=big.id if hasattr(big, "id") else 0,
                    priority=5,
                    synchronous=True,
                )
            )
            if isinstance(result, td.File) and result.local and result.local.path_:
                import shutil
                shutil.copy2(result.local.path_, file)
                return file
        except Exception:
            logger.debug("Download profile photo failed", exc_info=True)
        return None

    async def update_profile(
        self,
        first_name: str,
        last_name: str = "",
        about: str | None = None,
    ) -> None:
        """Update profile name and bio."""
        if not self._client:
            return
        await self._client.request(
            td_fn.SetName(
                first_name=first_name[:64],
                last_name=(last_name or "")[:64],
            )
        )
        if about is not None:
            await self._client.request(
                td_fn.SetBio(bio=(about or "")[:70])
            )

    async def upload_profile_photo(self, photo_path: str) -> None:
        """Upload profile photo."""
        if not self._client:
            return
        p = Path(photo_path)
        if not p.exists():
            raise RuntimeError(f"File not found: {p}")
        await self._client.request(
            td_fn.SetProfilePhoto(
                photo=td.InputChatPhotoStatic(
                    photo=td.InputFileLocal(path=str(p)),
                ),
            )
        )

    async def set_online(self) -> None:
        """Set online status."""
        if not self._client:
            raise RuntimeError("TDLib client not connected")
        if self._auth_state != "ready":
            raise RuntimeError("Сессия не авторизована")
        try:
            await asyncio.wait_for(
                self._client.request(td_fn.SetOption(
                    name="online",
                    value=td.OptionValueBoolean(value=True),
                )),
                timeout=5.0,
            )
        except asyncio.TimeoutError:
            raise RuntimeError("TDLib не отвечает (timeout)")

    async def _resolve_chat_id(self, chat: int | str) -> int:
        """Resolve username or user_id to chat_id."""
        if isinstance(chat, int):
            # In TDLib, chat_id for private chats with users = user_id
            # But we need to try both: creating a private chat
            try:
                result = await self._client.request(
                    td_fn.CreatePrivateChat(user_id=chat, force=False)
                )
                if isinstance(result, td.Chat):
                    return result.id
            except Exception:
                pass
            return chat
        # String — username
        uname = str(chat).lstrip("@")
        result = await self._client.request(
            td_fn.SearchPublicChat(username=uname)
        )
        if isinstance(result, td.Chat):
            return result.id
        raise RuntimeError(f"Cannot resolve chat: {chat}")

    # TDLib authorization helpers for LoginFlow
    async def send_code_request(self, phone: str) -> dict:
        """Request auth code (for LoginFlow compatibility)."""
        if not self._client:
            raise RuntimeError("Not connected")
        result = await self._client.request(
            td_fn.SetAuthenticationPhoneNumber(
                phone_number=phone,
                settings=td.PhoneNumberAuthenticationSettings(
                    allow_flash_call=False,
                    allow_missed_call=False,
                    is_current_phone_number=False,
                    authentication_tokens=[],
                ),
            ),
            request_timeout=30.0,
        )
        logger.info("SetAuthenticationPhoneNumber result: %s", result)
        return {"phone_code_hash": "", "type": type("T", (), {"length": 5})()}

    async def sign_in(
        self,
        *,
        code: str = "",
        password: str = "",
    ) -> None:
        """Complete auth with code or 2FA password.

        Raises SessionPasswordNeeded if 2FA password is required after code.
        """
        if not self._client:
            raise RuntimeError("Not connected")
        if code:
            self._auth_state = ""  # reset before sending
            await self._client.request(
                td_fn.CheckAuthenticationCode(code=code),
                request_timeout=30.0,
            )
            # After code accepted, TDLib may transition to WaitPassword (2FA).
            # Give the update loop a moment to process the state change.
            await asyncio.sleep(0.5)
            if self._auth_state == "wait_password":
                raise SessionPasswordNeeded("PASSWORD_REQUIRED")
        elif password:
            if self._auth_state == "ready":
                logger.info("Auth already ready — skipping password submission")
                return
            await self._client.request(
                td_fn.CheckAuthenticationPassword(password=password),
                request_timeout=30.0,
            )

    # Compatibility: __call__ for TDLib requests (like Telethon's client(...))
    async def __call__(self, request: Any) -> Any:
        """Forward raw TDLib requests (for compat with Telethon client(...) calls)."""
        if not self._client:
            raise RuntimeError("Not connected")
        return await self._client.request(request)

    # For GetFullUserRequest compat
    async def get_full_user(self, user_id: int) -> Any:
        if not self._client:
            return None
        return await self._client.get_user_full_info(user_id)

    async def upload_file(self, path: str) -> Any:
        """For compat — not needed with TDLib (files are sent inline)."""
        return td.InputFileLocal(path=path)
