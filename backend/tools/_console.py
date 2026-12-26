"""Единый вывод для утилит: кириллица в консоли Windows без UnicodeEncodeError."""
from __future__ import annotations

import sys


def setup() -> None:
    """Переводит stdout/stderr в UTF-8. На cp1251-консоли иначе падает print()."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
