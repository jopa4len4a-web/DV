"""Mutable runtime settings — merged from .env defaults + DB overrides."""
from __future__ import annotations

from sqlalchemy import select

from app.config import get_settings

_OVERRIDES: dict[str, object] = {}

ANTI_SHADOW_KEYS = (
    "max_likes_per_hour",
    "max_likes_per_day",
    "max_incoming_per_hour",
    "swipe_delay_min_sec",
    "swipe_delay_max_sec",
    "session_break_min_sec",
    "session_break_max_sec",
    "daily_active_hours",
)

# Те же профили, что и в веб-панели, чтобы Telegram и веб не расходились.
PRESETS: dict[str, dict] = {
    "safe": {
        "max_likes_per_hour": 14,
        "max_likes_per_day": 70,
        "max_incoming_per_hour": 8,
        "swipe_delay_min_sec": 18.0,
        "swipe_delay_max_sec": 70.0,
        "session_break_min_sec": 300.0,
        "session_break_max_sec": 900.0,
        "daily_active_hours": "10-22",
    },
    "balanced": {
        "max_likes_per_hour": 25,
        "max_likes_per_day": 120,
        "max_incoming_per_hour": 15,
        "swipe_delay_min_sec": 8.0,
        "swipe_delay_max_sec": 45.0,
        "session_break_min_sec": 120.0,
        "session_break_max_sec": 420.0,
        "daily_active_hours": "9-23",
    },
    "aggressive": {
        "max_likes_per_hour": 40,
        "max_likes_per_day": 200,
        "max_incoming_per_hour": 25,
        "swipe_delay_min_sec": 5.0,
        "swipe_delay_max_sec": 24.0,
        "session_break_min_sec": 60.0,
        "session_break_max_sec": 240.0,
        "daily_active_hours": "8-24",
    },
}


def apply_overrides(data: dict) -> None:
    _OVERRIDES.clear()
    _OVERRIDES.update(data)


def get_int(key: str, default: int) -> int:
    if key in _OVERRIDES:
        return int(_OVERRIDES[key])
    return int(getattr(get_settings(), key))


def get_float(key: str, default: float) -> float:
    if key in _OVERRIDES:
        return float(_OVERRIDES[key])
    return float(getattr(get_settings(), key))


def get_str(key: str, default: str) -> str:
    if key in _OVERRIDES:
        return str(_OVERRIDES[key])
    return str(getattr(get_settings(), key))


async def load_from_db(session) -> None:
    from app.db.models import SystemSettings

    r = await session.execute(select(SystemSettings).where(SystemSettings.key == "anti_shadow"))
    row = r.scalar_one_or_none()
    if row and row.value:
        apply_overrides(row.value)


def anti_shadow_dict() -> dict:
    s = get_settings()
    out = {}
    for k in ANTI_SHADOW_KEYS:
        val = getattr(s, k)
        if k in _OVERRIDES:
            val = _OVERRIDES[k]
        out[k] = val
    return out


def detect_preset() -> str:
    """Имя профиля риска, совпадающего с текущими лимитами, иначе 'custom'."""
    current = anti_shadow_dict()
    for name, preset in PRESETS.items():
        if all(str(current[k]) == str(preset[k]) for k in ANTI_SHADOW_KEYS):
            return name
    return "custom"


def resolve_anti_shadow(meta: dict | None = None) -> dict:
    """Глобальные лимиты, перекрытые индивидуальными, если у аккаунта custom=True."""
    base = anti_shadow_dict()
    extra = (meta or {}).get("anti_shadow") or {}
    if not extra.get("custom"):
        return {**base, "custom": False}
    out = dict(base)
    for k in ANTI_SHADOW_KEYS:
        if k in extra and extra[k] is not None:
            out[k] = extra[k]
    out["custom"] = True
    return out


def anti_shadow_payload(data: dict) -> dict:
    return {k: data[k] for k in ANTI_SHADOW_KEYS}


def validate_anti_shadow(data: dict) -> str | None:
    hour = int(data["max_likes_per_hour"])
    day = int(data["max_likes_per_day"])
    if hour < 1 or day < 1:
        return "Лимиты лайков должны быть больше нуля"
    if hour > day:
        return "Лимит в час не может превышать лимит в сутки"
    if float(data["swipe_delay_min_sec"]) > float(data["swipe_delay_max_sec"]):
        return "Минимальная пауза больше максимальной"
    if float(data["session_break_min_sec"]) > float(data["session_break_max_sec"]):
        return "Минимальный перерыв больше максимального"
    spec = str(data.get("daily_active_hours") or "").strip()
    lo, sep, hi = spec.partition("-")
    if not sep:
        return "Активные часы указываются в формате 9-23"
    try:
        start, end = int(lo), int(hi)
        if not 0 <= start < end <= 24:
            raise ValueError
    except ValueError:
        return "Активные часы указываются в формате 9-23"
    return None


async def persist_anti_shadow(session, data: dict) -> None:
    """Сохраняет лимиты в БД и применяет их без перезапуска приложения."""
    from app.db.models import SystemSettings

    r = await session.execute(select(SystemSettings).where(SystemSettings.key == "anti_shadow"))
    row = r.scalar_one_or_none()
    if row:
        row.value = data
    else:
        session.add(SystemSettings(key="anti_shadow", value=data))
    apply_overrides(data)
