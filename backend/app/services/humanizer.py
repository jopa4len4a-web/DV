"""Human-like delays for Telegram messaging."""
from __future__ import annotations

import asyncio
import random

from app.config import get_settings


async def human_delay(min_sec: float | None = None, max_sec: float | None = None) -> None:
    s = get_settings()
    lo = min_sec if min_sec is not None else s.reply_delay_min_sec
    hi = max_sec if max_sec is not None else s.reply_delay_max_sec
    await asyncio.sleep(random.uniform(lo, hi))


async def typing_delay(text: str) -> None:
    s = get_settings()
    chars = len(text or "")
    sec = chars / max(s.typing_chars_per_second, 1.0)
    sec = max(1.5, min(sec, 25.0))
    sec += random.uniform(0.5, 2.5)
    await asyncio.sleep(sec)


def jitter(base: float, pct: float = 0.2) -> float:
    delta = base * pct
    return base + random.uniform(-delta, delta)
