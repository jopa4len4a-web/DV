"""Telegram-панель управления: тот же набор действий, что и в веб-панели."""
from __future__ import annotations

import html
import logging

from sqlalchemy import func, select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from app.config import get_settings
from telegram.ext import ConversationHandler, MessageHandler, filters

from app.database import SessionLocal
from app.db.models import ActivityLog, Campaign, Lead, LeadMessage, TgAccount
from app.services.runtime_settings import (
    PRESETS,
    anti_shadow_dict,
    detect_preset,
    persist_anti_shadow,
)
from app.services.worker import worker

# ConversationHandler states for editing campaign fields
(
    EDIT_SYSTEM_PROMPT,
    EDIT_OFFER_TEXT,
    EDIT_OFFER_LINK,
    EDIT_INITIAL_MSG,
) = range(4)

# Temporary storage for which campaign is being edited
_editing: dict[int, int] = {}  # user_id -> campaign_id

logger = logging.getLogger(__name__)
_app: Application | None = None

LEADS_PAGE = 8
PRESET_TITLES = {
    "safe": "Осторожный",
    "balanced": "Баланс",
    "aggressive": "Быстрый",
    "custom": "Свой",
}


def _is_admin(user_id: int) -> bool:
    ids = get_settings().admin_ids
    return not ids or user_id in ids


def _esc(text: str) -> str:
    return html.escape(text or "")


def _home_kb() -> InlineKeyboardMarkup:
    toggle = "⏸ Остановить" if worker.running else "▶️ Запустить"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📊 Обзор", callback_data="home"),
                InlineKeyboardButton(toggle, callback_data="worker:toggle"),
            ],
            [
                InlineKeyboardButton("📱 Аккаунты", callback_data="accounts"),
                InlineKeyboardButton("💞 Лиды", callback_data="leads:0"),
            ],
            [
                InlineKeyboardButton("🎯 Кампании", callback_data="campaigns"),
                InlineKeyboardButton("🛡 Анти-бан", callback_data="shadow"),
            ],
            [
                InlineKeyboardButton("📋 Журнал", callback_data="logs"),
                InlineKeyboardButton("🌐 Веб-панель", url=get_settings().web_panel_url),
            ],
        ]
    )


def _back_kb(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([*rows, [InlineKeyboardButton("‹ Назад", callback_data="home")]])


async def _show(update: Update, text: str, kb: InlineKeyboardMarkup) -> None:
    """Правит текущее сообщение при нажатии кнопки, иначе отправляет новое."""
    q = update.callback_query
    if q:
        try:
            await q.edit_message_text(text, parse_mode="HTML", reply_markup=kb)
        except BadRequest as e:
            # Telegram ругается, если текст не изменился — это не ошибка.
            if "not modified" not in str(e).lower():
                raise
    elif update.message:
        await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)


# ─────────────────────────────────────────────────────────────── экраны


async def _screen_home() -> tuple[str, InlineKeyboardMarkup]:
    async with SessionLocal() as db:
        total = (await db.execute(select(func.count(TgAccount.id)))).scalar() or 0
        active = (
            await db.execute(
                select(func.count(TgAccount.id)).where(TgAccount.status == "active")
            )
        ).scalar() or 0
        risky = (
            await db.execute(
                select(func.count(TgAccount.id)).where(TgAccount.shadow_score >= 0.5)
            )
        ).scalar() or 0
        likes = (await db.execute(select(func.sum(TgAccount.likes_sent_today)))).scalar() or 0
        incoming = (
            await db.execute(select(func.sum(TgAccount.likes_received_today)))
        ).scalar() or 0
        mutual = (await db.execute(select(func.sum(TgAccount.mutual_today)))).scalar() or 0
        leads = (await db.execute(select(func.count(Lead.id)))).scalar() or 0
        warming = (
            await db.execute(select(func.count(Lead.id)).where(Lead.stage == "warming"))
        ).scalar() or 0
        converted = (
            await db.execute(select(func.count(Lead.id)).where(Lead.stage == "converted"))
        ).scalar() or 0

    state = "🟢 работает" if worker.running else "🔴 остановлен"
    tick = worker.last_tick.strftime("%H:%M:%S") if worker.last_tick else "—"
    text = (
        f"<b>CharmFlow</b> · Дайвинчик\n"
        f"Воркер: {state} · цикл {tick}\n\n"
        f"<b>Аккаунты</b>\n"
        f"всего {total} · активных {active}"
        + (f" · ⚠️ в риске {risky}" if risky else "")
        + "\n\n"
        f"<b>Сегодня</b>\n"
        f"лайков {likes} · входящих {incoming} · взаимных {mutual}\n\n"
        f"<b>Лиды</b>\n"
        f"всего {leads} · в прогреве {warming} · конверсий {converted}\n\n"
        f"Профиль риска: {PRESET_TITLES.get(detect_preset(), 'свой')}"
    )
    return text, _home_kb()


