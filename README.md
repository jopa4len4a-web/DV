# CharmFlow — автоматизация Leonardo Daivinchik

Полная система для `@leomatchbot`: регистрация анкет, умные лайки, приём симпатий, прогрев диалога и конверсия в оффер.

## Возможности

| Модуль | Описание |
|--------|----------|
| **Веб-панель** | Обзор, аккаунты, анкеты, офферы, фильтры, лиды, анти-бан, журнал |
| **Telegram-панель** | Полное управление в боте: воркер, аккаунты, лиды с диалогами, офферы, профили риска, журнал |
| **Telethon** | Работа от user-аккаунта по файлу сессии |
| **Анти-бан** | Лимиты, случайные паузы, shadow score, детекция captcha/rate_limit |
| **Фильтр анкет** | Возраст, город, стоп-слова, антиспам |
| **Воронка лидов** | Матч → прогрев → оффер → конверсия |
| **Локальный ИИ** | Ollama или любой OpenAI-совместимый сервер |
| **Live-обновления** | Панель получает снимки состояния по WebSocket, с фолбэком на REST |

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

## Telegram-панель (опционально)

1. Создайте бота через @BotFather
2. В `.env`: `ADMIN_BOT_TOKEN=...` и `ADMIN_TELEGRAM_IDS=ваш_id`
3. Напишите боту `/start`

Команды: `/start`, `/panel`, `/menu`, `/status` — главный экран, `/worker` — запуск и остановка.
Из бота доступны те же действия, что и в вебе: старт/пауза и регистрация аккаунтов, просмотр
диалогов лидов, включение офферов, переключение профиля риска, журнал событий.

## Workflow

1. **Анкеты** — шаблон (имя, возраст, город, фото)
2. **Аккаунты** — Telethon session + привязка шаблона
3. **Регистрация** — кнопка «Регистрация» создаёт анкету в Дайвинчике
4. **Фильтры** — какие профили лайкать
5. **Офферы** — текст прогрева + реф-ссылка + AI prompt
6. **Start Worker** — автоматизация:
   - Принимает входящие DMs → прогрев → оффер
   - Принимает входящие лайки
   - Лайкает отфильтрованные анкеты с паузами

## Алгоритм защиты от теневого бана

- `MAX_LIKES_PER_HOUR` / `MAX_LIKES_PER_DAY` — жёсткие лимиты
- Случайные паузы 8–45 сек между свайпами
- Перерыв 2–7 мин каждые 15–28 лайков
- Ограничение приёма входящих при потоке симпатий
- Shadow score 75% и выше — автопауза аккаунта
- Детекция сигналов бота: captcha, rate_limit, shadow
- Активные часы: вне окна воркер не свайпает

Три готовых профиля риска (осторожный, баланс, быстрый) переключаются одной кнопкой
в разделе «Анти-бан» и в Telegram-боте. Значения хранятся в БД и применяются
без перезапуска бэкенда.

## Проверка

```powershell
cd backend
python -m tools.test_config   # настройки и .env
python -m tools.test_parser   # разбор сообщений Дайвинчика
python -m tools.test_leads    # дедупликация лидов
python -m tools.test_api      # API, валидация, воркер, WebSocket
```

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
- `POST /api/uploads/photo` — загрузка фото для анкет

## Docker

```bash
docker compose up --build
```

## Структура

```
daivinchik/
├── backend/app/
│   ├── services/
│   │   ├── daivinchik_client.py  # Telethon ↔ @leomatchbot
│   │   ├── bot_parser.py         # Парсинг сообщений бота
│   │   ├── anti_shadow.py        # Защита от теневого бана
│   │   ├── profile_filter.py     # Фильтр анкет
│   │   ├── lead_handler.py       # Прогрев + оффер
│   │   ├── llm.py                # Локальный или облачный ИИ
│   │   ├── runtime_settings.py   # Лимиты: .env + переопределения из БД
│   │   └── worker.py             # Движок автоматизации
│   ├── telegram/admin_bot.py     # Панель управления в Telegram
│   └── api/router.py
└── frontend/                     # Next.js панель: графит + розовый акцент
```

## Безопасность

`.env`, папка `sessions/` и база `data/` содержат доступы к Telegram-аккаунтам
и добавлены в `.gitignore`. Не коммитьте их и не передавайте третьим лицам.
