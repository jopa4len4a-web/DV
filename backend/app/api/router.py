from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import aiofiles
from fastapi import APIRouter, Cookie, Depends, Form, HTTPException, Request, Response, UploadFile, File, WebSocket, WebSocketDisconnect
from sqlalchemy import delete as delete_stmt, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.config import ROOT, get_settings
from app.database import SessionLocal, get_db
from app.db.models import (
    ActivityLog,
    AdminUser,
    Campaign,
    FilterRule,
    Lead,
    LeadMessage,
    ProfileTemplate,
    SwipeLog,
    TgAccount,
)
from app.models.schemas import (
    AcceptLikesOut,
    AccountDetailOut,
    AccountLeadOut,
    AccountSwipeOut,
    ActivityLogOut,
    AntiShadowConfig,
    AccountAntiShadowIn,
    AccountAntiShadowOut,
    CampaignIn,
    CampaignOut,
    DashboardStats,
    FilterRuleIn,
    FilterRuleOut,
    LeadDetailOut,
    LeadMessageOut,
    LeadOut,
    LeadSendIn,
    LoginPasswordIn,
    LoginStartIn,
    LoginStartOut,
    LoginVerifyIn,
    LoginVerifyOut,
    ProfileTemplateIn,
    ProfileTemplateOut,
    ProfileApplyOut,
    TemplateAccountOut,
    TemplateBindIn,
    SwipeSeriesPoint,
    TelegramNameIn,
    TelegramProfileOut,
    TgAccountIn,
    TgAccountOut,
    WorkerStatus,
)
from app.services.login_flow import describe_auth_error, login_flow
from app.services.runtime_settings import (
    anti_shadow_dict,
    anti_shadow_payload,
    persist_anti_shadow,
    resolve_anti_shadow,
    validate_anti_shadow,
)
from app.services.worker import worker

logger = logging.getLogger(__name__)

# ---- Auth ----
_tokens: dict[str, datetime] = {}  # token -> expiry
TOKEN_TTL = timedelta(hours=24)


