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
        """Internal connect — called under _tdlib_connect_lock."""
        # Clear old TDLib database files — previous unclean shutdowns can
        # corrupt the binlog/sqlite and cause C-level segfaults on next open.
        import shutil
        if os.path.isdir(self.session_dir):
            logger.info("Clearing old TDLib session dir: %s", self.session_dir)
            shutil.rmtree(self.session_dir, ignore_errors=True)
        os.makedirs(self.session_dir, exist_ok=True)

        tdjson_path = self._find_tdjson_library()
        if tdjson_path:
            logger.info("Using tdjson library: %s", tdjson_path)

        # CRITICAL FIX: aiotdlib 0.27.x has WRONG ctypes binding for
        # td_set_log_message_callback.  TDLib 1.8.x signature is:
        #   void td_set_log_message_callback(int max_verbosity_level, callback)
        # but aiotdlib binds it as (callback) — ONE arg.  Result: callback
        # pointer is interpreted as the int arg, actual callback slot = stack
        # garbage → TDLib background thread calls garbage address → crash.
        # We replace CoreTDJson.__init__ entirely to fix the binding BEFORE
        # the first call.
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

                # FIX: correct 2-arg signature for TDLib >= 1.8.0
                self_core._td_set_log_message_callback = self_core._tdjson.td_set_log_message_callback
                self_core._td_set_log_message_callback.restype = None
                self_core._td_set_log_message_callback.argtypes = [c_int, _tj.LogMessageCallback]

                cb = _tj.LogMessageCallback(self_core._CoreTDJson__log_message_callback)
                self_core._kept_callback = cb  # prevent GC
                # max_verbosity_level=1024 → receive all log levels via callback
                self_core._td_set_log_message_callback(1024, cb)

            _tj.CoreTDJson.__init__ = _patched_core_init
            _tj.CoreTDJson._callback_fix_applied = True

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

        # Monkey-patch aiotdlib to handle unknown TDLib update types.
        # tdjson pip package (v1.8.60+) is newer than what aiotdlib 0.27.x expects (v1.8.46),
        # so parse_tdlib_object() returns raw dicts for unknown @type values.
        # Those dicts crash _handle_pending_request (.EXTRA) and _call_handlers (.ID).
        _orig_handle_pending = self._client._handle_pending_request
        _orig_call_handlers = self._client._call_handlers

        async def _safe_handle_pending(update):
            if isinstance(update, dict):
                # Still resolve pending requests by @extra so they don't timeout.
                extra = update.get("@extra")
                if extra:
                    pr = self._client._pending_requests.get(extra)
                    if pr is not None:
                        t = update.get("@type", "")
                        if t == "error":
                            from aiotdlib.api.types import Error
                            err = Error(
                                code=update.get("code", 0),
                                message=update.get("message", ""),
                            )
                            err.EXTRA = extra
                            pr.update = err
                        else:
                            from aiotdlib.api.types import Ok
                            ok = Ok()
                            ok.EXTRA = extra
                            pr.update = ok
                        pr.ready_event.set()
                        logger.debug("Resolved pending request %s from dict (@type=%s)", extra, t)
                return
            return await _orig_handle_pending(update)

        async def _safe_call_handlers(update):
            if isinstance(update, dict):
                t = update.get("@type", "")
                if t:
                    logger.debug("Skipping unknown dict update: @type=%s", t)
                return
            return await _orig_call_handlers(update)

        self._client._handle_pending_request = _safe_handle_pending
        self._client._call_handlers = _safe_call_handlers

        # Also patch _updates_loop to handle auth state dict updates
        _orig_updates_loop = self._client._updates_loop

        async def _patched_updates_loop():
            """Wraps update loop to handle dict-typed auth state updates."""
            logger.info("Update loop STARTED")
            try:
                await _orig_updates_loop()
            except asyncio.CancelledError:
                logger.info("Update loop cancelled (normal shutdown)")
            except Exception as e:
                logger.error("Update loop CRASHED: %s", e, exc_info=True)
            else:
                logger.warning("Update loop exited NORMALLY (no more packets?)")

        self._client._updates_loop = _patched_updates_loop

        # Patch stop() to log who called it
        _orig_stop = self._client.stop

        async def _traced_stop():
            import traceback
            logger.warning("stop() called — stack:\n%s", "".join(traceback.format_stack()))
            return await _orig_stop()

        self._client.stop = _traced_stop

        # Patch _on_authorization_state_update to log state transitions
        _orig_on_auth = self._client._on_authorization_state_update

        async def _traced_on_auth(authorization_state):
            state_id = getattr(authorization_state, 'ID', None) or str(type(authorization_state))
            logger.info("Auth state update → %s", state_id)
            return await _orig_on_auth(authorization_state)

        self._client._on_authorization_state_update = _traced_on_auth

        # Register new message handler
        self._client.add_event_handler(
            self._on_update_new_message,
            update_type="updateNewMessage",
        )

        # Monkey-patch authorize() so start() doesn't block waiting for full auth.
        # Auth is driven externally by login_flow (send_code_request → sign_in).
        _orig_authorize = self._client.authorize
        _orig_set_phone = self._client._set_authentication_phone_number_or_check_bot_token

        async def _authorize_no_wait():
            """Send GetAuthorizationState but don't wait for completion."""
            logger.info("authorize() patched — not waiting for auth event")
            from aiotdlib.api import GetAuthorizationState
            await self._client.send(GetAuthorizationState())

        async def _skip_phone():
            """Skip sending dummy phone — real phone comes via send_code_request."""
            logger.info("Skipping auto phone send — waiting for login_flow")

        self._client.authorize = _authorize_no_wait
        self._client._set_authentication_phone_number_or_check_bot_token = _skip_phone

        # Patch ALL interactive auth methods that call ainput() — they would
        # block/crash in a headless uvicorn process (no stdin).
        # Auth is driven externally by login_flow (send_code_request → sign_in).
        async def _skip_check_code():
            self._auth_state = "wait_code"
            logger.info("Auth state → wait_code (skipping interactive input)")

        async def _skip_check_password():
            self._auth_state = "wait_password"
            logger.info("Auth state → wait_password (skipping interactive input)")

        async def _skip_register():
            self._auth_state = "wait_registration"
            logger.info("Auth state → wait_registration (skipping interactive input)")

        async def _skip_email():
            self._auth_state = "wait_email"
            logger.info("Auth state → wait_email (skipping interactive input)")

        async def _skip_email_code():
            self._auth_state = "wait_email_code"
            logger.info("Auth state → wait_email_code (skipping interactive input)")

        self._client._check_authentication_code = _skip_check_code
        self._client._check_authentication_password = _skip_check_password
        self._client._register_user = _skip_register
        self._client._set_authentication_email_address = _skip_email
        self._client._check_authentication_email_code = _skip_email_code

        try:
            await self._client.start()
            logger.info("TDLib client started (auth pending)")
            # Monitor update task for unexpected exits
            if self._client._update_task:
                def _on_update_done(task):
                    try:
                        exc = task.exception()
                        logger.error("Update task FINISHED with exception: %s", exc)
                    except asyncio.CancelledError:
                        logger.info("Update task was cancelled")
                    except asyncio.InvalidStateError:
                        pass
                    else:
                        if exc is None:
                            logger.warning("Update task FINISHED without exception (loop ended)")
                self._client._update_task.add_done_callback(_on_update_done)
        except asyncio.CancelledError:
            logger.warning("start() cancelled — cleaning up")
            self._client = None
            raise
        except Exception as e:
            logger.error("TDLib start() failed: %s", e, exc_info=True)
            self._client = None
            raise
        finally:
            # Keep ALL patches permanent — do NOT restore authorize() or _set_phone.
            # Restoring authorize() causes the update loop to re-call the original,
            # which blocks on _authorized_event.wait() (never set) → client stops.
            pass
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
            return
        await self._client.request(td_fn.SetOption(
            name="online",
            value=td.OptionValueBoolean(value=True),
        ))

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
