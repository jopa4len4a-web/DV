"""Background automation worker — per-account concurrent processing."""
from __future__ import annotations

import asyncio
import logging
import random
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import SessionLocal
from app.db.models import ActivityLog, FilterRule, Lead, LeadMessage, ProfileTemplate, SwipeLog, TgAccount
from app.services.anti_shadow import anti_shadow
from app.services.bot_parser import is_verification_prompt
from app.services.humanizer import human_delay
from app.services.lead_handler import LeadHandler
from app.services.profile_filter import ProfileFilter
from app.services.runtime_settings import resolve_anti_shadow
from app.services.session_manager import session_manager

logger = logging.getLogger(__name__)


class AutomationWorker:
    def __init__(self) -> None:
        self.running = False
        self._task: asyncio.Task | None = None
        self._account_tasks: dict[int, asyncio.Task] = {}
        self.last_tick: datetime | None = None
        self.active_accounts: list[int] = []

    async def start(self) -> None:
        if self.running:
            return
        self.running = True
        self._task = asyncio.create_task(self._supervisor())
        logger.info("Automation worker started")

    async def stop(self) -> None:
        self.running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        for t in list(self._account_tasks.values()):
            t.cancel()
        self._account_tasks.clear()
        await session_manager.release_all()
        logger.info("Automation worker stopped")

    async def _supervisor(self) -> None:
        while self.running:
            try:
                async with SessionLocal() as db:
                    r = await db.execute(
                        select(TgAccount).where(TgAccount.status == "active")
                    )
                    accounts = r.scalars().all()
                    self.active_accounts = [a.id for a in accounts]
                    active_ids = set(self.active_accounts)

                    for aid, task in list(self._account_tasks.items()):
                        if task.done():
                            del self._account_tasks[aid]
                        elif aid not in active_ids:
                            task.cancel()
                            del self._account_tasks[aid]

                    for account in accounts:
                        if account.id not in self._account_tasks:
                            self._account_tasks[account.id] = asyncio.create_task(
                                self._account_loop(account.id)
                            )

                self.last_tick = datetime.utcnow()
            except Exception as e:
                logger.exception("Supervisor error: %s", e)
            await asyncio.sleep(8)

    async def _account_loop(self, account_id: int) -> None:
        while self.running:
            cfg: dict | None = None
            try:
                async with SessionLocal() as db:
                    r = await db.execute(select(TgAccount).where(TgAccount.id == account_id))
                    account = r.scalar_one_or_none()
                    if not account or account.status != "active":
                        break
                    cfg = resolve_anti_shadow(account.meta)
                    await self._process_account(db, account, cfg)
                    await db.commit()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.exception("Account %s error: %s", account_id, e)
                async with SessionLocal() as db:
                    r = await db.execute(select(TgAccount).where(TgAccount.id == account_id))
                    account = r.scalar_one_or_none()
                    if account:
                        account.last_error = str(e)[:500]
                        if "captcha" in str(e).lower() or "shadow" in str(e).lower():
                            account.status = "shadow"
                        else:
                            account.status = "paused"
                        db.add(
                            ActivityLog(
                                level="error",
                                source=f"account:{account_id}",
                                message=str(e)[:500],
                            )
                        )
                        await db.commit()
                break

            # Полная пауза между свайпами (без потолка 60с — иначе safe-режим бесполезен)
            delay = anti_shadow.swipe_delay(account_id, cfg)
            await asyncio.sleep(delay)

    async def _process_account(
        self, db: AsyncSession, account: TgAccount, cfg: dict | None = None
    ) -> None:
        limits = cfg or resolve_anti_shadow(account.meta)
        client = await session_manager.get(account)
        lead_handler = LeadHandler(db)

        # 1. Handle incoming DMs (highest priority)
        for _ in range(10):
            dm = await client.poll_dm()
            if not dm:
                break
            uid, uname, text = dm
            if not text.strip():
                continue
            await lead_handler.handle_incoming_dm(client, account.id, uid, uname, text)

        signals: list[str] = []
        if client.state.last_signal:
            signals.append(client.state.last_signal)

        if anti_shadow.should_pause_account(account.id, signals, limits):
            account.status = "paused"
            account.shadow_score = anti_shadow.shadow_score(account.id, signals, limits)
            db.add(
                ActivityLog(
                    level="warn",
                    source=f"account:{account.id}",
                    message=f"Paused: shadow score {account.shadow_score:.2f}",
                )
            )
            return

        # 2. Входящие редко и БЕЗ /start
        b = anti_shadow.budget(account.id)
        check_incoming = b.session_swipes > 0 and b.session_swipes % 12 == 0
        if check_incoming:
            can_in, reason_in = anti_shadow.can_accept_incoming(account.id, limits)
            if can_in and anti_shadow.should_accept_incoming(account.id, limits):
                inc = await client.process_incoming_likes(accept=True)
                if inc.signal in ("captcha", "shadow", "rate_limit"):
                    account.status = "shadow"
                    account.shadow_score = 1.0
                    account.last_error = "Требуется верификация / лимит Дайвинчика"
                    db.add(
                        ActivityLog(
                            level="warn",
                            source=f"account:{account.id}",
                            message=account.last_error,
                        )
                    )
                    return
                if inc.action == "accept_incoming":
                    await self._apply_incoming(db, account, inc, lead_handler, reason_in)

        # 3. Swipe — только ❤️/👎
        can_swipe, reason = anti_shadow.can_swipe(account.id, limits)
        if not can_swipe:
            cool = anti_shadow.cooldown_delay(reason, limits)
            logger.info("Account %s swipe cooldown %s (%.0fs)", account.id, reason, cool)
            await asyncio.sleep(min(cool, 1800))
            return

        if anti_shadow.needs_session_break(account.id):
            delay = anti_shadow.session_break_delay(limits)
            anti_shadow.reset_session(account.id)
            client.state.in_feed = False
            client.state.feed_enter_attempts = 0
            logger.info("Account %s session break ~%.0fs", account.id, delay)
            await human_delay(delay * 0.7, delay * 1.15)
            return

        latest = await client._latest_bot_message()
        if latest and is_verification_prompt(client._msg_text(latest)):
            account.status = "shadow"
            account.shadow_score = 1.0
            account.last_error = "Дайвинчик просит верификацию — свайпы остановлены"
            db.add(
                ActivityLog(
                    level="warn",
                    source=f"account:{account.id}",
                    message=account.last_error,
                )
            )
            return

        fr = await db.execute(select(FilterRule).where(FilterRule.is_active.is_(True)).limit(1))
        pf = ProfileFilter(fr.scalar_one_or_none())

        profile = await client.read_current_profile()
        if not profile:
            allow_start = client.state.feed_enter_attempts == 0 and not client.state.in_feed
            client.state.feed_enter_attempts += 1
            if client.state.feed_enter_attempts > 3:
                logger.warning("Account %s: feed enter failed, backing off", account.id)
                await asyncio.sleep(random.uniform(45, 90))
                client.state.feed_enter_attempts = 1
                return
            await client.open_feed(allow_start=allow_start)
            profile = await client.read_current_profile()
        if not profile:
            logger.info("Account %s: waiting for profile (no /start spam)", account.id)
            await asyncio.sleep(random.uniform(8, 18))
            return

        client.state.feed_enter_attempts = 0
        client.state.in_feed = True

        filter_like, score, filt_reason = pf.should_like(profile)
        should_like, decide_reason = anti_shadow.decide_like(
            account.id, filter_like, score, cfg=limits
        )

        think = anti_shadow.swipe_delay(account.id, limits, liked=None)
        await human_delay(max(4.0, think * 0.4), max(8.0, think * 0.75))

        result = await client.swipe(like=should_like)

        if result.signal in ("captcha", "shadow", "rate_limit") or result.error == "captcha":
            account.status = "shadow"
            account.shadow_score = 0.95
            account.last_error = "Верификация / антибот Дайвинчика"
            db.add(
                ActivityLog(
                    level="warn",
                    source=f"account:{account.id}",
                    message=f"Signal: {result.signal or result.error}",
                )
            )
            return

        if result.action == "error":
            if result.error in ("empty_feed", "no_profile", "not_profile_card"):
                client.state.in_feed = False
                return
            raise RuntimeError(result.error)

        if should_like:
            anti_shadow.record_like(account.id)
            account.likes_sent_today += 1
        else:
            anti_shadow.record_skip(account.id)

        if result.mutual and result.contact_username:
            account.mutual_today += 1
            lead = await lead_handler.get_or_create_lead(
                account.id,
                0,
                result.contact_username,
                display_name=result.contact_username,
            )
            # Отправляем первое сообщение если настроено в кампании
            try:
                await lead_handler.send_initial_message(client, account.id, lead)
            except Exception as e:
                logger.warning("Initial message to %s failed: %s", result.contact_username, e)

        reason_log = (
            f"{filt_reason}|{decide_reason}"
            if should_like
            else f"skip:{filt_reason}|{decide_reason}"
        )
        db.add(
            SwipeLog(
                account_id=account.id,
                action=result.action,
                profile_name=profile.name,
                profile_age=profile.age,
                profile_city=profile.city,
                profile_text=profile.raw_text[:500],
                score=score,
                reason=reason_log,
            )
        )
        account.last_action_at = datetime.utcnow()
        account.shadow_score = anti_shadow.shadow_score(account.id, signals, limits)
        account.last_error = ""

    async def register_account(self, db: AsyncSession, account_id: int) -> bool:
        """Кнопка «Регистрация» — всегда /start + мастер с нуля."""
        result = await self.apply_account_profile(db, account_id, mode="register")
        return bool(result.get("ok"))

    def _template_photos(self, tpl: ProfileTemplate) -> list[str]:
        from app.config import ROOT

        photos: list[str] = []
        seen: set[str] = set()
        for p in tpl.photos or []:
            if p.startswith("/uploads/") or p.startswith("uploads/"):
                path = str(ROOT / "uploads" / Path(p).name)
            else:
                path = p
            key = path.lower()
            if key in seen:
                continue
            seen.add(key)
            photos.append(path)
        return photos

    async def apply_account_profile(
        self,
        db: AsyncSession,
        account_id: int,
        template_id: int | None = None,
        *,
        mode: str | None = None,
    ) -> dict:
        r = await db.execute(select(TgAccount).where(TgAccount.id == account_id))
        account = r.scalar_one_or_none()
        if not account:
            raise KeyError("Аккаунт не найден")
        if template_id is not None:
            account.template_id = template_id
        tpl: ProfileTemplate | None = None
        tid = account.template_id
        if tid:
            tr = await db.execute(select(ProfileTemplate).where(ProfileTemplate.id == tid))
            tpl = tr.scalar_one_or_none()
        if not tpl:
            account.last_error = "Не выбран шаблон анкеты"
            await db.flush()
            return {
                "ok": False,
                "account_id": account.id,
                "label": account.label,
                "skipped": False,
                "error": account.last_error,
            }

        from app.config import resolve_session_path

        session_file = Path(str(resolve_session_path(account.session_path)) + ".session")
        if not session_file.exists():
            account.last_error = "Telegram недоступен"
            await db.flush()
            return {
                "ok": False,
                "account_id": account.id,
                "label": account.label,
                "skipped": True,
                "error": account.last_error,
            }

        was_registered = bool(account.daivinchik_registered)
        photos = self._template_photos(tpl)
        import hashlib

        fp_src = "|".join(
            [
                str(tpl.name or ""),
                str(tpl.age or ""),
                str(tpl.city or ""),
                str(tpl.bio or ""),
                str(tpl.gender or ""),
                str(tpl.looking_for or ""),
                ",".join(photos),
            ]
        )
        fp = hashlib.sha256(fp_src.encode("utf-8")).hexdigest()
        meta = dict(account.meta or {})
        prev_fp = meta.get("daivinchik_fp")
        force_refill = prev_fp != fp

        # Регистрация — всегда register; «Сохранить/Изменить» — update если уже есть анкета
        if mode == "register":
            apply_mode = "register"
            force_refill = True
        elif mode == "update":
            apply_mode = "update"
        else:
            apply_mode = "update" if was_registered else "register"

        # Уже в боте и ничего не менялось — не спамим Дайвинчик
        if apply_mode == "update" and was_registered and not force_refill:
            account.last_error = ""
            db.add(
                ActivityLog(
                    level="info",
                    source=f"account:{account.id}",
                    message="Анкета в Дайвинчике без изменений — пропуск",
                )
            )
            await db.flush()
            return {
                "ok": True,
                "account_id": account.id,
                "label": account.label,
                "skipped": True,
                "error": "",
            }

        try:
            client = await session_manager.get(account)
            ok = await client.apply_profile(
                name=tpl.name,
                age=tpl.age,
                city=tpl.city,
                bio=tpl.bio,
                gender=tpl.gender,
                looking_for=tpl.looking_for,
                photo_paths=photos,
                mode=apply_mode,
                force_refill=force_refill if apply_mode == "update" else True,
            )
        except Exception as e:
            logger.exception("Apply profile failed for account %s", account_id)
            account.last_error = str(e)[:400]
            if apply_mode == "register" or not was_registered:
                account.status = "idle"
            db.add(
                ActivityLog(
                    level="error",
                    source=f"account:{account.id}",
                    message=f"Анкета в Дайвинчике не обновилась: {e}",
                )
            )
            await db.flush()
            return {
                "ok": False,
                "account_id": account.id,
                "label": account.label,
                "skipped": False,
                "error": account.last_error,
            }

        if ok:
            account.daivinchik_registered = True
            account.profile_complete = True
            account.status = "active"
            account.last_error = ""
            account.last_action_at = datetime.utcnow()
            meta = dict(account.meta or {})
            meta["daivinchik_fp"] = fp
            account.meta = meta
            action = "зарегистрирована" if apply_mode == "register" else "обновлена"
            db.add(
                ActivityLog(
                    level="info",
                    source=f"account:{account.id}",
                    message=f"Анкета в Дайвинчике {action}: {tpl.name}, {tpl.age}",
                )
            )
        else:
            if apply_mode == "register" or not was_registered:
                account.daivinchik_registered = False
                account.profile_complete = False
                account.status = "idle"
            account.last_error = "Дайвинчик не подтвердил анкету"
            db.add(
                ActivityLog(
                    level="warn",
                    source=f"account:{account.id}",
                    message="Дайвинчик не подтвердил обновление анкеты",
                )
            )
        await db.flush()
        return {
            "ok": ok,
            "account_id": account.id,
            "label": account.label,
            "skipped": False,
            "error": "" if ok else account.last_error,
        }

    async def send_lead_message(self, db: AsyncSession, lead_id: int, text: str) -> LeadMessage:
        body = (text or "").strip()
        if not body:
            raise ValueError("Введите сообщение")
        r = await db.execute(select(Lead).where(Lead.id == lead_id))
        lead = r.scalar_one_or_none()
        if not lead:
            raise KeyError("Лид не найден")
        ar = await db.execute(select(TgAccount).where(TgAccount.id == lead.account_id))
        account = ar.scalar_one_or_none()
        if not account:
            raise RuntimeError("Аккаунт лида не найден")
        client = await session_manager.get(account)
        await client.send_dm(lead.tg_user_id, body, username=lead.tg_username)
        if not lead.tg_user_id and lead.tg_username:
            try:
                entity = await client.client.get_entity(lead.tg_username)
                lead.tg_user_id = getattr(entity, "id", 0) or 0
            except Exception:
                logger.debug("Could not resolve entity for @%s", lead.tg_username)
        msg = LeadMessage(lead_id=lead.id, direction="out", text=body)
        db.add(msg)
        lead.message_count = (lead.message_count or 0) + 1
        lead.updated_at = datetime.utcnow()
        await db.flush()
        await db.refresh(msg)
        return msg

    async def _apply_incoming(
        self,
        db: AsyncSession,
        account: TgAccount,
        inc,
        lead_handler: LeadHandler,
        reason: str,
    ) -> None:
        anti_shadow.record_incoming(account.id, True)
        account.likes_received_today += 1
        if inc.mutual and inc.contact_username:
            await lead_handler.get_or_create_lead(
                account.id,
                0,
                inc.contact_username,
                display_name=inc.contact_username,
            )
            account.mutual_today += 1
        db.add(
            SwipeLog(
                account_id=account.id,
                action="accept_incoming",
                profile_name=inc.contact_username or (inc.profile.name if inc.profile else ""),
                profile_age=inc.profile.age if inc.profile else 0,
                profile_city=inc.profile.city if inc.profile else "",
                reason=reason,
            )
        )
        account.last_action_at = datetime.utcnow()

    async def accept_all_likes(
        self, db: AsyncSession, account_id: int, max_count: int = 40
    ) -> dict:
        r = await db.execute(select(TgAccount).where(TgAccount.id == account_id))
        account = r.scalar_one_or_none()
        if not account:
            raise RuntimeError("Аккаунт не найден")
        client = await session_manager.get(account)
        lead_handler = LeadHandler(db)
        accepted = 0
        mutual = 0
        stopped = ""
        for _ in range(max_count):
            inc = await client.process_incoming_likes(accept=True)
            if inc.signal in ("captcha", "shadow", "rate_limit"):
                account.status = "shadow"
                account.shadow_score = 1.0
                stopped = inc.signal
                break
            if inc.action == "none" or inc.error in ("no_incoming", "no_incoming_likes"):
                stopped = "empty"
                break
            if inc.action == "error":
                stopped = inc.error or "error"
                break
            await self._apply_incoming(db, account, inc, lead_handler, "manual_accept_all")
            accepted += 1
            if inc.mutual:
                mutual += 1
            await asyncio.sleep(1.4)
        db.add(
            ActivityLog(
                level="info",
                source=f"account:{account.id}",
                message=f"Принято входящих лайков: {accepted}"
                + (f", взаимных: {mutual}" if mutual else ""),
            )
        )
        account.last_error = ""
        await db.flush()
        return {
            "ok": True,
            "accepted": accepted,
            "mutual": mutual,
            "stopped_reason": stopped,
        }

    async def ping_online(self, db: AsyncSession, account_id: int) -> dict:
        r = await db.execute(select(TgAccount).where(TgAccount.id == account_id))
        account = r.scalar_one_or_none()
        if not account:
            raise RuntimeError("Аккаунт не найден")
        try:
            client = await session_manager.get(account)
            await client.ping_online()
        except Exception as e:
            err_msg = str(e)[:200]
            logger.warning("ping_online failed for %s: %s", account_id, err_msg)
            # Don't change account status on ping failure — just report
            raise RuntimeError(f"Ping не удался: {err_msg}") from e
        stamp = datetime.utcnow().isoformat()
        account.meta = {**(account.meta or {}), "last_ping_at": stamp}
        from sqlalchemy.orm.attributes import flag_modified

        flag_modified(account, "meta")
        account.last_action_at = datetime.utcnow()
        account.last_error = ""
        await db.flush()
        return {"ok": True, "last_ping_at": stamp}

    async def set_telegram_name(
        self,
        db: AsyncSession,
        account_id: int,
        first_name: str,
        last_name: str = "",
        about: str | None = None,
    ) -> dict:
        r = await db.execute(select(TgAccount).where(TgAccount.id == account_id))
        account = r.scalar_one_or_none()
        if not account:
            raise RuntimeError("Аккаунт не найден")
        client = await session_manager.get(account)
        await client.set_profile_name(first_name, last_name, about=about)
        account.last_action_at = datetime.utcnow()
        account.last_error = ""
        await db.flush()
        return {"ok": True}

    async def set_telegram_photo(self, db: AsyncSession, account_id: int, photo_path: str) -> dict:
        r = await db.execute(select(TgAccount).where(TgAccount.id == account_id))
        account = r.scalar_one_or_none()
        if not account:
            raise RuntimeError("Аккаунт не найден")
        client = await session_manager.get(account)
        await client.set_profile_photo(photo_path)
        account.last_action_at = datetime.utcnow()
        account.last_error = ""
        await db.flush()
        return {"ok": True}

    async def telegram_info(self, account: TgAccount) -> dict | None:
        try:
            client = await session_manager.get(account)
            return await client.get_me_info()
        except Exception as e:
            logger.warning("telegram_info failed for account %s: %s", account.id, e)
            return None


worker = AutomationWorker()