async def _screen_accounts() -> tuple[str, InlineKeyboardMarkup]:
    async with SessionLocal() as db:
        rows = (
            (await db.execute(select(TgAccount).order_by(TgAccount.id.desc()).limit(20)))
            .scalars()
            .all()
        )

    if not rows:
        return (
            "Аккаунтов пока нет.\n\nДобавьте их в веб-панели.",
            _back_kb(),
        )

    icon = {"active": "🟢", "paused": "⏸", "shadow": "⚠️", "banned": "⛔", "connecting": "⏳"}
    lines = [
        f"{icon.get(a.status, '⚪️')} <b>{_esc(a.label)}</b> — {_esc(a.status)}\n"
        f"    ↑{a.likes_sent_today} ↓{a.likes_received_today} ♥{a.mutual_today}"
        f" · риск {round(a.shadow_score * 100)}%"
        + (f"\n    ⚠️ {_esc(a.last_error[:80])}" if a.last_error else "")
        for a in rows
    ]
    buttons = [
        [InlineKeyboardButton(f"{icon.get(a.status, '⚪️')} {a.label[:24]}", callback_data=f"acc:{a.id}")]
        for a in rows[:10]
    ]
    return "<b>Аккаунты</b>\n\n" + "\n".join(lines), _back_kb(*buttons)


async def _screen_account(aid: int) -> tuple[str, InlineKeyboardMarkup]:
    async with SessionLocal() as db:
        acc = (await db.execute(select(TgAccount).where(TgAccount.id == aid))).scalar_one_or_none()
    if not acc:
        return "Аккаунт не найден.", _back_kb()

    text = (
        f"<b>{_esc(acc.label)}</b>\n"
        f"статус: {_esc(acc.status)}\n"
        f"телефон: {_esc(acc.phone) or '—'}\n"
        f"анкета: {'привязана' if acc.template_id else 'не выбрана'}\n"
        f"в Дайвинчике: {'да' if acc.daivinchik_registered else 'нет'}\n\n"
        f"лайков сегодня: {acc.likes_sent_today}\n"
        f"входящих: {acc.likes_received_today}\n"
        f"взаимных: {acc.mutual_today}\n"
        f"риск бана: {round(acc.shadow_score * 100)}%"
    )
    if acc.last_error:
        text += f"\n\n⚠️ {_esc(acc.last_error[:200])}"

    row = [
        InlineKeyboardButton(
            "⏸ Пауза" if acc.status == "active" else "▶️ Старт",
            callback_data=f"acc:{aid}:{'pause' if acc.status == 'active' else 'start'}",
        )
    ]
    extra: list[InlineKeyboardButton] = []
    if acc.daivinchik_registered:
        extra.append(
            InlineKeyboardButton("❤ Принять все лайки", callback_data=f"acc:{aid}:likes")
        )
    elif acc.template_id:
        extra.append(InlineKeyboardButton("🤖 Регистрация", callback_data=f"acc:{aid}:register"))
    extra.append(InlineKeyboardButton("📡 Ping", callback_data=f"acc:{aid}:ping"))
    return text, _back_kb(
        row, extra, [InlineKeyboardButton("‹ К аккаунтам", callback_data="accounts")]
    )


