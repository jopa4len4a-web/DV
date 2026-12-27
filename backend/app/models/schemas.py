from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class ProfileTemplateIn(BaseModel):
    name: str
    gender: str = "female"
    age: int = 22
    city: str = ""
    bio: str = ""
    looking_for: str = "male"
    photos: list[str] = Field(default_factory=list)
    is_active: bool = True


class TemplateAccountOut(BaseModel):
    id: int
    label: str
    phone: str = ""
    status: str = ""
    daivinchik_registered: bool = False


class ProfileApplyOut(BaseModel):
    account_id: int
    label: str = ""
    ok: bool = False
    skipped: bool = False
    error: str = ""


class ProfileTemplateOut(ProfileTemplateIn):
    id: int
    created_at: datetime
    bound_accounts: list[TemplateAccountOut] = Field(default_factory=list)
    applied: list[ProfileApplyOut] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class TemplateBindIn(BaseModel):
    account_id: int


class TgAccountIn(BaseModel):
    label: str
    phone: str = ""
    session_path: str
    template_id: Optional[int] = None


class TgAccountOut(TgAccountIn):
    id: int
    status: str
    daivinchik_registered: bool
    profile_complete: bool
    likes_sent_today: int
    likes_received_today: int
    mutual_today: int
    shadow_score: float
    last_error: str
    last_action_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class TelegramProfileOut(BaseModel):
    user_id: int = 0
    username: str = ""
    first_name: str = ""
    last_name: str = ""
    phone: str = ""
    photo_url: str = ""
    about: str = ""
    last_online_at: Optional[str] = None


class TelegramNameIn(BaseModel):
    first_name: str
    last_name: str = ""
    about: Optional[str] = None


class LoginStartIn(BaseModel):
    label: str
    phone: str


class LoginStartOut(BaseModel):
    login_id: str
    phone: str
    phone_masked: str
    code_length: int = 5


class LoginVerifyIn(BaseModel):
    login_id: str
    code: str = ""
    password: str = ""


class LoginPasswordIn(BaseModel):
    login_id: str
    password: str


class LoginVerifyOut(BaseModel):
    ok: bool = True
    needs_password: bool = False
    account: Optional[TgAccountOut] = None


class AccountSwipeOut(BaseModel):
    id: int
    action: str
    profile_name: str
    score: float
    reason: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AccountLeadOut(BaseModel):
    id: int
    display_name: str
    tg_username: str
    stage: str
    message_count: int
    updated_at: datetime

    model_config = {"from_attributes": True}


class AccountDetailOut(TgAccountOut):
    last_ping_at: Optional[str] = None
    telegram: Optional[TelegramProfileOut] = None
    telegram_error: str = ""
    template: Optional[ProfileTemplateOut] = None
    leads_total: int = 0
    leads_warming: int = 0
    leads_converted: int = 0
    swipes_likes: int = 0
    swipes_skips: int = 0
    swipes_incoming: int = 0
    recent_swipes: list[AccountSwipeOut] = Field(default_factory=list)
    recent_leads: list[AccountLeadOut] = Field(default_factory=list)
    anti_shadow_custom: bool = False
    anti_shadow: Optional[AntiShadowConfig] = None


class AcceptLikesOut(BaseModel):
    ok: bool = True
    accepted: int = 0
    mutual: int = 0
    stopped_reason: str = ""


class FilterRuleIn(BaseModel):
    name: str = "Default"
    min_age: int = 18
    max_age: int = 35
    cities: list[str] = Field(default_factory=list)
    require_photo: bool = True
    skip_keywords: list[str] = Field(default_factory=list)
    max_distance_km: int = 50
    is_active: bool = True


class FilterRuleOut(FilterRuleIn):
    id: int

    model_config = {"from_attributes": True}


class CampaignIn(BaseModel):
    name: str
    offer_text: str = ""
    offer_link: str = ""
    initial_message: str = ""
    warmup_script: list[str] = Field(default_factory=list)
    use_ai: bool = True
    ai_system_prompt: str = ""
    offer_delay_hours: float = 24.0
    is_active: bool = True


class CampaignOut(CampaignIn):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class LeadOut(BaseModel):
    id: int
    account_id: int
    campaign_id: Optional[int]
    tg_user_id: int
    tg_username: str
    display_name: str
    stage: str
    contact_shared: bool
    offer_sent: bool
    message_count: int
    created_at: datetime
    updated_at: datetime
    account_label: str = ""
    account_phone: str = ""
    last_message_preview: str = ""
    last_message_at: Optional[datetime] = None
    last_message_direction: str = ""

    model_config = {"from_attributes": True}


class DashboardStats(BaseModel):
    accounts_total: int
    accounts_active: int
    likes_sent_today: int
    likes_received_today: int
    mutual_today: int
    leads_total: int
    leads_warming: int
    leads_converted: int
    shadow_warnings: int


class AntiShadowConfig(BaseModel):
    max_likes_per_hour: int
    max_likes_per_day: int
    max_incoming_per_hour: int
    swipe_delay_min_sec: float
    swipe_delay_max_sec: float
    session_break_min_sec: float
    session_break_max_sec: float
    daily_active_hours: str


class AccountAntiShadowIn(AntiShadowConfig):
    custom: bool = False


class AccountAntiShadowOut(AntiShadowConfig):
    custom: bool = False


class WorkerStatus(BaseModel):
    running: bool
    active_accounts: list[int]
    last_tick: Optional[datetime]
    message: str


class ActivityLogOut(BaseModel):
    id: int
    level: str
    source: str
    message: str
    meta: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class LeadMessageOut(BaseModel):
    id: int
    direction: str
    text: str
    created_at: datetime

    model_config = {"from_attributes": True}


class LeadDetailOut(LeadOut):
    messages: list[LeadMessageOut] = Field(default_factory=list)
    account_session: str = ""
    messages_in: int = 0
    messages_out: int = 0


class LeadSendIn(BaseModel):
    text: str


class SwipeSeriesPoint(BaseModel):
    hour: str
    likes: int
    skips: int
    incoming: int
