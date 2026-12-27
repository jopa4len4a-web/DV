"""CharmFlow — system tray launcher.

Запускает uvicorn в фоне, показывает иконку в трее.
Консоль PowerShell закрывается сразу после старта.

Зависимости: pip install pystray Pillow
"""
from __future__ import annotations

import ctypes
import os
import signal
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

try:
    import pystray
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("Установите зависимости: pip install pystray Pillow")
    sys.exit(1)

BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR = BACKEND_DIR.parent
PORT = int(os.environ.get("CHARMFLOW_PORT", "8000"))
HOST = os.environ.get("CHARMFLOW_HOST", "0.0.0.0")

_server_proc: subprocess.Popen | None = None
_icon: pystray.Icon | None = None


def _make_icon_image() -> Image.Image:
    """Генерирует простую иконку 64x64 с буквой CF."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Фиолетовый круг
    draw.ellipse([4, 4, 60, 60], fill=(138, 43, 226))
    # Буквы
    try:
        font = ImageFont.truetype("arial.ttf", 24)
    except OSError:
        font = ImageFont.load_default()
    draw.text((12, 16), "CF", fill="white", font=font)
    return img


def _start_server() -> None:
    global _server_proc
    if _server_proc and _server_proc.poll() is None:
        return

    env = os.environ.copy()
    env.setdefault("PYTHONUNBUFFERED", "1")

    _server_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app",
         "--host", HOST, "--port", str(PORT)],
        cwd=str(BACKEND_DIR),
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _stop_server() -> None:
    global _server_proc
    if not _server_proc:
        return
    try:
        _server_proc.terminate()
        _server_proc.wait(timeout=10)
    except Exception:
        try:
            _server_proc.kill()
        except Exception:
            pass
    _server_proc = None


def _on_open_panel(icon: pystray.Icon, item: pystray.MenuItem) -> None:
    webbrowser.open(f"http://127.0.0.1:{PORT}/static/")


def _on_restart(icon: pystray.Icon, item: pystray.MenuItem) -> None:
    _stop_server()
    _start_server()
    icon.notify("CharmFlow перезапущен", "CharmFlow")


def _on_quit(icon: pystray.Icon, item: pystray.MenuItem) -> None:
    _stop_server()
    icon.stop()


def _server_status() -> str:
    if _server_proc and _server_proc.poll() is None:
        return f"Работает  :{PORT}"
    return "Остановлен"


def main() -> None:
    global _icon

    # Скрываем консольное окно (если запущено через python, а не pythonw)
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE
    except Exception:
        pass

    _start_server()

    menu = pystray.Menu(
        pystray.MenuItem(lambda _: f"CharmFlow — {_server_status()}", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Открыть панель", _on_open_panel, default=True),
        pystray.MenuItem("Перезапустить", _on_restart),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Выход", _on_quit),
    )

    _icon = pystray.Icon(
        name="CharmFlow",
        icon=_make_icon_image(),
        title="CharmFlow",
        menu=menu,
    )
    _icon.run()


if __name__ == "__main__":
    main()
