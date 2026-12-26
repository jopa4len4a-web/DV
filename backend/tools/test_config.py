"""Проверка, что настройки читаются из .env и совпадают с ожиданиями кода."""

from __future__ import annotations

import sys

from app.config import ROOT, get_settings, resolve_session_path
from app.services.daivinchik_client import DaivinchikClient
from tools._console import setup as setup_console

setup_console()


def main() -> int:
    s = get_settings()
    problems: list[str] = []

    print(f"app_name              = {s.app_name}")
    print(f"root                  = {ROOT}")
    print(f"session example       = {resolve_session_path('sessions/acc1')}")
    print(f"daivinchik_bot        = {s.daivinchik_bot}")
    print(f"telegram_api_id       = {s.telegram_api_id or '<не задан>'}")
    print(f"telegram_api_hash     = {'задан' if s.telegram_api_hash else '<не задан>'}")
    print(f"admin_bot_token       = {'задан' if s.admin_bot_token else '<не задан>'}")
    print(f"admin_ids             = {s.admin_ids or '<пусто>'}")
    print(f"llm_enabled           = {s.llm_enabled}")
    print(f"llm_base_url          = {s.llm_base_url}")
    print(f"openai_api_key        = {'задан' if s.openai_api_key else '<не задан, это норма>'}")
    print(f"active_hours          = {s.daily_active_hours}")

    if not s.daivinchik_bot:
        problems.append("daivinchik_bot пустой")
    if not s.telegram_api_id or not s.telegram_api_hash:
        problems.append("TELEGRAM_API_ID / TELEGRAM_API_HASH не заданы — Telethon не подключится")

    resolved = resolve_session_path("sessions/acc1")
    if resolved.parent != (ROOT / "sessions").resolve():
        problems.append(f"session path резолвится не в ROOT/sessions: {resolved}")
    if resolved.name != "acc1":
        problems.append(f"имя сессии должно быть acc1, а не {resolved.name}")

    client = DaivinchikClient("sessions/_configcheck")
    print(f"client.bot            = {client.bot}")
    if client.bot != s.daivinchik_bot.lstrip("@"):
        problems.append(f"client.bot={client.bot!r} != settings={s.daivinchik_bot!r}")

    lo, _, hi = s.daily_active_hours.partition("-")
    try:
        if not 0 <= int(lo) <= int(hi) <= 24:
            problems.append(f"некорректные активные часы: {s.daily_active_hours}")
    except ValueError:
        problems.append(f"активные часы должны быть в формате 9-23, а не {s.daily_active_hours!r}")

    if s.swipe_delay_min_sec > s.swipe_delay_max_sec:
        problems.append("swipe_delay_min_sec > swipe_delay_max_sec")
    if s.session_break_min_sec > s.session_break_max_sec:
        problems.append("session_break_min_sec > session_break_max_sec")

    print()
    if problems:
        for p in problems:
            print(f"ОШИБКА: {p}")
        return 1
    print("Конфигурация в порядке.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