def _hash_pw(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()


def _verify_pw(pw: str, hashed: str) -> bool:
    return hmac.compare_digest(_hash_pw(pw), hashed)


def _make_token() -> str:
    t = secrets.token_hex(32)
    _tokens[t] = datetime.utcnow() + TOKEN_TTL
    return t


def _prune_tokens():
    now = datetime.utcnow()
    expired = [k for k, v in _tokens.items() if v < now]
    for k in expired:
        del _tokens[k]


async def require_auth(request: Request):
    """Dependency — проверяет токен из cookie или header."""
    _prune_tokens()
    token = request.cookies.get("cf_token") or request.headers.get("x-auth-token")
    if not token or token not in _tokens:
        raise HTTPException(401, "Не авторизован")
    if _tokens[token] < datetime.utcnow():
        del _tokens[token]
        raise HTTPException(401, "Сессия истекла")


auth_router = APIRouter(prefix="/api", tags=["auth"])
router = APIRouter(prefix="/api", tags=["api"], dependencies=[Depends(require_auth)])


@auth_router.get("/auth/check")
async def auth_check(request: Request, db: AsyncSession = Depends(get_db)):
    """Проверяет: есть ли админ в БД и валиден ли токен."""
    r = await db.execute(select(AdminUser).limit(1))
    has_admin = r.scalar_one_or_none() is not None
    _prune_tokens()
    token = request.cookies.get("cf_token") or request.headers.get("x-auth-token")
    logged_in = bool(token and token in _tokens and _tokens[token] > datetime.utcnow())
    return {"setup_done": has_admin, "logged_in": logged_in}


@auth_router.post("/auth/setup")
async def auth_setup(request: Request, db: AsyncSession = Depends(get_db)):
    """Первый вход — создание логина и пароля."""
    r = await db.execute(select(AdminUser).limit(1))
    if r.scalar_one_or_none():
        raise HTTPException(400, "Админ уже создан")
    body = await request.json()
    username = (body.get("username") or "").strip()
    password = (body.get("password") or "").strip()
    if len(username) < 3 or len(password) < 4:
        raise HTTPException(400, "Логин ≥3, пароль ≥4 символов")
    admin = AdminUser(username=username, password_hash=_hash_pw(password))
    db.add(admin)
    await db.commit()
    token = _make_token()
    resp = Response(content='{"ok":true}', media_type="application/json")
    resp.set_cookie("cf_token", token, httponly=True, max_age=86400, samesite="lax", path="/")
    return resp


@auth_router.post("/auth/login")
async def auth_login(request: Request, db: AsyncSession = Depends(get_db)):
    body = await request.json()
    username = (body.get("username") or "").strip()
    password = (body.get("password") or "").strip()
    r = await db.execute(select(AdminUser).where(AdminUser.username == username))
    admin = r.scalar_one_or_none()
    if not admin or not _verify_pw(password, admin.password_hash):
        raise HTTPException(401, "Неверный логин или пароль")
    token = _make_token()
    resp = Response(content='{"ok":true}', media_type="application/json")
    resp.set_cookie("cf_token", token, httponly=True, max_age=86400, samesite="lax", path="/")
    return resp


@auth_router.post("/auth/logout")
async def auth_logout(request: Request):
    token = request.cookies.get("cf_token")
    if token and token in _tokens:
        del _tokens[token]
    resp = Response(content='{"ok":true}', media_type="application/json")
    resp.delete_cookie("cf_token", path="/")
    return resp


async def _collect_stats(db: AsyncSession) -> DashboardStats:
    acc = await db.execute(select(func.count(TgAccount.id)))
    active = await db.execute(
        select(func.count(TgAccount.id)).where(TgAccount.status == "active")
    )
    likes_sent = await db.execute(select(func.sum(TgAccount.likes_sent_today)))
    likes_recv = await db.execute(select(func.sum(TgAccount.likes_received_today)))
    mutual = await db.execute(select(func.sum(TgAccount.mutual_today)))
    leads_total = await db.execute(select(func.count(Lead.id)))
    warming = await db.execute(select(func.count(Lead.id)).where(Lead.stage == "warming"))
    converted = await db.execute(select(func.count(Lead.id)).where(Lead.stage == "converted"))
    shadow = await db.execute(
        select(func.count(TgAccount.id)).where(TgAccount.shadow_score >= 0.75)
    )
    return DashboardStats(
        accounts_total=acc.scalar() or 0,
        accounts_active=active.scalar() or 0,
        likes_sent_today=likes_sent.scalar() or 0,
        likes_received_today=likes_recv.scalar() or 0,
        mutual_today=mutual.scalar() or 0,
        leads_total=leads_total.scalar() or 0,
        leads_warming=warming.scalar() or 0,
        leads_converted=converted.scalar() or 0,
        shadow_warnings=shadow.scalar() or 0,
    )


@router.get("/stats", response_model=DashboardStats)
async def dashboard_stats(db: AsyncSession = Depends(get_db)):
    return await _collect_stats(db)


@router.get("/worker/status", response_model=WorkerStatus)
async def worker_status():
    return WorkerStatus(
        running=worker.running,
        active_accounts=worker.active_accounts,
        last_tick=worker.last_tick,
        message="running" if worker.running else "stopped",
    )


@router.post("/worker/start")
async def worker_start():
    await worker.start()
    return {"ok": True}


@router.post("/worker/stop")
async def worker_stop():
    await worker.stop()
    return {"ok": True}


# --- Templates ---
def _bound_accounts(accs: list[TgAccount]) -> list[TemplateAccountOut]:
    return [
        TemplateAccountOut(
            id=a.id,
            label=a.label,
            phone=a.phone or "",
            status=a.status,
            daivinchik_registered=bool(a.daivinchik_registered),
        )
        for a in accs
    ]


def _template_out(
    t: ProfileTemplate,
    accs: list[TgAccount] | None = None,
    applied: list[ProfileApplyOut] | None = None,
) -> ProfileTemplateOut:
    out = ProfileTemplateOut.model_validate(t)
    return out.model_copy(
        update={
            "bound_accounts": _bound_accounts(accs or []),
            "applied": applied or [],
        }
    )


async def _accounts_for_template(db: AsyncSession, tid: int) -> list[TgAccount]:
    r = await db.execute(
        select(TgAccount).where(TgAccount.template_id == tid).order_by(TgAccount.id.desc())
    )
    return list(r.scalars().all())


@router.get("/templates", response_model=list[ProfileTemplateOut])
async def list_templates(db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(ProfileTemplate).order_by(ProfileTemplate.id.desc()))
    templates = list(r.scalars().all())
    ids = [t.id for t in templates]
    grouped: dict[int, list[TgAccount]] = {i: [] for i in ids}
    if ids:
        ar = await db.execute(select(TgAccount).where(TgAccount.template_id.in_(ids)))
        for a in ar.scalars().all():
            if a.template_id:
                grouped.setdefault(a.template_id, []).append(a)
    return [_template_out(t, grouped.get(t.id, [])) for t in templates]


@router.post("/templates", response_model=ProfileTemplateOut)
async def create_template(body: ProfileTemplateIn, db: AsyncSession = Depends(get_db)):
    t = ProfileTemplate(**body.model_dump())
    db.add(t)
    await db.flush()
    await db.refresh(t)
    return _template_out(t)


@router.patch("/templates/{tid}", response_model=ProfileTemplateOut)
async def update_template(tid: int, body: ProfileTemplateIn, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(ProfileTemplate).where(ProfileTemplate.id == tid))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "Шаблон не найден")
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    await db.flush()
    accs = await _accounts_for_template(db, tid)
    applied: list[ProfileApplyOut] = []
    for a in accs:
        try:
            result = await worker.apply_account_profile(db, a.id)
            applied.append(ProfileApplyOut(**result))
        except Exception as e:
            logger.exception("apply profile after template %s on account %s", tid, a.id)
            applied.append(
                ProfileApplyOut(
                    account_id=a.id,
                    label=a.label,
                    ok=False,
                    error=str(e)[:300],
                )
            )
    return _template_out(t, accs, applied)


