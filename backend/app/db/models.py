from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    JSON,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class ProfileTemplate(Base):
    __tablename__ = "profile_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    gender: Mapped[str] = mapped_column(String(16), default="female")
    age: Mapped[int] = mapped_column(Integer, default=22)
    city: Mapped[str] = mapped_column(String(120), default="")
    bio: Mapped[str] = mapped_column(Text, default="")
    looking_for: Mapped[str] = mapped_column(String(32), default="male")
    photos: Mapped[list] = mapped_column(JSON, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    accounts: Mapped[list[TgAccount]] = relationship(back_populates="template")


class TgAccount(Base):
    __tablename__ = "tg_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(32), default="")
    session_path: Mapped[str] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(32), default="idle")
    # idle | connecting | active | shadow | banned | paused
    template_id: Mapped[Optional[int]] = mapped_column(ForeignKey("profile_templates.id"))
    daivinchik_registered: Mapped[bool] = mapped_column(Boolean, default=False)
    profile_complete: Mapped[bool] = mapped_column(Boolean, default=False)
    likes_sent_today: Mapped[int] = mapped_column(Integer, default=0)
    likes_received_today: Mapped[int] = mapped_column(Integer, default=0)
    mutual_today: Mapped[int] = mapped_column(Integer, default=0)
    shadow_score: Mapped[float] = mapped_column(Float, default=0.0)
    last_action_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    last_error: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    template: Mapped[Optional[ProfileTemplate]] = relationship(back_populates="accounts")
    swipes: Mapped[list[SwipeLog]] = relationship(back_populates="account")
    leads: Mapped[list[Lead]] = relationship(back_populates="account")


class FilterRule(Base):
    __tablename__ = "filter_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), default="Default")
    min_age: Mapped[int] = mapped_column(Integer, default=18)
    max_age: Mapped[int] = mapped_column(Integer, default=35)
    cities: Mapped[list] = mapped_column(JSON, default=list)
    require_photo: Mapped[bool] = mapped_column(Boolean, default=True)
    skip_keywords: Mapped[list] = mapped_column(JSON, default=list)
    max_distance_km: Mapped[int] = mapped_column(Integer, default=50)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    offer_text: Mapped[str] = mapped_column(Text, default="")
    offer_link: Mapped[str] = mapped_column(String(512), default="")
    initial_message: Mapped[str] = mapped_column(Text, default="")
    warmup_script: Mapped[list] = mapped_column(JSON, default=list)
    use_ai: Mapped[bool] = mapped_column(Boolean, default=True)
    ai_system_prompt: Mapped[str] = mapped_column(Text, default="")
    offer_delay_hours: Mapped[float] = mapped_column(Float, default=24.0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SwipeLog(Base):
    __tablename__ = "swipe_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("tg_accounts.id"))
    action: Mapped[str] = mapped_column(String(16))  # like | skip | accept_incoming | decline
    profile_name: Mapped[str] = mapped_column(String(120), default="")
    profile_age: Mapped[int] = mapped_column(Integer, default=0)
    profile_city: Mapped[str] = mapped_column(String(120), default="")
    profile_text: Mapped[str] = mapped_column(Text, default="")
    score: Mapped[float] = mapped_column(Float, default=0.0)
    reason: Mapped[str] = mapped_column(String(256), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    account: Mapped[TgAccount] = relationship(back_populates="swipes")


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("tg_accounts.id"))
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id"))
    tg_user_id: Mapped[int] = mapped_column(Integer, default=0)
    tg_username: Mapped[str] = mapped_column(String(120), default="")
    display_name: Mapped[str] = mapped_column(String(120), default="")
    stage: Mapped[str] = mapped_column(String(32), default="matched")
    # matched | warming | offered | converted | ignored | blocked
    contact_shared: Mapped[bool] = mapped_column(Boolean, default=False)
    offer_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    first_contact_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    account: Mapped[TgAccount] = relationship(back_populates="leads")
    messages: Mapped[list[LeadMessage]] = relationship(back_populates="lead")


class LeadMessage(Base):
    __tablename__ = "lead_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id"))
    direction: Mapped[str] = mapped_column(String(8))  # in | out
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    lead: Mapped[Lead] = relationship(back_populates="messages")


class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(120), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SystemSettings(Base):
    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    level: Mapped[str] = mapped_column(String(16), default="info")
    source: Mapped[str] = mapped_column(String(64), default="system")
    message: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
