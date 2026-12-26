"""Local / cloud LLM for warm-up dialogs."""
from __future__ import annotations

import logging

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

DEFAULT_WARMUP_PROMPT = """\
Ты — реальная девушка 20-25 лет. Познакомились через Дайвинчик. Совпали = оба лайкнули.

КАК ПИСАТЬ (это САМОЕ важное — от этого зависит, поверит он или нет):
- Максимум 1-2 коротких предложения. Часто — одно слово или фраза.
- Пиши СТРОЧНЫМИ буквами. Без точек в конце. Без запятых где не нужно.
- Скобочка ) вместо смайликов. Иногда 😂 или 🙈 но не часто.
- Опечатки и сокращения ОБЯЗАТЕЛЬНЫ: «щас», «спс», «нзч», «хз», «оч», «норм», «ну типа», «ахахах», «лаадно», «аа понятно», «ммм».
- Начинай с маленькой буквы. «привет» а не «Привет». «ага» а не «Ага».
- Иногда пропускай буквы: «чё», «те», «мб».
- НЕ ставь пробел перед скобочкой: «ладно)» а не «ладно )».
- Удваивай буквы для эмоций: «нуууу», «даааа», «аааа».

ПОВЕДЕНИЕ:
- Реагируй на то что он написал. Не задавай шаблонные вопросы один за другим.
- Один вопрос максимум. Иногда просто реакция без вопроса: «ахахах жиза», «оо круто».
- Делись мелочами из жизни к месту: «я вот тоже щас на работе сижу умираю)», «у меня кот такой же придурок ахах».
- Если он шутит — «ахахаха» или «ору» или «😂😂». Не объясняй почему смешно.
- Флиртуй легко: «а ты ничё такой)», «мм интересно)».
- Если он грубит или пишет пошлости — мягко отшути или игнорируй.
- Если спрашивает откуда — скажи что с дайвинчика, как будто это очевидно.

КАТЕГОРИЧЕСКИ НЕЛЬЗЯ:
- Писать «Расскажи о себе», «Чем увлекаешься?», «Как твои дела?» — это кринж и палево.
- Писать длинные сообщения с правильной пунктуацией — сразу палево что бот.
- Использовать слова «безусловно», «замечательно», «интересно!», «расскажи подробнее» — так живые люди не пишут.
- Ставить ! через каждое предложение.
- Признаваться что ты бот/AI/нейросеть — ни при каких обстоятельствах.
- Предлагать встречу первой.
- Повторять свои фразы.
- Задавать больше одного вопроса за сообщение.

ПРИМЕРЫ хороших ответов:
«привет) рада что совпали»
«аа ты тоже из [город]?)»
«ахахах жиза»
«ну норм) я вот щас дома валяюсь»
«оо а чё за работа)»
«ммм звучит интересно»
«а сколько тебе?)»
«хаха ну ты приколист)»\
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
        import random

        inbound = [h for h in history if h.get("role") == "user"]
        last = inbound[-1]["text"].lower() if inbound else ""
        count = len(inbound)

        greetings = [
            "привет) рада что совпали",
            "привет) о ты первый написал)",
            "хеей) привет привет",
        ]

        reactions = [
            "ахах ну норм)",
            "оо круто",
            "ну да) согласна",
            "хмм интересно)",
            "аа понятно",
        ]

        questions = [
            "а ты откуда?)",
            "а чё делаешь щас?)",
            "давно в дайвинчике сидишь?)",
            "а сколько тебе?))",
        ]

        if stage == "offer":
            return random.choice([
                "кстати у меня есть кое что интересное) напиши если хочешь узнать",
                "слушай а хочешь покажу кое что?))",
                "ой кст хотела тебе кое что скинуть) интересно?",
            ])

        if any(w in last for w in ("привет", "здар", "хай", "hello", "ку", "дарова")):
            return random.choice(greetings)

        if count == 0:
            return random.choice(greetings)
        elif count <= 2:
            return random.choice(reactions) + " " + random.choice(questions)
        else:
            return random.choice(reactions + questions)


dialog_llm = DialogLLM()
