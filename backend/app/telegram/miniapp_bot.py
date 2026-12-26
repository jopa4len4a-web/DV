"""Простой бот: /start → сообщение + inline-кнопка Mini App панели."""
from __future__ import annotations

import logging
import os
import sys

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp, Update, WebAppInfo
from telegram.error import BadRequest
from telegram.ext import Application, CommandHandler, ContextTypes

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("miniapp_bot")

PANEL_URL = os.environ.get("WEB_PANEL_URL", "https://daivinchik.arix.vu").rstrip("/")
EMOJI_ID = os.environ.get("PANEL_EMOJI_ID", "5911484439505936397")
# fallback unicode, если клиент не рисует custom emoji
EMOJI_FALLBACK = "✨"


def _start_text() -> str:
    e = f'<tg-emoji emoji-id="{EMOJI_ID}">{EMOJI_FALLBACK}</tg-emoji>'
    return (
        f"{e} <b>CharmFlow</b>\n\n"
        f"{e} Откройте панель управления прямо в Telegram — нажмите кнопку ниже."
    )


def _keyboard(with_icon: bool = True) -> InlineKeyboardMarkup:
    kwargs: dict = {
        "text": "Открыть панель",
        "web_app": WebAppInfo(url=PANEL_URL),
    }
    if with_icon:
        # Bot API: premium/custom emoji слева от текста кнопки
        kwargs["api_kwargs"] = {"icon_custom_emoji_id": EMOJI_ID}
    return InlineKeyboardMarkup([[InlineKeyboardButton(**kwargs)]])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    try:
        await update.message.reply_text(
            _start_text(),
            parse_mode="HTML",
            reply_markup=_keyboard(with_icon=True),
        )
    except BadRequest as e:
        logger.warning("start with icon failed (%s), retry without icon", e)
        await update.message.reply_text(
            _start_text(),
            parse_mode="HTML",
            reply_markup=_keyboard(with_icon=False),
        )


async def post_init(app: Application) -> None:
    try:
        await app.bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text="Панель",
                web_app=WebAppInfo(url=PANEL_URL),
            )
        )
        logger.info("Menu button set → %s", PANEL_URL)
    except Exception:
        logger.exception("Failed to set menu button")


def main() -> None:
    token = os.environ.get("PANEL_BOT_TOKEN") or os.environ.get("ADMIN_BOT_TOKEN") or ""
    if not token:
        logger.error("PANEL_BOT_TOKEN is empty")
        sys.exit(1)

    app = (
        Application.builder()
        .token(token)
        .post_init(post_init)
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    logger.info("Mini App bot starting, panel=%s emoji=%s", PANEL_URL, EMOJI_ID)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