@router.post("/templates/{tid}/bind", response_model=ProfileTemplateOut)
async def bind_template(tid: int, body: TemplateBindIn, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(ProfileTemplate).where(ProfileTemplate.id == tid))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "Анкета не найдена")
    a = await _account_or_404(db, body.account_id)
    a.template_id = tid
    await db.flush()
    applied: list[ProfileApplyOut] = []
    try:
        applied.append(ProfileApplyOut(**await worker.apply_account_profile(db, a.id)))
    except Exception as e:
        logger.exception("bind template %s to account %s", tid, a.id)
        applied.append(
            ProfileApplyOut(account_id=a.id, label=a.label, ok=False, error=str(e)[:300])
        )
    accs = await _accounts_for_template(db, tid)
    return _template_out(t, accs, applied)


@router.post("/templates/{tid}/unbind", response_model=ProfileTemplateOut)
async def unbind_template(tid: int, body: TemplateBindIn, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(ProfileTemplate).where(ProfileTemplate.id == tid))
    t = r.scalar_one_or_none()
    if not t:
        raise HTTPException(404, "Анкета не найдена")
    a = await _account_or_404(db, body.account_id)
    if a.template_id == tid:
        a.template_id = None
        await db.flush()
    accs = await _accounts_for_template(db, tid)
    return _template_out(t, accs)


@router.delete("/templates/{tid}")
async def delete_template(tid: int, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(ProfileTemplate).where(ProfileTemplate.id == tid))
    t = r.scalar_one_or_none()
    if t:
        await db.delete(t)
    return {"ok": True}


# --- Accounts ---
@router.get("/accounts", response_model=list[TgAccountOut])
async def list_accounts(db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(TgAccount).order_by(TgAccount.id.desc()))
    return r.scalars().all()


@router.post("/accounts", response_model=TgAccountOut)
async def create_account(body: TgAccountIn, db: AsyncSession = Depends(get_db)):
    a = TgAccount(**body.model_dump())
    db.add(a)
    await db.flush()
    await db.refresh(a)
    return a


def _login_error(exc: Exception) -> HTTPException:
    code, msg = describe_auth_error(exc)
    status = 404 if code == "expired" and isinstance(exc, KeyError) else 400
    return HTTPException(status, {"code": code, "message": msg})


@router.post("/accounts/login/start", response_model=LoginStartOut)
async def login_start(body: LoginStartIn):
    try:
        return LoginStartOut(**await login_flow.start(body.label, body.phone))
    except Exception as e:
        if not isinstance(e, ValueError):
            logger.exception("login start failed")
        raise _login_error(e) from e


