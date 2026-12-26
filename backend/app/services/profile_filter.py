"""Smart profile filtering before swipe decisions."""
from __future__ import annotations

from app.db.models import FilterRule
from app.services.bot_parser import ParsedProfile, parse_profile_card

__all__ = ["ParsedProfile", "parse_profile_card", "ProfileFilter"]


class ProfileFilter:
    def __init__(self, rule: FilterRule | None = None) -> None:
        self.rule = rule

    def score(self, profile: ParsedProfile) -> tuple[float, str]:
        if not self.rule:
            return 0.7, "no_rule_default"

        r = self.rule
        score = 1.0
        reasons: list[str] = []

        if profile.age:
            if profile.age < r.min_age:
                return 0.0, f"age_too_young:{profile.age}"
            if profile.age > r.max_age:
                return 0.0, f"age_too_old:{profile.age}"
        else:
            score -= 0.15
            reasons.append("age_unknown")

        if r.cities and profile.city:
            cities_lower = [c.lower() for c in r.cities]
            if profile.city.lower() not in cities_lower:
                return 0.0, f"city_mismatch:{profile.city}"

        if r.require_photo and not profile.has_photo:
            score -= 0.4
            reasons.append("no_photo")

        text_lower = profile.raw_text.lower()
        for kw in r.skip_keywords or []:
            if kw.lower() in text_lower:
                return 0.0, f"keyword:{kw}"

        spam_markers = ("реклама", "заработок", "крипто", "инвест", "mlm", "бот", "казино")
        for m in spam_markers:
            if m in text_lower:
                score -= 0.5
                reasons.append(f"spam:{m}")

        reason = reasons[0] if reasons else "passed"
        return max(0.0, min(1.0, score)), reason

    def should_like(self, profile: ParsedProfile) -> tuple[bool, float, str]:
        score, reason = self.score(profile)
        return score >= 0.55, score, reason
