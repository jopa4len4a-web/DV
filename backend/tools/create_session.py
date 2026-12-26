"""Создание TDLib-сессии для аккаунта Telegram.

  python -m tools.create_session --phone +79001234567 --name acc1

Первый запуск запросит код из Telegram. Директория появится в sessions/acc1
в корне проекта — тот же путь, который указывает панель.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools._console import setup as setup_console

setup_console()

from app.config import ROOT, get_settings, resolve_session_dir
from app.services.tdlib_adapter import TdlibSession


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phone", required=True)
    parser.add_argument("--name", default="acc1")
    args = parser.parse_args()

    s = get_settings()
    if not s.telegram_api_id or not s.telegram_api_hash:
        print("Заполните TELEGRAM_API_ID и TELEGRAM_API_HASH в .env")
        sys.exit(1)

    session_dir = resolve_session_dir(args.name)

    client = TdlibSession(s.telegram_api_id, s.telegram_api_hash, str(session_dir))
    await client.connect()
    if not await client.is_user_authorized():
        await client.send_code_request(args.phone)
        code = input("Код из Telegram: ")
        await client.sign_in(code=code)
    me = await client.get_me()
    print(f"Готово: {me.first_name} (@{me.username})")
    print(f"Директория сессии: {session_dir}")
    print(f"В панели укажите путь: sessions/{session_dir.name}")
    print(f"Корень проекта: {ROOT}")
    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
