from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_PROJECT_DIR = Path(__file__).resolve().parents[2]


def _detect_root() -> Path:
    """Локально корень — папка daivinchik (рядом frontend и .env).
    В Docker образ копирует только backend в /app — тогда корень /app."""
    if (_PROJECT_DIR / "frontend").is_dir() or (_PROJECT_DIR / ".env").is_file():
        return _PROJECT_DIR
    return _BACKEND_DIR


ROOT = _detect_root()
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)
(ROOT / "uploads").mkdir(exist_ok=True)
(ROOT / "sessions").mkdir(exist_ok=True)


def resolve_session_path(session_path: str) -> Path:
    """sessions/acc1, acc1 или абсолютный путь → файл без суффикса .session.
    Telethon сам дописывает .session. Ищем в ROOT/sessions, не в cwd процесса."""
    raw = Path(session_path.strip() or "account")
    if raw.suffix == ".session":
        raw = raw.with_suffix("")
    if raw.is_absolute():
        return raw
    return (ROOT / "sessions" / raw.name).resolve()


def resolve_session_dir(session_path: str) -> Path:
    """Возвращает путь к папке сессии TDLib.
    TDLib хранит сессию в директории, а не в .session файле."""
    raw = Path(session_path.strip() or "account")
    if raw.suffix == ".session":
        raw = raw.with_suffix("")
    if raw.is_absolute():
        d = raw
    else:
        d = (ROOT / "sessions" / raw.name).resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_DIR / ".env") if (_BACKEND_DIR / ".env").exists() else str(ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CharmFlow"
    debug: bool = False
    api_secret_key: str = "dev-secret-change-me"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    log_level: str = "INFO"

    database_url: str = f"sqlite+aiosqlite:///{(DATA_DIR / 'charmflow.db').as_posix()}"

    # Telegram user accounts (TDLib) — work with Daivinchik bot
    telegram_api_id: int = 0
    telegram_api_hash: str = ""

    # Admin control bot (python-telegram-bot)
    admin_bot_token: str = ""
    admin_telegram_ids: str = ""  # comma-separated
    web_panel_url: str = "http://localhost:3000"

    # Daivinchik bot username. DAVINCHIK_BOT is kept as an alias for older .env files.
    daivinchik_bot: str = Field(
        default="leomatchbot",
        validation_alias=AliasChoices("DAIVINCHIK_BOT", "DAVINCHIK_BOT"),
    )

    # Local LLM (Ollama / OpenAI-compatible)
    llm_enabled: bool = True
    llm_base_url: str = "http://127.0.0.1:11434/v1"
    llm_model: str = "llama3.2"
    llm_api_key: str = "ollama"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    # Anti-shadow defaults
    max_likes_per_hour: int = 25
    max_likes_per_day: int = 120
    max_incoming_per_hour: int = 15
    swipe_delay_min_sec: float = 8.0
    swipe_delay_max_sec: float = 45.0
    session_break_min_sec: float = 120.0
    session_break_max_sec: float = 420.0
    daily_active_hours: str = "9-23"

    # Warm-up dialog — через сколько часов после первого контакта отправлять оффер
    offer_delay_hours: float = 24.0
    reply_delay_min_sec: float = 15.0
    reply_delay_max_sec: float = 90.0
    typing_chars_per_second: float = 12.0

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def admin_ids(self) -> list[int]:
        return [int(x.strip()) for x in self.admin_telegram_ids.split(",") if x.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