@router.post("/accounts/login/resend")
async def login_resend(body: LoginVerifyIn):
    try:
        return await login_flow.resend(body.login_id)
    except Exception as e:
        raise _login_error(e) from e


@router.post("/accounts/login/verify", response_model=LoginVerifyOut)
async def login_verify(body: LoginVerifyIn, db: AsyncSession = Depends(get_db)):
    try:
        result = await login_flow.verify(db, body.login_id, body.code, body.password)
    except Exception as e:
        if not isinstance(e, KeyError):
            logger.exception("login verify failed")
        raise _login_error(e) from e
    account = result.get("account")
    out = LoginVerifyOut(
        ok=bool(result.get("ok")),
        needs_password=bool(result.get("needs_password")),
        account=TgAccountOut.model_validate(account) if account is not None else None,
    )
    if out.account:
        await db.commit()
    return out


@router.post("/accounts/login/password", response_model=LoginVerifyOut)
async def login_password(body: LoginPasswordIn, db: AsyncSession = Depends(get_db)):
    try:
        result = await login_flow.verify_password(db, body.login_id, body.password)
    except Exception as e:
        logger.exception("login password failed")
        raise _login_error(e) from e
    account = result["account"]
    await db.commit()
    return LoginVerifyOut(ok=True, account=TgAccountOut.model_validate(account))


@router.post("/accounts/login/cancel")
async def login_cancel(body: LoginVerifyIn):
    await login_flow.cancel(body.login_id)
    return {"ok": True}



@router.patch("/accounts/{aid}", response_model=TgAccountOut)
async def update_account(aid: int, body: TgAccountIn, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(TgAccount).where(TgAccount.id == aid))
    a = r.scalar_one_or_none()
    if not a:
        raise HTTPException(404, "Аккаунт не найден")
    for k, v in body.model_dump().items():
        setattr(a, k, v)
    await db.flush()
    return a


@router.post("/accounts/{aid}/activate")
async def activate_account(aid: int, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(TgAccount).where(TgAccount.id == aid))
    a = r.scalar_one_or_none()
    if not a:
        raise HTTPException(404, "Аккаунт не найден")
    a.status = "active"
    a.last_error = ""
    await db.flush()
    # Старт аккаунта поднимает общий воркер — иначе свайпы не идут
    await worker.start()
    return {"ok": True, "worker": True}


@router.post("/accounts/{aid}/pause")
async def pause_account(aid: int, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(TgAccount).where(TgAccount.id == aid))
    a = r.scalar_one_or_none()
    if not a:
        raise HTTPException(404, "Аккаунт не найден")
    a.status = "paused"
    await db.flush()
    return {"ok": True}


@router.delete("/accounts/{aid}")
async def delete_account(aid: int, db: AsyncSession = Depends(get_db)):
    from app.db.models import SwipeLog, Lead, LeadMessage
    a = await _account_or_404(db, aid)
    # stop session if running
    try:
        from app.services.session_manager import session_manager
        await session_manager.release(aid)
    except Exception:
        pass
    # delete related rows (no lazy-load — use subquery for LeadMessage)
    lead_ids = select(Lead.id).where(Lead.account_id == aid).scalar_subquery()
    await db.execute(delete_stmt(LeadMessage).where(LeadMessage.lead_id.in_(lead_ids)))
    await db.execute(delete_stmt(Lead).where(Lead.account_id == aid))
    await db.execute(delete_stmt(SwipeLog).where(SwipeLog.account_id == aid))
    await db.delete(a)
    await db.flush()
    return {"ok": True}


async def _account_or_404(db: AsyncSession, aid: int) -> TgAccount:
    r = await db.execute(select(TgAccount).where(TgAccount.id == aid))
    a = r.scalar_one_or_none()
    if not a:
        raise HTTPException(404, "Аккаунт не найден")
    return a


