from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.router import auth_router, router
from app.config import ROOT, get_settings
from app.database import Base, engine
from app.db import models  # noqa: F401
from app.db.models import Campaign, FilterRule, ProfileTemplate
from app.services.scheduler import scheduler

logging.basicConfig(level=get_settings().log_level)
logger = logging.getLogger(__name__)


async def seed_defaults() -> None:
    from sqlalchemy import select
    from app.database import SessionLocal
    from app.db.models import AdminUser
    from app.api.router import _hash_pw

    async with SessionLocal() as db:
        # Seed admin if none exists
        ar = await db.execute(select(AdminUser).limit(1))
        if not ar.scalar_one_or_none():
            db.add(AdminUser(username="torez", password_hash=_hash_pw("rootroot")))
            logger.info("Seeded default admin user")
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
            templates = [
                ProfileTemplate(name="Аня", age=22, city="Москва",
                    bio="Дизайнер интерьеров 🎨 Люблю кофейни, выставки и долгие прогулки. Ищу человека для тёплых вечеров",
                    gender="female", looking_for="male"),
                ProfileTemplate(name="Даша", age=24, city="Санкт-Петербург",
                    bio="Маркетолог, бегаю по утрам 🏃‍♀️ Обожаю азиатскую кухню и настолки. Не пишу первая, но отвечаю охотно",
                    gender="female", looking_for="male"),
                ProfileTemplate(name="Кристина", age=21, city="Казань",
                    bio="Студентка медицинского 💊 Рисую в свободное время, слушаю инди. Ценю юмор и честность",
                    gender="female", looking_for="male"),
                ProfileTemplate(name="Вика", age=25, city="Екатеринбург",
                    bio="HR в IT-компании. Йога, книги, путешествия ✈️ Ищу кого-то с кем можно поговорить обо всём",
                    gender="female", looking_for="male"),
                ProfileTemplate(name="Алина", age=23, city="Новосибирск",
                    bio="Фотограф 📸 Снимаю портреты и городские закаты. Люблю винил и крафтовый кофе",
                    gender="female", looking_for="male"),
                ProfileTemplate(name="Полина", age=20, city="Краснодар",
                    bio="Учусь на журналиста ✍️ Веду блог о еде, обожаю готовить. Мечтаю объехать всю Азию",
                    gender="female", looking_for="male"),
                ProfileTemplate(name="Марина", age=26, city="Ростов-на-Дону",
                    bio="Юрист днём, танцую сальсу вечером 💃 Ищу партнёра по танцам и по жизни",
                    gender="female", looking_for="male"),
                ProfileTemplate(name="Ева", age=22, city="Москва",
                    bio="Работаю в кофейне, учу японский 🇯🇵 Люблю аниме, рамен и дождливые вечера дома",
                    gender="female", looking_for="male"),
            ]
            db.add_all(templates)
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
    logger.info("CharmFlow backend ready")
    yield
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

app.include_router(auth_router)
app.include_router(router)
app.mount("/uploads", StaticFiles(directory=str(ROOT / "uploads")), name="uploads")

# Serve Next.js static export from frontend/out at root
frontend_out = ROOT.parent / "frontend" / "out"
if frontend_out.is_dir():
    app.mount("/", StaticFiles(directory=str(frontend_out), html=True), name="spa")
else:
    # Fallback to backend/static for legacy deployments
    static_dir = ROOT / "static"
    static_dir.mkdir(exist_ok=True)
    app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="spa")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "app": settings.app_name,
        "telegram_configured": bool(settings.telegram_api_id),
        "panel": True,
    }
