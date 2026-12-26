"""Anti-shadow-ban engine: rate limits, human-like like/skip mix, pauses."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.services import runtime_settings as rs


@dataclass
class ActionBudget:
    likes_sent_hour: int = 0
    likes_sent_day: int = 0
    swipes_hour: int = 0
    swipes_day: int = 0
    incoming_accepted_hour: int = 0
    likes_received_hour: int = 0
    hour_started: datetime = field(default_factory=datetime.utcnow)
    day_started: datetime = field(default_factory=datetime.utcnow)
    consecutive_likes: int = 0
    consecutive_skips: int = 0
    last_action_at: datetime | None = None
    session_likes: int = 0
    session_swipes: int = 0
    # Фиксируется на сессию — не перебрасывается каждый тик
    session_break_after: int = 0
    # Цель доли лайков в сессии (0.35–0.55)
    session_like_ratio: float = 0.45


class AntiShadowEngine:
    """Calculates delays, budgets and shadow risk for Daivinchik automation."""

    def __init__(self) -> None:
        self._budgets: dict[int, ActionBudget] = {}

    def budget(self, account_id: int) -> ActionBudget:
        if account_id not in self._budgets:
            self._budgets[account_id] = ActionBudget()
            self._roll_session(self._budgets[account_id])
        b = self._budgets[account_id]
        now = datetime.utcnow()
        if now - b.hour_started > timedelta(hours=1):
            b.likes_sent_hour = 0
            b.swipes_hour = 0
            b.incoming_accepted_hour = 0
            b.likes_received_hour = 0
            b.hour_started = now
        if now.date() != b.day_started.date():
            b.likes_sent_day = 0
            b.swipes_day = 0
            b.day_started = now
        return b

    def _roll_session(self, b: ActionBudget) -> None:
        b.session_break_after = random.randint(12, 22)
        b.session_like_ratio = random.uniform(0.35, 0.52)
        b.session_likes = 0
        b.session_swipes = 0
        b.consecutive_likes = 0
        b.consecutive_skips = 0

    def _cfg(self, cfg: dict | None) -> dict:
        return cfg if cfg else rs.anti_shadow_dict()

    def in_active_hours(self, cfg: dict | None = None) -> bool:
        spec = str(self._cfg(cfg).get("daily_active_hours") or "9-23").strip()
        if not spec or "-" not in spec:
            return True
        start_h, end_h = (int(x) for x in spec.split("-", 1))
        hour = datetime.now().hour
        if start_h <= end_h:
            return start_h <= hour < end_h
        return hour >= start_h or hour < end_h

    def seconds_until_active(self, cfg: dict | None = None) -> float:
        """Сколько спать до окна активности (с джиттером)."""
        if self.in_active_hours(cfg):
            return 0.0
        spec = str(self._cfg(cfg).get("daily_active_hours") or "9-23").strip()
        if not spec or "-" not in spec:
            return 300.0
        start_h, _ = (int(x) for x in spec.split("-", 1))
        now = datetime.now()
        target = now.replace(hour=start_h, minute=random.randint(0, 25), second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return max(120.0, (target - now).total_seconds() + random.uniform(0, 180))

    def can_swipe(self, account_id: int, cfg: dict | None = None) -> tuple[bool, str]:
        limits = self._cfg(cfg)
        if not self.in_active_hours(limits):
            return False, "outside_active_hours"
        b = self.budget(account_id)
        max_h = int(limits.get("max_likes_per_hour", 25))
        max_d = int(limits.get("max_likes_per_day", 120))
        if b.likes_sent_hour >= max_h:
            return False, "hourly_limit"
        if b.likes_sent_day >= max_d:
            return False, "daily_limit"
        # Свайпы тоже лимитируем — иначе бесконечный спам дизлайками
        if b.swipes_hour >= max_h * 3:
            return False, "swipe_hourly_limit"
        if b.swipes_day >= max_d * 4:
            return False, "swipe_daily_limit"
        max_in = int(limits.get("max_incoming_per_hour", 15))
        if b.likes_received_hour >= max_in * 2:
            return False, "incoming_flood"
        return True, "ok"

    def can_accept_incoming(self, account_id: int, cfg: dict | None = None) -> tuple[bool, str]:
        limits = self._cfg(cfg)
        b = self.budget(account_id)
        max_in = int(limits.get("max_incoming_per_hour", 15))
        if b.incoming_accepted_hour >= max_in:
            return False, "incoming_hourly_limit"
        if b.likes_received_hour > max_in and b.consecutive_likes > 5:
            return False, "cooldown_after_flood"
        return True, "ok"

    def should_accept_incoming(self, account_id: int, cfg: dict | None = None) -> bool:
        """Не принимать все подряд — ~78–88% accept."""
        can, _ = self.can_accept_incoming(account_id, cfg)
        if not can:
            return False
        b = self.budget(account_id)
        # После серии исходящих лайков — чуть осторожнее
        p = 0.85
        if b.consecutive_likes >= 4:
            p = 0.7
        if b.likes_received_hour > 5:
            p = min(p, 0.75)
        return random.random() < p

    def decide_like(
        self,
        account_id: int,
        filter_like: bool,
        score: float,
        *,
        cfg: dict | None = None,
    ) -> tuple[bool, str]:
        """
        Человечный микс лайк/дизлайк.
        Фильтр задаёт «можно ли», движок решает долю и рвёт серии.
        """
        b = self.budget(account_id)
        # Жёсткий отказ фильтра (спам/возраст) — всегда skip
        if score <= 0.05:
            return False, "filter_hard_skip"
        if not filter_like and score < 0.4:
            return False, "filter_skip"

        # Текущая доля лайков в сессии
        ratio_now = (b.session_likes / b.session_swipes) if b.session_swipes else 0.0
        target = b.session_like_ratio

        # Рвём серии лайков (ботоподобно жать ❤ подряд)
        if b.consecutive_likes >= random.randint(3, 5):
            return False, "break_like_streak"

        # Если лайков уже больше цели — чаще skip
        if b.session_swipes >= 4 and ratio_now > target + 0.08:
            if random.random() < 0.72:
                return False, "ratio_cool_down"

        # Фильтр сказал like — но всё равно рандомный skip (~35–50%)
        if filter_like:
            # Недобор лайков — чаще like
            boost = 0.0
            if b.session_swipes >= 3 and ratio_now < target - 0.1:
                boost = 0.2
            if b.consecutive_skips >= 4:
                boost += 0.15
            like_p = 0.55 + boost
            # Высокий score — чуть охотнее
            if score >= 0.8:
                like_p += 0.1
            like_p = min(0.78, like_p)
            if random.random() < like_p:
                return True, "like_ok"
            return False, "random_skip"

        # Фильтр не рекомендовал, но иногда «любопытный» лайк на пограничных
        if 0.4 <= score < 0.55 and random.random() < 0.12:
            return True, "curious_like"
        return False, "filter_skip"

    def swipe_delay(self, account_id: int, cfg: dict | None = None, *, liked: bool | None = None) -> float:
        limits = self._cfg(cfg)
        b = self.budget(account_id)
        lo = float(limits.get("swipe_delay_min_sec", 8.0))
        hi = float(limits.get("swipe_delay_max_sec", 45.0))
        # Логнормаль ближе к «посмотрел анкету»
        mean = (lo + hi) / 2
        base = random.gauss(mean, (hi - lo) / 4)
        base = max(lo, min(hi * 1.15, base))

        if liked is True:
            base += random.uniform(1.5, 6.0)
        elif liked is False:
            base += random.uniform(0.3, 2.5)

        max_in = int(limits.get("max_incoming_per_hour", 15))
        if b.consecutive_likes > 6:
            base += random.uniform(25, 70)
        if b.likes_received_hour > max_in // 2:
            base += random.uniform(20, 80)

        # Иногда «отвлекся» — длинная пауза
        if random.random() < 0.08:
            base += random.uniform(40, 120)
        # Реже — мини-перерыв
        if random.random() < 0.03:
            base += random.uniform(180, 420)

        return base

    def session_break_delay(self, cfg: dict | None = None) -> float:
        limits = self._cfg(cfg)
        return random.uniform(
            float(limits.get("session_break_min_sec", 120.0)),
            float(limits.get("session_break_max_sec", 420.0)),
        )

    def cooldown_delay(self, reason: str, cfg: dict | None = None) -> float:
        """Пауза когда can_swipe=False."""
        if reason == "outside_active_hours":
            return self.seconds_until_active(cfg)
        if reason in ("hourly_limit", "swipe_hourly_limit"):
            return random.uniform(180, 480)
        if reason in ("daily_limit", "swipe_daily_limit"):
            return random.uniform(900, 2400)
        if reason == "incoming_flood":
            return random.uniform(300, 900)
        return random.uniform(60, 180)

    def record_like(self, account_id: int) -> None:
        b = self.budget(account_id)
        b.likes_sent_hour += 1
        b.likes_sent_day += 1
        b.swipes_hour += 1
        b.swipes_day += 1
        b.consecutive_likes += 1
        b.consecutive_skips = 0
        b.session_likes += 1
        b.session_swipes += 1
        b.last_action_at = datetime.utcnow()

    def record_skip(self, account_id: int) -> None:
        b = self.budget(account_id)
        b.swipes_hour += 1
        b.swipes_day += 1
        b.consecutive_likes = 0
        b.consecutive_skips += 1
        b.session_swipes += 1
        b.last_action_at = datetime.utcnow()

    def record_incoming(self, account_id: int, accepted: bool) -> None:
        b = self.budget(account_id)
        b.likes_received_hour += 1
        if accepted:
            b.incoming_accepted_hour += 1
        b.last_action_at = datetime.utcnow()

    def reset_session(self, account_id: int) -> None:
        b = self.budget(account_id)
        self._roll_session(b)

    def shadow_score(
        self, account_id: int, extra_signals: list[str] | None = None, cfg: dict | None = None
    ) -> float:
        limits = self._cfg(cfg)
        b = self.budget(account_id)
        max_h = int(limits.get("max_likes_per_hour", 25))
        max_d = int(limits.get("max_likes_per_day", 120))
        max_in = int(limits.get("max_incoming_per_hour", 15))
        score = 0.0
        if b.likes_sent_hour >= max_h * 0.85:
            score += 0.25
        if b.likes_sent_day >= max_d * 0.9:
            score += 0.3
        if b.likes_received_hour >= max_in:
            score += 0.2
        if b.consecutive_likes > 8:
            score += 0.2
        if b.consecutive_likes > 12:
            score += 0.15
        if not self.in_active_hours(limits):
            score += 0.05
        for sig in extra_signals or []:
            if sig in ("captcha", "rate_limit", "empty_feed"):
                score += 0.35
        return min(1.0, score)

    def should_pause_account(
        self, account_id: int, extra_signals: list[str] | None = None, cfg: dict | None = None
    ) -> bool:
        return self.shadow_score(account_id, extra_signals, cfg) >= 0.75

    def needs_session_break(self, account_id: int) -> bool:
        b = self.budget(account_id)
        if b.session_break_after <= 0:
            self._roll_session(b)
        return b.session_swipes >= b.session_break_after


anti_shadow = AntiShadowEngine()