async def _account_detail(db: AsyncSession, a: TgAccount, live: bool = True) -> AccountDetailOut:
    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    tpl = None
    if a.template_id:
        tr = await db.execute(select(ProfileTemplate).where(ProfileTemplate.id == a.template_id))
        tpl = tr.scalar_one_or_none()

    leads_total = (
        await db.execute(select(func.count(Lead.id)).where(Lead.account_id == a.id))
    ).scalar() or 0
    leads_warming = (
        await db.execute(
            select(func.count(Lead.id)).where(Lead.account_id == a.id, Lead.stage == "warming")
        )
    ).scalar() or 0
    leads_converted = (
        await db.execute(
            select(func.count(Lead.id)).where(Lead.account_id == a.id, Lead.stage == "converted")
        )
    ).scalar() or 0

    swipes = (
        (
            await db.execute(
                select(SwipeLog).where(SwipeLog.account_id == a.id, SwipeLog.created_at >= today)
            )
        )
        .scalars()
        .all()
    )
    likes = sum(1 for s in swipes if s.action == "like")
    skips = sum(1 for s in swipes if s.action == "skip")
    incoming = sum(1 for s in swipes if s.action == "accept_incoming")

    recent_swipes = (
        (
            await db.execute(
                select(SwipeLog)
                .where(SwipeLog.account_id == a.id)
                .order_by(SwipeLog.id.desc())
                .limit(12)
            )
        )
        .scalars()
        .all()
    )
    recent_leads = (
        (
            await db.execute(
                select(Lead).where(Lead.account_id == a.id).order_by(Lead.updated_at.desc()).limit(8)
            )
        )
        .scalars()
        .all()
    )

    telegram = None
    telegram_error = ""
    if live:
        try:
            info = await asyncio.wait_for(worker.telegram_info(a), timeout=10)
            if info:
                telegram = TelegramProfileOut(**info)
            else:
                telegram_error = a.last_error or "Сессия недоступна"
        except Exception as e:
            telegram_error = str(e)[:200]

    ping = (a.meta or {}).get("last_ping_at")
    base = TgAccountOut.model_validate(a)
    resolved = resolve_anti_shadow(a.meta)
    return AccountDetailOut(
        **base.model_dump(),
        last_ping_at=str(ping) if ping else None,
        telegram=telegram,
        telegram_error=telegram_error,
        template=ProfileTemplateOut.model_validate(tpl) if tpl else None,
        leads_total=leads_total,
        leads_warming=leads_warming,
        leads_converted=leads_converted,
        swipes_likes=likes,
        swipes_skips=skips,
        swipes_incoming=incoming,
        recent_swipes=[AccountSwipeOut.model_validate(s) for s in recent_swipes],
        recent_leads=[AccountLeadOut.model_validate(l) for l in recent_leads],
        anti_shadow_custom=bool(resolved.get("custom")),
        anti_shadow=AntiShadowConfig(**anti_shadow_payload(resolved)),
    )


@router.get("/accounts/{aid}", response_model=AccountDetailOut)
async def get_account(aid: int, db: AsyncSession = Depends(get_db)):
    a = await _account_or_404(db, aid)
    return await _account_detail(db, a, live=False)


@router.get("/accounts/{aid}/telegram", response_model=TelegramProfileOut)
async def get_account_telegram(aid: int, db: AsyncSession = Depends(get_db)):
    a = await _account_or_404(db, aid)
    try:
        info = await asyncio.wait_for(worker.telegram_info(a), timeout=8)
    except Exception as e:
        raise HTTPException(400, str(e)[:300]) from e
    if not info:
        raise HTTPException(400, "Сессия недоступна")
    phone = (info.get("phone") or "").lstrip("+")
    if phone and a.phone.replace("+", "") != phone:
        a.phone = phone
        await db.flush()
    return TelegramProfileOut(**info)


@router.post("/accounts/{aid}/register")
async def register_daivinchik(aid: int, db: AsyncSession = Depends(get_db)):
    a = await _account_or_404(db, aid)
    if not a.template_id:
        raise HTTPException(400, "Сначала выберите шаблон анкеты")
    ok = await worker.register_account(db, aid)
    if not ok:
        await db.commit()
        raise HTTPException(400, a.last_error or "Регистрация не завершена")
    await db.commit()
    return {"ok": True}


