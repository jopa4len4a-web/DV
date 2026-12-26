from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.router import router
from app.config import ROOT, get_settings
from app.database import Base, engine
from app.db import models  # noqa: F401
from app.db.models import Campaign, FilterRule, ProfileTemplate
from app.services.scheduler import scheduler
from app.telegram.admin_bot import start_admin_bot, stop_admin_bot

logging.basicConfig(level=get_settings().log_level)
logger = logging.getLogger(__name__)


async def seed_defaults() -> None:
    from sqlalchemy import select
    from app.database import SessionLocal

    async with SessionLocal() as db:
        fr = await db.execute(select(FilterRule).limit(1))
        if not fr.scalar_one_or_none():
            db.add(
                FilterRule(
                    name="Базовый фильтр",
                    min_age=20,
                    max_age=32,
                    skip_keywords=["реклама", "заработок", "крипто"],
                )
            )
        cr = await db.execute(select(Campaign).limit(1))
        if not cr.scalar_one_or_none():
            db.add(
                Campaign(
                    name="Банковский оффер",
                    offer_text=(
                        "Привет! Я тут не за знакомствами, если честно 😅 "
                        "Есть классная дебетовая карта с кэшбэком — могу скинуть рефку, "
                        "там бонус за оформление."
                    ),
                    offer_link="",
                    warmup_script=[
                        "привет) рада что написал",
                        "ага, тоже из дайвинчика) как день?",
                        "интересно) давно там сидишь?",
                    ],
                    use_ai=True,
                    ai_system_prompt=(
                        "Ты девушка из Дайвинчика. Короткие естественные ответы. "
                        "Сначала small talk, без навязчивости."
                    ),
                )
            )
        tr = await db.execute(select(ProfileTemplate).limit(1))
        if not tr.scalar_one_or_none():
            db.add(
                ProfileTemplate(
                    name="Аня",
                    age=23,
                    city="Москва",
                    bio="Люблю путешествия и хороший кофе ☕",
                    gender="female",
                    looking_for="male",
                )
            )
        await db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await seed_defaults()
    from app.database import SessionLocal
    from app.services.runtime_settings import load_from_db

    async with SessionLocal() as db:
        await load_from_db(db)
    await scheduler.start()
    await start_admin_bot()
    logger.info("CharmFlow backend ready")
    yield
    await stop_admin_bot()
    await scheduler.stop()
    from app.services.session_manager import session_manager

    await session_manager.release_all()
    await engine.dispose()


app = FastAPI(title="CharmFlow API", version="1.0.0", lifespan=lifespan)
settings = get_settings()

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
app.mount("/uploads", StaticFiles(directory=str(ROOT / "uploads")), name="uploads")

static_dir = ROOT / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir), html=True), name="static")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "app": settings.app_name,
        "telegram_configured": bool(settings.telegram_api_id),
        "admin_bot": bool(settings.admin_bot_token),
    }