async def _screen_leads(page: int) -> tuple[str, InlineKeyboardMarkup]:
    async with SessionLocal() as db:
        total = (await db.execute(select(func.count(Lead.id)))).scalar() or 0
        rows = (
            (
                await db.execute(
                    select(Lead)
                    .order_by(Lead.updated_at.desc())
                    .offset(page * LEADS_PAGE)
                    .limit(LEADS_PAGE)
                )
            )
            .scalars()
            .all()
        )

    if not rows:
        return (
            "Лидов пока нет.\n\nОни появятся после первых взаимных лайков — "
            "воркер сам напишет первым и начнёт прогрев.",
            _back_kb(),
        )

    pages = max(1, -(-total // LEADS_PAGE))
    lines = [
        f"• <b>{_esc(l.tg_username and '@' + l.tg_username or l.display_name or f'lead {l.id}')}</b>"
        f" — {l.message_count} сообщ."
        for l in rows
    ]

    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton("‹ Раньше", callback_data=f"leads:{page - 1}"))
    if (page + 1) * LEADS_PAGE < total:
        nav.append(InlineKeyboardButton("Позже ›", callback_data=f"leads:{page + 1}"))

    detail = [
        [
            InlineKeyboardButton(
                f"💬 {(l.tg_username and '@' + l.tg_username or l.display_name or str(l.id))[:24]}",
                callback_data=f"lead:{l.id}",
            )
        ]
        for l in rows[:5]
    ]
    rows_kb = [*detail]
    if nav:
        rows_kb.append(nav)

    text = f"<b>Лиды</b> · {total} всего · стр. {page + 1}/{pages}\n\n" + "\n".join(lines)
    return text, _back_kb(*rows_kb)


async def _screen_lead(lid: int) -> tuple[str, InlineKeyboardMarkup]:
    async with SessionLocal() as db:
        lead = (await db.execute(select(Lead).where(Lead.id == lid))).scalar_one_or_none()
        if not lead:
            return "Лид не найден.", _back_kb()
        msgs = (
            (
                await db.execute(
                    select(LeadMessage)
                    .where(LeadMessage.lead_id == lid)
                    .order_by(LeadMessage.id.desc())
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )

    who = lead.tg_username and "@" + lead.tg_username or lead.display_name or f"lead {lead.id}"
    header = (
        f"<b>{_esc(who)}</b>\n"
        f"сообщений: {lead.message_count}"
    )
    if not msgs:
        return header + "\n\nСообщений пока нет.", _back_kb(
            [InlineKeyboardButton("‹ К лидам", callback_data="leads:0")]
        )

    dialog = "\n".join(
        f"{'🤖' if m.direction == 'out' else '👤'} {_esc(m.text[:160])}" for m in reversed(msgs)
    )
    return header + "\n\n<b>Диалог</b>\n" + dialog, _back_kb(
        [InlineKeyboardButton("‹ К лидам", callback_data="leads:0")]
    )


def _screen_shadow() -> tuple[str, InlineKeyboardMarkup]:
    cfg = anti_shadow_dict()
    preset = detect_preset()
    # Значения могут прийти из JSON в БД, поэтому приводим типы перед форматированием.
    sec = {k: float(cfg[k]) for k in cfg if k.endswith("_sec")}
    text = (
        f"<b>Анти-бан</b> · профиль: {PRESET_TITLES.get(preset, 'свой')}\n\n"
        f"лайков в час: {int(cfg['max_likes_per_hour'])}\n"
        f"лайков в сутки: {int(cfg['max_likes_per_day'])}\n"
        f"входящих в час: {int(cfg['max_incoming_per_hour'])}\n"
        f"пауза между свайпами: {sec['swipe_delay_min_sec']:.0f}–"
        f"{sec['swipe_delay_max_sec']:.0f} с\n"
        f"перерыв сессии: {sec['session_break_min_sec']:.0f}–"
        f"{sec['session_break_max_sec']:.0f} с\n"
        f"активные часы: {cfg['daily_active_hours']}\n\n"
        "Аккаунт с риском 75% и выше уходит на паузу автоматически."
    )
    buttons = [
        [
            InlineKeyboardButton(
                ("✅ " if preset == name else "") + PRESET_TITLES[name],
                callback_data=f"shadow:{name}",
            )
            for name in ("safe", "balanced", "aggressive")
        ]
    ]
    return text, _back_kb(*buttons)


async def _screen_logs() -> tuple[str, InlineKeyboardMarkup]:
    async with SessionLocal() as db:
        rows = (
            (await db.execute(select(ActivityLog).order_by(ActivityLog.id.desc()).limit(15)))
            .scalars()
            .all()
        )
    if not rows:
        return "Журнал пуст.", _back_kb()

    icon = {"error": "🔴", "critical": "🔴", "warning": "🟡"}
    lines = [
        f"{icon.get(l.level, '⚪️')} <code>{l.created_at.strftime('%H:%M')}</code>"
        f" {_esc(l.message[:130])}"
        for l in rows
    ]
    return "<b>Журнал</b>\n\n" + "\n".join(lines), _back_kb(
        [InlineKeyboardButton("🔄 Обновить", callback_data="logs")]
    )


async def _screen_campaigns() -> tuple[str, InlineKeyboardMarkup]:
    async with SessionLocal() as db:
        rows = (
            (await db.execute(select(Campaign).order_by(Campaign.id.desc()).limit(10)))
            .scalars()
            .all()
        )

    if not rows:
        return (
            "<b>Кампании</b>\n\nКампаний пока нет.\n"
            "Создайте кампанию в веб-панели или нажмите «Создать».",
            _back_kb(
                [InlineKeyboardButton("➕ Создать", callback_data="camp:new")]
            ),
        )

    lines = []
    buttons = []
    for c in rows:
        icon = "🟢" if c.is_active else "⚪️"
        ai = "🤖" if c.use_ai else "📝"
        lines.append(f"{icon} {ai} <b>{_esc(c.name)}</b>")
        buttons.append(
            [InlineKeyboardButton(f"{icon} {c.name[:28]}", callback_data=f"camp:{c.id}")]
        )

    buttons.append([InlineKeyboardButton("➕ Создать", callback_data="camp:new")])
    return "<b>Кампании</b>\n\n" + "\n".join(lines), _back_kb(*buttons)


async def _screen_campaign(cid: int) -> tuple[str, InlineKeyboardMarkup]:
    async with SessionLocal() as db:
        r = await db.execute(select(Campaign).where(Campaign.id == cid))
        c = r.scalar_one_or_none()
    if not c:
        return "Кампания не найдена.", _back_kb()

    prompt_preview = _esc((c.ai_system_prompt or "— не задан —")[:120])
    offer_preview = _esc((c.offer_text or "— не задан —")[:120])
    link_preview = _esc(c.offer_link or "— нет —")
    initial_preview = _esc((getattr(c, "initial_message", "") or "— не задано —")[:120])

    text = (
        f"<b>🎯 {_esc(c.name)}</b>\n"
        f"{'🟢 Активна' if c.is_active else '⚪️ Неактивна'}"
        f" · {'🤖 AI' if c.use_ai else '📝 Скрипт'}\n\n"
        f"<b>System prompt:</b>\n<i>{prompt_preview}</i>\n\n"
        f"<b>Оффер:</b>\n<i>{offer_preview}</i>\n\n"
        f"<b>Ссылка:</b> {link_preview}\n\n"
        f"<b>Первое сообщение:</b>\n<i>{initial_preview}</i>"
    )

    toggle_text = "⏸ Выключить" if c.is_active else "▶️ Включить"
    ai_text = "📝 Скрипт" if c.use_ai else "🤖 AI"
    buttons = [
        [
            InlineKeyboardButton(toggle_text, callback_data=f"camp:{cid}:toggle"),
            InlineKeyboardButton(ai_text, callback_data=f"camp:{cid}:ai"),
        ],
        [
            InlineKeyboardButton("✏️ Промпт", callback_data=f"camp:{cid}:edit:prompt"),
            InlineKeyboardButton("✏️ Оффер", callback_data=f"camp:{cid}:edit:offer"),
        ],
        [
            InlineKeyboardButton("🔗 Ссылка", callback_data=f"camp:{cid}:edit:link"),
            InlineKeyboardButton("💬 Первое сообщ.", callback_data=f"camp:{cid}:edit:initial"),
        ],
        [InlineKeyboardButton("‹ К кампаниям", callback_data="campaigns")],
    ]
    return text, _back_kb(*buttons)


async def _create_default_campaign() -> int:
    """Создаёт кампанию с настройками по умолчанию."""
    from app.services.llm import DEFAULT_WARMUP_PROMPT

    async with SessionLocal() as db:
        c = Campaign(
            name="Основная",
            use_ai=True,
            is_active=True,
            ai_system_prompt=DEFAULT_WARMUP_PROMPT,
            offer_text="кстати, у меня есть кое-что интересное для тебя — напиши если хочешь узнать подробнее)",
            offer_link="",
            initial_message="привет) рада что совпали 🙃",
        )
        db.add(c)
        await db.flush()
        cid = c.id
        await db.commit()
    return cid


# ─── Обработчики ввода текста для редактирования полей кампании ───


async def _handle_edit_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    uid = update.effective_user.id if update.effective_user else 0
    cid = _editing.get(uid)
    if not cid or not update.message:
        return ConversationHandler.END
    text = update.message.text or ""
    if text == "/cancel":
        await update.message.reply_text("Отменено.")
        return ConversationHandler.END
    async with SessionLocal() as db:
        r = await db.execute(select(Campaign).where(Campaign.id == cid))
        c = r.scalar_one_or_none()
        if c:
            c.ai_system_prompt = text
            await db.commit()
    screen_text, kb = await _screen_campaign(cid)
    await update.message.reply_text("✅ System prompt обновлён.\n\n" + screen_text, parse_mode="HTML", reply_markup=kb)
    return ConversationHandler.END


async def _handle_edit_offer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    uid = update.effective_user.id if update.effective_user else 0
    cid = _editing.get(uid)
    if not cid or not update.message:
        return ConversationHandler.END
    text = update.message.text or ""
    if text == "/cancel":
        await update.message.reply_text("Отменено.")
        return ConversationHandler.END
    async with SessionLocal() as db:
        r = await db.execute(select(Campaign).where(Campaign.id == cid))
        c = r.scalar_one_or_none()
        if c:
            c.offer_text = text
            await db.commit()
    screen_text, kb = await _screen_campaign(cid)
    await update.message.reply_text("✅ Текст оффера обновлён.\n\n" + screen_text, parse_mode="HTML", reply_markup=kb)
    return ConversationHandler.END


async def _handle_edit_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    uid = update.effective_user.id if update.effective_user else 0
    cid = _editing.get(uid)
    if not cid or not update.message:
        return ConversationHandler.END
    text = (update.message.text or "").strip()
    if text == "/cancel":
        await update.message.reply_text("Отменено.")
        return ConversationHandler.END
    async with SessionLocal() as db:
        r = await db.execute(select(Campaign).where(Campaign.id == cid))
        c = r.scalar_one_or_none()
        if c:
            c.offer_link = text
            await db.commit()
    screen_text, kb = await _screen_campaign(cid)
    await update.message.reply_text("✅ Ссылка обновлена.\n\n" + screen_text, parse_mode="HTML", reply_markup=kb)
    return ConversationHandler.END


async def _handle_edit_initial(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    uid = update.effective_user.id if update.effective_user else 0
    cid = _editing.get(uid)
    if not cid or not update.message:
        return ConversationHandler.END
    text = update.message.text or ""
    if text == "/cancel":
        await update.message.reply_text("Отменено.")
        return ConversationHandler.END
    async with SessionLocal() as db:
        r = await db.execute(select(Campaign).where(Campaign.id == cid))
        c = r.scalar_one_or_none()
        if c:
            c.initial_message = text
            await db.commit()
    screen_text, kb = await _screen_campaign(cid)
    await update.message.reply_text("✅ Первое сообщение обновлено.\n\n" + screen_text, parse_mode="HTML", reply_markup=kb)
    return ConversationHandler.END


# ─────────────────────────────────────────────────────── команды и колбэки


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_user or not _is_admin(update.effective_user.id):
        if update.message:
            await update.message.reply_text("Нет доступа.")
        return
    text, kb = await _screen_home()
    await _show(update, text, kb)


async def cmd_worker(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_user or not _is_admin(update.effective_user.id):
        return
    if worker.running:
        await worker.stop()
    else:
        await worker.start()
    text, kb = await _screen_home()
    await _show(update, text, kb)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not q or not update.effective_user or not _is_admin(update.effective_user.id):
        return
    data = q.data or ""
    note: str | None = None

    try:
        if data == "worker:toggle":
            if worker.running:
                await worker.stop()
                note = "Воркер остановлен"
            else:
                await worker.start()
                note = "Воркер запущен"
            screen = await _screen_home()

        elif data.startswith("acc:"):
            parts = data.split(":")
            aid = int(parts[1])
            action = parts[2] if len(parts) > 2 else ""
            if action in {"start", "pause"}:
                async with SessionLocal() as db:
                    acc = (
                        await db.execute(select(TgAccount).where(TgAccount.id == aid))
                    ).scalar_one_or_none()
                    if acc:
                        acc.status = "active" if action == "start" else "paused"
                        if action == "start":
                            acc.last_error = ""
                        await db.commit()
                        note = "Аккаунт активирован" if action == "start" else "Аккаунт на паузе"
            elif action == "register":
                async with SessionLocal() as db:
                    ok = await worker.register_account(db, aid)
                    await db.commit()
                note = "Регистрация выполнена" if ok else "Регистрация не удалась, см. журнал"
            elif action == "likes":
                async with SessionLocal() as db:
                    try:
                        result = await worker.accept_all_likes(db, aid)
                        await db.commit()
                        note = (
                            f"Принято {result['accepted']}"
                            + (f", взаимных {result['mutual']}" if result["mutual"] else "")
                        )
                        if result["accepted"] == 0:
                            note = "Входящих лайков нет"
                    except Exception as e:
                        note = f"Не удалось принять лайки: {e}"[:180]
            elif action == "ping":
                async with SessionLocal() as db:
                    try:
                        await worker.ping_online(db, aid)
                        await db.commit()
                        note = "Online ping отправлен"
                    except Exception as e:
                        note = f"Ping не удался: {e}"[:180]
            screen = await _screen_account(aid)

        elif data.startswith("lead:"):
            screen = await _screen_lead(int(data.split(":")[1]))

        elif data.startswith("leads:"):
            screen = await _screen_leads(int(data.split(":")[1]))

        elif data.startswith("shadow:"):
            name = data.split(":")[1]
            if name in PRESETS:
                async with SessionLocal() as db:
                    await persist_anti_shadow(db, dict(PRESETS[name]))
                    await db.commit()
                note = f"Профиль: {PRESET_TITLES[name]}"
            screen = _screen_shadow()

        elif data == "campaigns":
            screen = await _screen_campaigns()

        elif data == "camp:new":
            cid = await _create_default_campaign()
            note = "Кампания создана"
            screen = await _screen_campaign(cid)

        elif data.startswith("camp:"):
            parts = data.split(":")
            cid = int(parts[1])
            action = parts[2] if len(parts) > 2 else ""
            field = parts[3] if len(parts) > 3 else ""

            if action == "toggle":
                async with SessionLocal() as db:
                    r = await db.execute(select(Campaign).where(Campaign.id == cid))
                    c = r.scalar_one_or_none()
                    if c:
                        c.is_active = not c.is_active
                        await db.commit()
                        note = "Кампания " + ("включена" if c.is_active else "выключена")
            elif action == "ai":
                async with SessionLocal() as db:
                    r = await db.execute(select(Campaign).where(Campaign.id == cid))
                    c = r.scalar_one_or_none()
                    if c:
                        c.use_ai = not c.use_ai
                        await db.commit()
                        note = "Режим: " + ("AI" if c.use_ai else "скрипт")
            elif action == "edit":
                uid = update.effective_user.id
                _editing[uid] = cid
                prompts = {
                    "prompt": ("Отправьте новый <b>system prompt</b> для AI.\n\n"
                               "Это инструкция для нейросети — как вести диалог.\n"
                               "/cancel — отмена"),
                    "offer": ("Отправьте новый <b>текст оффера</b>.\n\n"
                              "Это сообщение отправится после прогрева.\n"
                              "/cancel — отмена"),
                    "link": ("Отправьте новую <b>ссылку</b> для оффера.\n\n"
                             "/cancel — отмена"),
                    "initial": ("Отправьте <b>первое сообщение</b>.\n\n"
                                "Оно отправится автоматически при взаимном лайке.\n"
                                "Пустое = бот не пишет первым.\n"
                                "/cancel — отмена"),
                }
                msg = prompts.get(field, "")
                if msg:
                    await q.answer()
                    await q.edit_message_text(msg, parse_mode="HTML")
                    # Store state in context for ConversationHandler
                    state_map = {
                        "prompt": EDIT_SYSTEM_PROMPT,
                        "offer": EDIT_OFFER_TEXT,
                        "link": EDIT_OFFER_LINK,
                        "initial": EDIT_INITIAL_MSG,
                    }
                    context.user_data["edit_state"] = state_map[field]
                    return
                screen = await _screen_campaign(cid)
            else:
                screen = await _screen_campaign(cid)

            if action != "edit":
                screen = await _screen_campaign(cid)

        elif data == "shadow":
            screen = _screen_shadow()
        elif data == "accounts":
            screen = await _screen_accounts()
        elif data == "logs":
            screen = await _screen_logs()
        else:
            screen = await _screen_home()
    except Exception:
        logger.exception("Admin bot callback failed: %s", data)
        await q.answer("Ошибка, подробности в журнале сервера", show_alert=True)
        return

    await q.answer(note or "")
    text, kb = screen
    await _show(update, text, kb)


async def _route_text_edit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Роутер текстовых сообщений — направляет в нужный обработчик редактирования."""
    state = (context.user_data or {}).get("edit_state")
    if state is None:
        return
    del context.user_data["edit_state"]
    handlers = {
        EDIT_SYSTEM_PROMPT: _handle_edit_prompt,
        EDIT_OFFER_TEXT: _handle_edit_offer,
        EDIT_OFFER_LINK: _handle_edit_link,
        EDIT_INITIAL_MSG: _handle_edit_initial,
    }
    handler = handlers.get(state)
    if handler:
        await handler(update, context)


async def start_admin_bot() -> None:
    global _app
    token = get_settings().admin_bot_token
    if not token:
        logger.info("Admin bot token not set — skipping")
        return
    if _app:
        return
    _app = Application.builder().token(token).build()
    _app.add_handler(CommandHandler(["start", "panel", "menu", "status"], cmd_start))
    _app.add_handler(CommandHandler("worker", cmd_worker))
    # Текстовые сообщения для редактирования полей кампании (до CallbackQueryHandler)
    _app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, _route_text_edit))
    _app.add_handler(CallbackQueryHandler(on_callback))
    await _app.initialize()
    await _app.start()
    await _app.updater.start_polling(drop_pending_updates=True)
    logger.info("Admin Telegram bot started")


async def stop_admin_bot() -> None:
    global _app
    if not _app:
        return
    await _app.updater.stop()
    await _app.stop()
    await _app.shutdown()
    _app = None