@router.post("/accounts/{aid}/apply-profile", response_model=ProfileApplyOut)
async def apply_account_profile(aid: int, db: AsyncSession = Depends(get_db)):
    await _account_or_404(db, aid)
    try:
        result = await worker.apply_account_profile(db, aid)
    except KeyError:
        raise HTTPException(404, "Аккаунт не найден") from None
    except Exception as e:
        logger.exception("apply-profile failed for %s", aid)
        raise HTTPException(400, str(e)[:400]) from e
    await db.commit()
    out = ProfileApplyOut(**result)
    if not out.ok:
        raise HTTPException(400, out.error or "Дайвинчик не принял анкету")
    return out


@router.post("/accounts/{aid}/accept-likes", response_model=AcceptLikesOut)
async def accept_all_likes(aid: int, db: AsyncSession = Depends(get_db)):
    await _account_or_404(db, aid)
    try:
        result = await worker.accept_all_likes(db, aid)
    except Exception as e:
        logger.exception("accept-likes failed for %s", aid)
        raise HTTPException(400, str(e)[:400]) from e
    await db.commit()
    return AcceptLikesOut(**result)


@router.put("/accounts/{aid}/anti-shadow", response_model=AccountAntiShadowOut)
async def save_account_anti_shadow(
    aid: int, body: AccountAntiShadowIn, db: AsyncSession = Depends(get_db)
):
    from sqlalchemy.orm.attributes import flag_modified

    a = await _account_or_404(db, aid)
    if body.custom:
        err = validate_anti_shadow(body.model_dump())
        if err:
            raise HTTPException(400, err)
        stored = {"custom": True, **anti_shadow_payload(body.model_dump())}
    else:
        stored = {"custom": False}
    meta = dict(a.meta or {})
    meta["anti_shadow"] = stored
    a.meta = meta
    flag_modified(a, "meta")
    await db.flush()
    resolved = resolve_anti_shadow(a.meta)
    return AccountAntiShadowOut(
        **anti_shadow_payload(resolved), custom=bool(resolved.get("custom"))
    )


@router.post("/accounts/{aid}/ping")
async def ping_account(aid: int, db: AsyncSession = Depends(get_db)):
    await _account_or_404(db, aid)
    try:
        result = await worker.ping_online(db, aid)
    except Exception as e:
        logger.exception("ping failed for %s", aid)
        raise HTTPException(400, str(e)[:400]) from e
    await db.commit()
    return result


@router.post("/accounts/{aid}/telegram-name")
async def set_telegram_name(
    aid: int, body: TelegramNameIn, db: AsyncSession = Depends(get_db)
):
    await _account_or_404(db, aid)
    if not body.first_name.strip():
        raise HTTPException(400, "Укажите имя")
    try:
        await worker.set_telegram_name(
            db,
            aid,
            body.first_name.strip(),
            body.last_name.strip(),
            about=body.about,
        )
    except Exception as e:
        logger.exception("telegram-name failed for %s", aid)
        raise HTTPException(400, str(e)[:400]) from e
    await db.commit()
    return {"ok": True}


@router.post("/accounts/{aid}/telegram-photo")
async def set_telegram_photo(
    aid: int, file: UploadFile = File(...), db: AsyncSession = Depends(get_db)
):
    await _account_or_404(db, aid)
    ext = Path(file.filename or "photo.jpg").suffix.lower() or ".jpg"
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise HTTPException(400, "Нужен файл изображения (jpg, png, webp)")
    name = f"tg_{aid}_{uuid.uuid4().hex[:8]}{ext}"
    dest = ROOT / "uploads" / name
    dest.parent.mkdir(exist_ok=True)
    async with aiofiles.open(dest, "wb") as f:
        await f.write(await file.read())
    try:
        await worker.set_telegram_photo(db, aid, str(dest))
    except Exception as e:
        logger.exception("telegram-photo failed for %s", aid)
        raise HTTPException(400, str(e)[:400]) from e
    await db.commit()
    return {"ok": True, "path": f"/uploads/{name}"}


# --- Filters ---
@router.get("/filters", response_model=list[FilterRuleOut])
async def list_filters(db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(FilterRule))
    return r.scalars().all()


@router.post("/filters", response_model=FilterRuleOut)
async def create_filter(body: FilterRuleIn, db: AsyncSession = Depends(get_db)):
    f = FilterRule(**body.model_dump())
    db.add(f)
    await db.flush()
    return f


