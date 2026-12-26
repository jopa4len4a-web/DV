"""Local / cloud LLM for warm-up dialogs."""
from __future__ import annotations

import logging

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

DEFAULT_WARMUP_PROMPT = """Ты девушка, которая познакомилась через Дайвинчик.
Пиши коротко, естественно, по-русски, без официоза.
Сначала поддержи лёгкий small talk (1-3 сообщения), не предлагай ничего сразу.
Не используй шаблонные фразы вроде «как дела?» подряд.
Максимум 2 предложения в ответе."""


class DialogLLM:
    def __init__(self) -> None:
        self.settings = get_settings()

    async def generate_reply(
        self,
        history: list[dict[str, str]],
        system_prompt: str = "",
        stage: str = "warmup",
    ) -> str:
        if not self.settings.llm_enabled:
            return self._fallback(history, stage)

        prompt = system_prompt or DEFAULT_WARMUP_PROMPT
        messages = [{"role": "system", "content": prompt}]
        for h in history[-12:]:
            messages.append({"role": h["role"], "content": h["text"]})

        if self.settings.openai_api_key:
            text = await self._openai(messages)
            if text:
                return text

        if self.settings.llm_base_url:
            text = await self._compatible(messages)
            if text:
                return text

        return self._fallback(history, stage)

    async def _compatible(self, messages: list[dict]) -> str:
        s = self.settings
        url = f"{s.llm_base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": s.llm_model,
            "messages": messages,
            "temperature": 0.85,
            "max_tokens": 180,
        }
        headers = {"Authorization": f"Bearer {s.llm_api_key}"}
        try:
            async with httpx.AsyncClient(timeout=45) as client:
                r = await client.post(url, json=payload, headers=headers)
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:
            logger.warning("LLM compatible error: %s", e)
            return ""

    async def _openai(self, messages: list[dict]) -> str:
        s = self.settings
        try:
            async with httpx.AsyncClient(timeout=45) as client:
                r = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {s.openai_api_key}"},
                    json={
                        "model": s.openai_model,
                        "messages": messages,
                        "temperature": 0.85,
                        "max_tokens": 180,
                    },
                )
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:
            logger.warning("OpenAI error: %s", e)
            return ""

    def _fallback(self, history: list[dict], stage: str) -> str:
        inbound = [h for h in history if h.get("role") == "user"]
        last = inbound[-1]["text"].lower() if inbound else ""

        warmup = [
            "привет) рада что написал",
            "ага, тоже из дайвинчика) как день проходит?",
            "интересно) а чем занимаешься?",
            "понятно) давно там сидишь?",
        ]
        idx = min(len(inbound), len(warmup) - 1)

        if stage == "offer":
            return (
                "слушай, я тут не за знакомствами если честно — "
                "есть классная карта банка, могу скинуть рефку, там бонус нормальный"
            )

        if any(w in last for w in ("привет", "здар", "хай", "hello")):
            return warmup[0]
        return warmup[idx]


dialog_llm = DialogLLM()
