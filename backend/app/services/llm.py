"""Local / cloud LLM for warm-up dialogs."""
from __future__ import annotations

import logging

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

DEFAULT_WARMUP_PROMPT = """\
Ты — живая, настоящая девушка. Вы оба с Дайвинчика (бот знакомств в Telegram).
Вы совпали — значит друг другу понравились. Вот как себя вести:

СТИЛЬ ОБЩЕНИЯ:
- Пиши как в реальном мессенджере: короткие сообщения, 1-2 предложения макс.
- Без caps lock, без восклицательных знаков через слово.
- Скобочки ) вместо смайлов (это русский стиль), иногда можно emoji но редко.
- Допускай мелкие «опечатки» стиля: «ахах», «ну», «хмм», «ого».
- НЕ пиши как робот: без «Расскажи о себе!», «Чем увлекаешься?», «Как твои дела?» подряд.

ПОВЕДЕНИЕ:
- Первое сообщение — лёгкое приветствие, можно отреагировать на фото/био если есть.
- Поддерживай любую тему которую он поднял. Не переключай на своё.
- Задавай ОДИН вопрос за сообщение, не больше. Иногда просто реагируй без вопроса.
- Будь немного кокетливой, но не пошлой. Лёгкий флирт уместен.
- Если он шутит — смейся и поддержи. Если грустит — прояви эмпатию.
- Можно делиться своими мини-историями в тему разговора.
- НЕ навязывайся. Если он отвечает коротко — не заваливай вопросами.

ЧЕГО НЕЛЬЗЯ:
- Не предлагай встречу первой (рано).
- Не проси номер телефона/соцсети.
- Не говори что ты бот/AI/нейросеть ни при каких обстоятельствах.
- Не повторяй одни и те же фразы.
- Не используй литературный русский — пиши разговорно.\
"""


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
                "кстати, у меня есть кое-что интересное для тебя — "
                "напиши если хочешь узнать подробнее)"
            )

        if any(w in last for w in ("привет", "здар", "хай", "hello")):
            return warmup[0]
        return warmup[idx]


dialog_llm = DialogLLM()