@router.patch("/filters/{fid}", response_model=FilterRuleOut)
async def update_filter(fid: int, body: FilterRuleIn, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(FilterRule).where(FilterRule.id == fid))
    f = r.scalar_one_or_none()
    if not f:
        raise HTTPException(404, "Правило не найдено")
    for k, v in body.model_dump().items():
        setattr(f, k, v)
    await db.flush()
    return f


# --- Campaigns ---
@router.get("/campaigns", response_model=list[CampaignOut])
async def list_campaigns(db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(Campaign).order_by(Campaign.id.desc()))
    return r.scalars().all()


@router.post("/campaigns", response_model=CampaignOut)
async def create_campaign(body: CampaignIn, db: AsyncSession = Depends(get_db)):
    c = Campaign(**body.model_dump())
    db.add(c)
    await db.flush()
    return c


@router.patch("/campaigns/{cid}", response_model=CampaignOut)
async def update_campaign(cid: int, body: CampaignIn, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(Campaign).where(Campaign.id == cid))
    c = r.scalar_one_or_none()
    if not c:
        raise HTTPException(404, "Оффер не найден")
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    await db.flush()
    return c


# --- Leads ---
def _preview(text: str, n: int = 80) -> str:
    return " ".join((text or "").split())[:n]


def _lead_card(
    lead: Lead,
    account: TgAccount | None = None,
    last: LeadMessage | None = None,
) -> dict:
    return {
        "id": lead.id,
        "account_id": lead.account_id,
        "campaign_id": lead.campaign_id,
        "tg_user_id": lead.tg_user_id or 0,
        "tg_username": lead.tg_username or "",
        "display_name": lead.display_name or "",
        "stage": lead.stage,
        "contact_shared": bool(lead.contact_shared),
        "offer_sent": bool(lead.offer_sent),
        "message_count": lead.message_count or 0,
        "created_at": lead.created_at,
        "updated_at": lead.updated_at,
        "account_label": (account.label if account else "") or "",
        "account_phone": (account.phone if account else "") or "",
        "last_message_preview": _preview(last.text) if last else "",
        "last_message_at": last.created_at if last else lead.updated_at,
        "last_message_direction": last.direction if last else "",
    }


