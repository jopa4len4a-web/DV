"""Warm-up dialog and offer conversion for matched leads."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Campaign, Lead, LeadMessage
from app.services.daivinchik_client import DaivinchikClient
from app.services.humanizer import human_delay, typing_delay
from app.services.llm import dialog_llm


def _norm_username(username: str) -> str:
    return (username or "").lstrip("@").lower()


class LeadHandler:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.settings = get_settings()

    async def get_campaign(self, campaign_id: int | None) -> Campaign | None:
        if not campaign_id:
            r = await self.db.execute(
                select(Campaign).where(Campaign.is_active.is_(True)).limit(1)
            )
            return r.scalar_one_or_none()
        r = await self.db.execute(select(Campaign).where(Campaign.id == campaign_id))
        return r.scalar_one_or_none()

    async def get_or_create_lead(
        self,
        account_id: int,
        tg_user_id: int,
        username: str,
        display_name: str = "",
        campaign_id: int | None = None,
    ) -> Lead:
        uname = _norm_username(username)
        lead: Lead | None = None

        if tg_user_id:
            r = await self.db.execute(
                select(Lead).where(Lead.account_id == account_id, Lead.tg_user_id == tg_user_id)
            )
            lead = r.scalar_one_or_none()

        if not lead and uname:
            r = await self.db.execute(
                select(Lead).where(
                    Lead.account_id == account_id,
                    Lead.tg_username == uname,
                )
            )
            lead = r.scalar_one_or_none()

        if lead:
            if tg_user_id and lead.tg_user_id == 0:
                lead.tg_user_id = tg_user_id
            if uname and not lead.tg_username:
                lead.tg_username = uname
            return lead

        lead = Lead(
            account_id=account_id,
            campaign_id=campaign_id,
            tg_user_id=tg_user_id or 0,
            tg_username=uname,
            display_name=display_name or uname or str(tg_user_id),
            stage="matched",
            contact_shared=True,
        )
        self.db.add(lead)
        await self.db.flush()
        return lead

    async def send_initial_message(
        self,
        client: DaivinchikClient,
        account_id: int,
        lead: Lead,
        campaign_id: int | None = None,
    ) -> str | None:
        """Отправляет первое сообщение при взаимном лайке, если настроено в кампании."""
        campaign = await self.get_campaign(lead.campaign_id or campaign_id)
        if not campaign:
            return None

        # Берём initial_message из кампании; если пусто — не пишем первым
        text = (getattr(campaign, "initial_message", "") or "").strip()
        if not text:
            return None

        await human_delay(10, 60)
        await typing_delay(text)
        uid = lead.tg_user_id
        await client.send_dm(uid, text, username=lead.tg_username)
        self.db.add(LeadMessage(lead_id=lead.id, direction="out", text=text))
        lead.message_count = (lead.message_count or 0) + 1
        if lead.first_contact_at is None:
            lead.first_contact_at = datetime.now(timezone.utc)
        lead.stage = "warming"
        await self.db.flush()
        return text

    async def handle_incoming_dm(
        self,
        client: DaivinchikClient,
        account_id: int,
        tg_user_id: int,
        username: str,
        text: str,
        campaign_id: int | None = None,
    ) -> str | None:
        if not text.strip():
            return None

        lead = await self.get_or_create_lead(
            account_id, tg_user_id, username, campaign_id=campaign_id
        )
        self.db.add(LeadMessage(lead_id=lead.id, direction="in", text=text))
        lead.message_count += 1

        # Запоминаем время первого входящего сообщения
        if lead.first_contact_at is None:
            lead.first_contact_at = datetime.now(timezone.utc)

        campaign = await self.get_campaign(lead.campaign_id or campaign_id)
        history = await self._history(lead.id)
        history.append({"role": "user", "text": text})

        # Оффер по времени: проверяем прошло ли offer_delay_hours с первого контакта
        delay_hours = (campaign.offer_delay_hours if campaign else None) or self.settings.offer_delay_hours
        elapsed = 0.0
        if lead.first_contact_at:
            fc = lead.first_contact_at
            if fc.tzinfo is None:
                fc = fc.replace(tzinfo=timezone.utc)
            elapsed = (datetime.now(timezone.utc) - fc).total_seconds() / 3600.0
        send_offer = (
            elapsed >= delay_hours
            and lead.stage not in ("converted", "offered")
        )

        if send_offer and campaign:
            reply = campaign.offer_text or dialog_llm._fallback(history, "offer")
            if campaign.offer_link and campaign.offer_link not in reply:
                reply = f"{reply}\n{campaign.offer_link}"
            lead.offer_sent = True
            lead.stage = "converted"
        elif campaign and not campaign.use_ai and campaign.warmup_script:
            idx = min(lead.message_count - 1, len(campaign.warmup_script) - 1)
            reply = campaign.warmup_script[max(0, idx)]
            if lead.stage == "matched":
                lead.stage = "warming"
        else:
            stage = "offer" if send_offer else "warmup"
            reply = await dialog_llm.generate_reply(
                history,
                system_prompt=campaign.ai_system_prompt if campaign else "",
                stage=stage,
            )
            if send_offer:
                lead.offer_sent = True
                lead.stage = "converted"
            elif lead.stage == "matched":
                lead.stage = "warming"

        await human_delay(8, 45)
        await typing_delay(reply)
        await client.send_dm(tg_user_id, reply, username=lead.tg_username)
        self.db.add(LeadMessage(lead_id=lead.id, direction="out", text=reply))
        await self.db.flush()
        return reply

    async def _history(self, lead_id: int) -> list[dict[str, str]]:
        r = await self.db.execute(
            select(LeadMessage)
            .where(LeadMessage.lead_id == lead_id)
            .order_by(LeadMessage.created_at)
        )
        rows = r.scalars().all()
        return [
            {"role": "user" if m.direction == "in" else "assistant", "text": m.text}
            for m in rows
        ]
