"""Интеграционный прогон API: CRUD, валидация, воркер, WebSocket."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from httpx import ASGITransport, AsyncClient

from app.main import app
from tools._console import setup as setup_console

setup_console()

_checks = 0


def check(cond: bool, what: str, detail: str = "") -> None:
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(f"{what}: {detail}")
    print(f"  ok  {what}")


async def main() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        print("health & stats")
        r = await client.get("/health")
        check(r.status_code == 200, "GET /health", r.text)
        body = r.json()
        check("telegram_configured" in body, "health содержит telegram_configured", r.text)

        r = await client.get("/api/stats")
        check(r.status_code == 200, "GET /api/stats", r.text)
        check(
            {"accounts_total", "leads_total", "mutual_today"} <= set(r.json()),
            "статистика содержит ключевые поля",
            r.text,
        )

        print("templates")
        r = await client.post(
            "/api/templates",
            json={"name": "Test", "age": 22, "city": "Moscow", "bio": "test", "photos": []},
        )
        check(r.status_code == 200, "POST /api/templates", r.text)
        tpl_id = r.json()["id"]

        r = await client.patch(
            f"/api/templates/{tpl_id}",
            json={"name": "Test2", "age": 25, "city": "Spb", "bio": "upd", "photos": []},
        )
        check(r.status_code == 200, "PATCH /api/templates/{id}", r.text)
        check(r.json()["age"] == 25, "шаблон обновился", r.text)

        print("accounts")
        r = await client.post(
            "/api/accounts",
            json={"label": "TestAcc", "session_path": "sessions/test", "template_id": tpl_id},
        )
        check(r.status_code == 200, "POST /api/accounts", r.text)
        acc_id = r.json()["id"]

        r = await client.patch(
            f"/api/accounts/{acc_id}",
            json={
                "label": "TestAcc2",
                "phone": "+70000000000",
                "session_path": "sessions/test",
                "template_id": tpl_id,
            },
        )
        check(r.status_code == 200, "PATCH /api/accounts/{id}", r.text)
        check(r.json()["label"] == "TestAcc2", "аккаунт обновился", r.text)

        r = await client.get("/api/templates")
        tpls = r.json()
        row = next((x for x in tpls if x["id"] == tpl_id), None)
        check(row is not None, "шаблон есть в списке", r.text)
        check("bound_accounts" in row, "анкета содержит список аккаунтов", r.text)
        check(
            any(a["id"] == acc_id for a in row["bound_accounts"]),
            "анкета показывает привязанный аккаунт",
            str(row),
        )

        r = await client.post(f"/api/accounts/{acc_id}/apply-profile")
        check(r.status_code == 400, "apply-profile без сессии → 400", r.text)

        r = await client.patch(
            f"/api/templates/{tpl_id}",
            json={"name": "Test2", "age": 26, "city": "Spb", "bio": "upd", "photos": []},
        )
        check(r.status_code == 200, "PATCH шаблона с привязанным аккаунтом", r.text)
        check(r.json()["age"] == 26, "возраст шаблона обновился", r.text)
        applied = r.json().get("applied") or []
        check(isinstance(applied, list), "ответ содержит applied", r.text)
        check(
            any(a.get("account_id") == acc_id and a.get("skipped") for a in applied),
            "без сессии обновление Дайвинчика пропускается",
            str(applied),
        )

        print("template bind")
        r = await client.post(
            "/api/accounts",
            json={"label": "BindAcc", "session_path": "sessions/bind"},
        )
        check(r.status_code == 200, "аккаунт для привязки", r.text)
        bind_acc = r.json()["id"]

        r = await client.post(f"/api/templates/{tpl_id}/bind", json={"account_id": bind_acc})
        check(r.status_code == 200, "POST /api/templates/{id}/bind", r.text)
        bound = r.json()
        check(
            any(a["id"] == bind_acc for a in bound["bound_accounts"]),
            "аккаунт появился в привязках",
            str(bound),
        )
        applied = bound.get("applied") or []
        check(
            any(a.get("account_id") == bind_acc and a.get("skipped") for a in applied),
            "bind без сессии пропускает Дайвинчик",
            str(applied),
        )

        r = await client.post("/api/templates/999999/bind", json={"account_id": bind_acc})
        check(r.status_code == 404, "bind несуществующей анкеты → 404", r.text)
        r = await client.post(f"/api/templates/{tpl_id}/bind", json={"account_id": 999999})
        check(r.status_code == 404, "bind несуществующего аккаунта → 404", r.text)

        r = await client.post(f"/api/templates/{tpl_id}/unbind", json={"account_id": bind_acc})
        check(r.status_code == 200, "POST /api/templates/{id}/unbind", r.text)
        check(
            not any(a["id"] == bind_acc for a in r.json()["bound_accounts"]),
            "аккаунт отвязан",
            r.text,
        )
        r = await client.post("/api/templates/999999/unbind", json={"account_id": bind_acc})
        check(r.status_code == 404, "unbind несуществующей анкеты → 404", r.text)

        r = await client.post("/api/accounts/999999/activate")
        check(r.status_code == 404, "активация несуществующего аккаунта -> 404", r.text)

        r = await client.post(
            "/api/accounts",
            json={"label": "NoTpl", "session_path": "sessions/none"},
        )
        check(r.status_code == 200, "аккаунт без шаблона", r.text)
        r = await client.post(f"/api/accounts/{r.json()['id']}/register")
        check(r.status_code == 400, "регистрация без шаблона -> 400", r.text)

        r = await client.get(f"/api/accounts/{acc_id}")
        check(r.status_code == 200, "GET /api/accounts/{id}", r.text)
        detail = r.json()
        check("likes_sent_today" in detail, "карточка содержит статистику", r.text)
        check("recent_swipes" in detail and isinstance(detail["recent_swipes"], list), "карточка содержит свайпы", r.text)

        r = await client.get("/api/accounts/999999")
        check(r.status_code == 404, "карточка несуществующего аккаунта -> 404", r.text)

        r = await client.post(f"/api/accounts/{acc_id}/telegram-name", json={"first_name": ""})
        check(r.status_code == 400, "пустое telegram-имя -> 400", r.text)
        r = await client.post(
            f"/api/accounts/{acc_id}/telegram-name",
            json={"first_name": "Ann", "about": "hello"},
        )
        check(r.status_code == 400, "профиль без сессии -> 400", r.text)

        print("login wizard")
        r = await client.post("/api/accounts/login/start", json={"label": "", "phone": "+79001234567"})
        check(r.status_code == 400, "вход без названия -> 400", r.text)
        r = await client.post("/api/accounts/login/start", json={"label": "A", "phone": "12"})
        check(r.status_code == 400, "вход с коротким номером -> 400", r.text)
        r = await client.post(
            "/api/accounts/login/verify", json={"login_id": "missing", "code": "12345"}
        )
        check(r.status_code == 404, "неизвестный login_id -> 404", r.text)
        r = await client.post(
            "/api/accounts/import-session",
            data={"label": "Sess"},
            files={"file": ("note.txt", b"not-a-session", "text/plain")},
        )
        check(r.status_code == 400, "импорт не .session -> 400", r.text)

        print("campaigns & filters")
        r = await client.post(
            "/api/campaigns",
            json={
                "name": "TestCamp",
                "offer_text": "offer",
                "warmup_script": ["hi"],
                "use_ai": False,
            },
        )
        check(r.status_code == 200, "POST /api/campaigns", r.text)
        camp_id = r.json()["id"]

        r = await client.patch(
            f"/api/campaigns/{camp_id}",
            json={
                "name": "TestCamp",
                "offer_text": "offer",
                "warmup_script": ["hi", "how are you"],
                "use_ai": True,
                "is_active": False,
            },
        )
        check(r.status_code == 200, "PATCH /api/campaigns/{id}", r.text)
        check(r.json()["is_active"] is False, "оффер выключился", r.text)

        r = await client.post(
            "/api/filters",
            json={
                "name": "TestFilter",
                "min_age": 20,
                "max_age": 30,
                "cities": [],
                "skip_keywords": ["spam"],
            },
        )
        check(r.status_code == 200, "POST /api/filters", r.text)

        print("anti-shadow")
        r = await client.get("/api/settings/anti-shadow")
        check(r.status_code == 200, "GET /api/settings/anti-shadow", r.text)
        base = r.json()

        r = await client.put(
            "/api/settings/anti-shadow", json={**base, "max_likes_per_hour": 30}
        )
        check(r.status_code == 200, "PUT /api/settings/anti-shadow", r.text)
        r = await client.get("/api/settings/anti-shadow")
        check(r.json()["max_likes_per_hour"] == 30, "лимит применился без перезапуска", r.text)

        r = await client.put(
            "/api/settings/anti-shadow",
            json={**base, "max_likes_per_hour": 500, "max_likes_per_day": 10},
        )
        check(r.status_code == 400, "лимит в час > лимита в сутки → 400", r.text)

        r = await client.put(
            "/api/settings/anti-shadow",
            json={**base, "swipe_delay_min_sec": 90, "swipe_delay_max_sec": 10},
        )
        check(r.status_code == 400, "мин. пауза > макс. → 400", r.text)

        r = await client.put(
            "/api/settings/anti-shadow", json={**base, "daily_active_hours": "23-9"}
        )
        check(r.status_code == 400, "перевёрнутые активные часы → 400", r.text)

        r = await client.put("/api/settings/anti-shadow", json=base)
        check(r.status_code == 200, "восстановление исходных лимитов", r.text)

        print("account anti-shadow")
        r = await client.get(f"/api/accounts/{acc_id}")
        check(r.status_code == 200, "карточка содержит анти-бан", r.text)
        check("anti_shadow" in r.json(), "в карточке есть anti_shadow", r.text)
        check(r.json()["anti_shadow_custom"] is False, "по умолчанию общие лимиты", r.text)

        r = await client.put(
            f"/api/accounts/{acc_id}/anti-shadow",
            json={**base, "custom": True, "max_likes_per_hour": 12, "max_likes_per_day": 50},
        )
        check(r.status_code == 200, "PUT индивидуальные лимиты", r.text)
        check(r.json()["custom"] is True, "флаг custom включён", r.text)
        check(r.json()["max_likes_per_hour"] == 12, "личный лимит в час", r.text)
        check(r.json()["swipe_delay_min_sec"] == base["swipe_delay_min_sec"], "паузы тоже сохраняются", r.text)

        r = await client.get(f"/api/accounts/{acc_id}")
        check(r.json()["anti_shadow_custom"] is True, "карточка показывает свои лимиты", r.text)
        check(r.json()["anti_shadow"]["max_likes_per_day"] == 50, "личный лимит в сутки в карточке", r.text)

        r = await client.put(
            f"/api/accounts/{acc_id}/anti-shadow",
            json={**base, "custom": True, "swipe_delay_min_sec": 90, "swipe_delay_max_sec": 10},
        )
        check(r.status_code == 400, "личные паузы min > max → 400", r.text)

        r = await client.put(
            "/api/accounts/999999/anti-shadow", json={**base, "custom": True}
        )
        check(r.status_code == 404, "анти-бан несуществующего аккаунта → 404", r.text)

        r = await client.put(
            f"/api/accounts/{acc_id}/anti-shadow", json={**base, "custom": False}
        )
        check(r.status_code == 200, "сброс на общие настройки", r.text)
        check(r.json()["custom"] is False, "custom выключен", r.text)
        r = await client.get(f"/api/accounts/{acc_id}")
        check(r.json()["anti_shadow_custom"] is False, "снова общие лимиты", r.text)

        print("worker")
        r = await client.post(f"/api/accounts/{acc_id}/activate")
        check(r.status_code == 200, "активация аккаунта", r.text)

        r = await client.get("/api/worker/status")
        check(r.status_code == 200, "GET /api/worker/status", r.text)
        check(
            isinstance(r.json()["active_accounts"], list),
            "active_accounts — список id",
            r.text,
        )

        r = await client.post("/api/worker/start")
        check(r.status_code == 200, "POST /api/worker/start", r.text)
        r = await client.get("/api/worker/status")
        check(r.json()["running"] is True, "воркер перешёл в running", r.text)

        r = await client.post("/api/worker/stop")
        check(r.status_code == 200, "POST /api/worker/stop", r.text)
        r = await client.get("/api/worker/status")
        check(r.json()["running"] is False, "воркер остановился", r.text)

        print("lists & series")
        for path in ("/api/leads", "/api/logs", "/api/swipes", "/api/stats/series"):
            r = await client.get(path)
            check(r.status_code == 200, f"GET {path}", r.text)
            check(isinstance(r.json(), list), f"{path} отдаёт список", r.text)

        r = await client.get("/api/leads/999999")
        check(r.status_code == 404, "несуществующий лид → 404", r.text)

        r = await client.get("/api/leads")
        leads = r.json()
        check(isinstance(leads, list), "GET /api/leads список", r.text)
        if leads:
            check("account_label" in leads[0], "карточка чата содержит аккаунт", r.text)
            check("last_message_preview" in leads[0], "карточка чата содержит превью", r.text)

        r = await client.post("/api/leads/999999/messages", json={"text": "hi"})
        check(r.status_code == 404, "отправка в несуществующий чат → 404", r.text)

        r = await client.post("/api/leads/999999/messages", json={"text": "   "})
        check(r.status_code in (400, 404), "пустое сообщение отклоняется", r.text)

        print("uploads")
        r = await client.post(
            "/api/uploads/photo", files={"file": ("bad.txt", b"x", "text/plain")}
        )
        check(r.status_code == 400, "недопустимый формат фото → 400", r.text)

        print("cleanup")
        r = await client.delete(f"/api/templates/{tpl_id}")
        check(r.status_code == 200, "DELETE /api/templates/{id}", r.text)

    print("\nWebSocket")
    from fastapi.testclient import TestClient

    with TestClient(app) as tc:
        with tc.websocket_connect("/api/ws") as ws:
            snap = ws.receive_json()
            check(snap.get("type") == "snapshot", "снимок приходит по WebSocket", str(snap))
            check("stats" in snap and "worker" in snap, "снимок содержит stats и worker", str(snap))
            check(isinstance(snap["accounts"], list), "снимок содержит список аккаунтов", str(snap))

    print(f"\nAPI: все {_checks} проверок пройдены")


if __name__ == "__main__":
    asyncio.run(main())