@router.get("/leads", response_model=list[LeadOut])
async def list_leads(
    stage: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    last_ids = (
        select(LeadMessage.lead_id, func.max(LeadMessage.id).label("max_id"))
        .group_by(LeadMessage.lead_id)
        .subquery()
    )
    LastMsg = aliased(LeadMessage)
    q = (
        select(Lead, TgAccount, LastMsg)
        .join(TgAccount, TgAccount.id == Lead.account_id)
        .outerjoin(last_ids, last_ids.c.lead_id == Lead.id)
        .outerjoin(LastMsg, LastMsg.id == last_ids.c.max_id)
    )
    if stage:
        q = q.where(Lead.stage == stage)
    q = q.order_by(Lead.updated_at.desc()).limit(200)
    rows = (await db.execute(q)).all()
    return [LeadOut(**_lead_card(lead, acc, last)) for lead, acc, last in rows]


# --- Logs ---
@router.get("/logs", response_model=list[ActivityLogOut])
async def list_logs(limit: int = 100, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(ActivityLog).order_by(ActivityLog.id.desc()).limit(limit))
    return r.scalars().all()


@router.get("/swipes")
async def list_swipes(limit: int = 50, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(SwipeLog).order_by(SwipeLog.id.desc()).limit(limit))
    rows = r.scalars().all()
    return [
        {
            "id": s.id,
            "account_id": s.account_id,
            "action": s.action,
            "profile_name": s.profile_name,
            "score": s.score,
            "reason": s.reason,
            "created_at": s.created_at.isoformat(),
        }
        for s in rows
    ]


@router.get("/settings/anti-shadow", response_model=AntiShadowConfig)
async def get_anti_shadow():
    return AntiShadowConfig(**anti_shadow_dict())


@router.put("/settings/anti-shadow")
async def save_anti_shadow(body: AntiShadowConfig, db: AsyncSession = Depends(get_db)):
    err = validate_anti_shadow(body.model_dump())
    if err:
        raise HTTPException(400, err)
    await persist_anti_shadow(db, anti_shadow_payload(body.model_dump()))
    return {"ok": True}


@router.post("/uploads/photo")
async def upload_photo(file: UploadFile = File(...)):
    ext = Path(file.filename or "photo.jpg").suffix.lower() or ".jpg"
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise HTTPException(400, "Нужен файл изображения (jpg, png, webp)")
    name = f"{uuid.uuid4().hex}{ext}"
    dest = ROOT / "uploads" / name
    dest.parent.mkdir(exist_ok=True)
    async with aiofiles.open(dest, "wb") as f:
        await f.write(await file.read())
    return {"path": f"/uploads/{name}", "url": f"/uploads/{name}"}


@router.get("/leads/{lid}", response_model=LeadDetailOut)
async def get_lead(lid: int, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(Lead).where(Lead.id == lid))
    lead = r.scalar_one_or_none()
    if not lead:
        raise HTTPException(404, "Лид не найден")
    ar = await db.execute(select(TgAccount).where(TgAccount.id == lead.account_id))
    account = ar.scalar_one_or_none()
    mr = await db.execute(
        select(LeadMessage).where(LeadMessage.lead_id == lid).order_by(LeadMessage.created_at)
    )
    msgs = mr.scalars().all()
    last = msgs[-1] if msgs else None
    ins = sum(1 for m in msgs if m.direction == "in")
    return LeadDetailOut(
        **_lead_card(lead, account, last),
        messages=[LeadMessageOut.model_validate(m) for m in msgs],
        account_session=(account.session_path if account else "") or "",
        messages_in=ins,
        messages_out=len(msgs) - ins,
    )


@router.post("/leads/{lid}/messages", response_model=LeadMessageOut)
async def send_lead_message(lid: int, body: LeadSendIn, db: AsyncSession = Depends(get_db)):
    try:
        msg = await worker.send_lead_message(db, lid, body.text)
    except KeyError:
        raise HTTPException(404, "Лид не найден") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        logger.exception("send lead message failed for %s", lid)
        raise HTTPException(400, str(e)[:400]) from e
    await db.commit()
    return LeadMessageOut.model_validate(msg)


@router.get("/stats/series", response_model=list[SwipeSeriesPoint])
async def swipe_series(hours: int = 24, db: AsyncSession = Depends(get_db)):
    since = datetime.utcnow() - timedelta(hours=hours)
    r = await db.execute(select(SwipeLog).where(SwipeLog.created_at >= since))
    rows = r.scalars().all()
    buckets: dict[str, dict[str, int]] = {}
    for s in rows:
        key = s.created_at.strftime("%H:00")
        if key not in buckets:
            buckets[key] = {"likes": 0, "skips": 0, "incoming": 0}
        if s.action == "like":
            buckets[key]["likes"] += 1
        elif s.action == "skip":
            buckets[key]["skips"] += 1
        elif s.action == "accept_incoming":
            buckets[key]["incoming"] += 1
    return [
        SwipeSeriesPoint(hour=k, **v)
        for k, v in sorted(buckets.items())
    ]


@auth_router.websocket("/ws")
async def websocket_stats(ws: WebSocket):
    """Пушит снимок дашборда, чтобы панель не опрашивала REST по таймеру."""
    await ws.accept()
    try:
        while True:
            async with SessionLocal() as db:
                stats = await _collect_stats(db)
                accounts = (
                    (await db.execute(select(TgAccount).order_by(TgAccount.id.desc())))
                    .scalars()
                    .all()
                )
            await ws.send_json(
                {
                    "type": "snapshot",
                    "ts": datetime.utcnow().isoformat(),
                    "stats": stats.model_dump(),
                    "worker": {
                        "running": worker.running,
                        "active_accounts": worker.active_accounts,
                        "last_tick": worker.last_tick.isoformat() if worker.last_tick else None,
                    },
                    "accounts": [
                        {
                            "id": a.id,
                            "label": a.label,
                            "status": a.status,
                            "likes_sent_today": a.likes_sent_today,
                            "likes_received_today": a.likes_received_today,
                            "mutual_today": a.mutual_today,
                            "shadow_score": a.shadow_score,
                            "last_error": a.last_error or "",
                        }
                        for a in accounts
                    ],
                }
            )
            await asyncio.sleep(5)
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("WebSocket error")
        try:
            await ws.close()
        except Exception:
            pass
