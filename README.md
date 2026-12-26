# CharmFlow — автоматизация Daivinchik

Полная система для `@leomatchbot`: регистрация анкет, умные лайки, приём симпатий, AI-прогрев диалога и конверсия в оффер.

## Возможности

| Модуль | Описание |
|--------|----------|
| **Веб-панель** | Dashboard, аккаунты, анкеты, кампании, фильтры, лиды, анти-бан, журнал |
| **Telegram-панель** | Полное управление в боте: кампании, воркер, аккаунты, лиды, профили риска, журнал |
| **Кампании** | Настраиваемые system prompt, первое сообщение, текст оффера и ссылка |
| **TDLib (aiotdlib)** | Работа от user-аккаунта через TDLib-сессии |
| **AI-прогрев** | Естественные диалоги через OpenAI / Ollama / любой совместимый API |
| **Анти-бан** | Лимиты, случайные паузы, shadow score, детекция captcha/rate_limit |
| **Фильтр анкет** | Возраст, город, стоп-слова, антиспам |
| **Воронка** | Матч → первое сообщение → прогрев → оффер → конверсия |
| **Live-обновления** | WebSocket + REST фолбэк |

## Быстрый старт

```powershell
# 1. Настройка
copy .env.example .env
# Заполните TELEGRAM_API_ID, TELEGRAM_API_HASH с https://my.telegram.org

# 2. Backend
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000

# 3. Frontend (новое окно)
cd frontend
npm install
npm run dev
```

Или одной командой: `.\start.ps1`

Откройте **http://localhost:3000**

## Telegram session

```powershell
cd backend
python -m tools.create_session --phone +79001234567 --name acc1
```

Путь сессии: `sessions/acc1` → добавьте в панели **Аккаунты**.

## Telegram-панель

1. Создайте бота через @BotFather
2. В `.env`: `ADMIN_BOT_TOKEN=...` и `ADMIN_TELEGRAM_IDS=ваш_id`
3. Напишите боту `/start`

**Доступные функции:**
- 🎯 **Кампании** — настройка system prompt, первого сообщения, текста оффера и ссылки
- ⚙️ **Воркер** — запуск/остановка автоматизации
- 👥 **Аккаунты** — статус и управление
- 💬 **Лиды** — просмотр диалогов
- 🛡️ **Анти-бан** — переключение профилей риска
- 📋 **Журнал** — последние события

## Workflow

1. **Анкеты** — шаблон (имя, возраст, город, фото)
2. **Аккаунты** — TDLib session + привязка шаблона
3. **Регистрация** — кнопка «Регистрация» создаёт анкету в Дайвинчике
4. **Кампании** — system prompt для AI, первое сообщение при мэтче, текст оффера + ссылка
5. **Фильтры** — какие профили лайкать
6. **Start Worker** — автоматизация:
   - При мэтче → отправка первого сообщения
   - Входящие DM → AI-прогрев → оффер
   - Приём входящих лайков
   - Лайки отфильтрованных анкет с паузами

## Анти-бан

- Жёсткие лимиты лайков в час / день
- Случайные паузы 8–45 сек между свайпами
- Перерыв 2–7 мин каждые 15–28 лайков
- Ограничение приёма входящих при потоке симпатий
- Shadow score 75%+ → автопауза
- Детекция captcha / rate_limit / shadow
- Три профиля риска: осторожный, баланс, быстрый

## Local AI (Ollama)

```bash
ollama pull llama3.2
ollama serve
```

`.env`:
```
LLM_ENABLED=true
LLM_BASE_URL=http://127.0.0.1:11434/v1
LLM_MODEL=llama3.2
```

## API

- `GET /health` — статус
- `GET /api/stats` — dashboard
- `GET /api/stats/series` — активность по часам
- `WS /api/ws` — live stats
- `POST /api/worker/start|stop`
- CRUD: `/api/campaigns`, `/api/accounts`, `/api/filters`, `/api/leads`

## Docker

```bash
docker compose up --build
```

## Структура

```
backend/app/
├── services/
│   ├── daivinchik_client.py  # TDLib ↔ @leomatchbot
│   ├── bot_parser.py         # Парсинг сообщений бота
│   ├── anti_shadow.py        # Защита от теневого бана
│   ├── profile_filter.py     # Фильтр анкет
│   ├── lead_handler.py       # Первое сообщение + прогрев + оффер
│   ├── llm.py                # AI-диалоги (OpenAI / Ollama / совместимый)
│   ├── runtime_settings.py   # Лимиты: .env + переопределения из БД
│   └── worker.py             # Движок автоматизации
├── telegram/admin_bot.py     # Панель управления в Telegram
├── db/models.py              # SQLAlchemy модели
├── models/schemas.py         # Pydantic схемы
└── api/router.py             # REST API
frontend/                     # Next.js панель
```

## Безопасность

`.env`, папка `sessions/` и база `data/` содержат доступы к Telegram-аккаунтам
и добавлены в `.gitignore`. Не коммитьте их и не передавайте третьим лицам.
