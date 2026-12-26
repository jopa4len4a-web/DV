"""Parse Leonardo Daivinchik (@leomatchbot) message formats."""
from __future__ import annotations

import re

from dataclasses import dataclass


@dataclass
class ParsedProfile:
    name: str = ""
    age: int = 0
    city: str = ""
    bio: str = ""
    has_photo: bool = True
    raw_text: str = ""

# Typical card: "Аня, 23\n📍 Москва\n\nТекст био"
_NAME_AGE = re.compile(
    r"^([A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё\-]+)\s*,\s*(\d{1,2})\b",
    re.M,
)
_AGE_ONLY = re.compile(r"\b(\d{2})\s*(?:лет|года|г\.?)\b", re.I)
_CITY = re.compile(r"(?:📍|🏙|город)[:\s]*([^\n]+)", re.I)
_DISTANCE = re.compile(r"📍\s*(\d+)\s*км", re.I)
_USERNAME = re.compile(r"@([A-Za-z0-9_]{4,32})")
_MUTUAL = re.compile(
    r"взаимн|контакт|match|💞|поздрав|открыт|можете\s+писать|напиши\s+ему|напиши\s+ей",
    re.I,
)
_INCOMING = re.compile(
    r"симпати|лайкнули|нравиш|входящ|💌|💝|отклик|хотят\s+познаком",
    re.I,
)
_CAPTCHA = re.compile(
    r"captcha|капч|robot|бот\?|вериф|verif|отправьте\s+вериф|пришлите\s+вериф|"
    r"подтвердите\s+что\s+вы|prove\s+you",
    re.I,
)
_RATE_LIMIT = re.compile(r"слишком\s+много|подожди|too\s+many|лимит|замедли", re.I)
_SHADOW = re.compile(
    r"shadow\s*ban|в\s+тени|затен[её]н|аккаунт\s+(?:временно\s+)?ограничен|"
    r"вы\s+заблокирован|доступ\s+ограничен|banned|ban\s+hammer",
    re.I,
)
_EMPTY_FEED = re.compile(r"нет\s+анкет|закончились|попробуй\s+позже|empty", re.I)
_MAIN_MENU = re.compile(
    r"смотреть\s+анкет|заполнить\s+анкету\s+заново|изменить\s+фото|изменить\s+текст|"
    r"активируй\s+premium",
    re.I,
)
_OWN_PREVIEW = re.compile(r"так\s+выглядит\s+твоя\s+анкета|все\s+верно\?", re.I)

# Button text patterns — только эмодзи свайпа, без «нет/далее»
BTN_LIKE = re.compile(r"^(?:\s*)?(?:❤|❤️|💚|💙|💘|💕|😍)(?:\s*)$|лайк", re.I)
BTN_DISLIKE = re.compile(r"^(?:\s*)?(?:👎|💔|🚫)(?:\s*)$|дизлайк|пропустить", re.I)
BTN_ACCEPT = re.compile(r"❤|❤️|💞|принят|взаим|match", re.I)
BTN_DECLINE = re.compile(r"👎|💔|проп|skip|дизлайк", re.I)
BTN_MENU_FEED = re.compile(r"^(?:\s*)?1(?:\s|🚀|$)|смотреть\s+анкет|👀|🔍", re.I)
BTN_MENU_INCOMING = re.compile(r"^(?:\s*)?2(?:\s|$)|симпати|входящ|лайкнули|💌", re.I)
# Не матчить «Изменить анкету» / «Смотреть анкеты» — только создание/регистрация
BTN_REGISTER = re.compile(
    r"регистрац|создать\s+анкет|заполнить\s+анкет|📝|✏\s*создать|\bзаново\b",
    re.I,
)
BTN_MY_PROFILE = re.compile(r"моя\s+анкет|мой\s+профиль|личн(ый|ая)\s+кабинет|👤", re.I)
BTN_EDIT_PROFILE = re.compile(
    r"измен\w*\s+(анкет|фото|профил)|заполнить\s+анкет|заново|редактир",
    re.I,
)
# Только «Да» / подтверждение — НИКОГДА «Изменить…»
BTN_CONFIRM_YES = re.compile(
    r"^(?:\s*[✅👌]*\s*)?(?:да|yes|верно|вс[её]\s+верно|подтверд|конечно|сохранить)\s*[✅👌]*\s*$|"
    r"^✅$",
    re.I,
)
BTN_CONFIRM_PROFILE = re.compile(
    r"^(?:\s*[✅👌]*\s*)?(?:да|yes|верно|вс[её]\s+верно|вс[её]\s+ок|правильно|сохранить|подтверд)\s*[✅👌]*\s*$|"
    r"^✅$",
    re.I,
)
BTN_GENDER_F = re.compile(r"я\s+девуш|девушк[аи]\s*$|♀|👩", re.I)
BTN_GENDER_M = re.compile(r"я\s+парень|парень\s*$|♂|👨", re.I)
# Только варианты «кого показывать», не «Я парень/девушка»
BTN_LOOKING_M = re.compile(r"^(?:\s*[👨👦]*\s*)?парн(?:и|ей)?\s*$", re.I)
BTN_LOOKING_F = re.compile(r"^(?:\s*[👩👧]*\s*)?девуш(?:ки|ек)?\s*$", re.I)
BTN_LOOKING_ALL = re.compile(r"^(?:\s*)?(всех|неважно|everyone|both)\s*$", re.I)
BTN_DONE = re.compile(r"готов|сохран|✅|go\b|поехали|далее", re.I)
BTN_LANGUAGE_RU = re.compile(r"русск|russian|🇷🇺", re.I)
BTN_LANGUAGE_EN = re.compile(r"english|🇬🇧|🇺🇸", re.I)
BTN_LETS_START = re.compile(
    r"давай\s+начн[её]м|начн[её]м|let'?s\s+start|get\s+started|🚀",
    re.I,
)
# Информационные экраны: просто подтвердить / закрыть / пропустить
BTN_ACK = re.compile(
    r"(?:"
    r"давай\s+начн[её]м|начн[её]м|let'?s\s+start|get\s+started|"
    r"\bok(?:ay)?\b|\bок\b|хорошо|понятно|ясно|понял|got\s+it|"
    r"скрыть|hide|закрыть|close|"
    r"мне\s+не\s+интересн|not\s+interested|"
    r"пропустить|skip|продолжить|continue|далее|"
    r"согласен|принимаю|accept|"
    r"✅|🚀"
    r")",
    re.I,
)
ACK_FALLBACK_TEXTS = (
    "Ok",
    "ОК",
    "OK",
    "Скрыть",
    "Давай начнем",
    "Давай начнём",
    "Мне не интересно",
    "Понятно",
    "Хорошо",
    "Продолжить",
)
_LANGUAGE = re.compile(
    r"choose\s+your\s+language|выбер(ите|и)?\s+язык|select\s+language",
    re.I,
)
_INFO_SCREEN = re.compile(
    r"помните|в\s+интернете|выдава\w*\s+себя|мошенник|осторожн|"
    r"правила|важно|внимание|disclaimer|safety|безопасн|"
    r"не\s+передавайте|не\s+присыл|персональн|"
    r"миллион\w*\s+люд|знакомят\w*\s+в\s+дайвинчик|"
    r"dating\s+in\s+daivinchik|people\s+can\s+pretend|"
    r"не\s+верьте|проверяйте|предупрежд|интернет\w*\s+люд",
    re.I,
)
_BOT_ERROR = re.compile(r"no\s+such\s+option|нет\s+так(ой|ого)\s+вариант|неверный\s+выбор|invalid\s+option", re.I)


def parse_profile_card(text: str) -> ParsedProfile:
    p = ParsedProfile(raw_text=text)
    nm = _NAME_AGE.search(text)
    if nm:
        p.name = nm.group(1)
        p.age = int(nm.group(2))
    else:
        am = _AGE_ONLY.search(text)
        if am:
            p.age = int(am.group(1))
    cm = _CITY.search(text)
    if cm:
        p.city = cm.group(1).strip().rstrip(",.")
    p.bio = text.strip()
    p.has_photo = not re.search(r"без\s+фото|no\s+photo", text, re.I)
    if re.search(r"📷|🖼|📸|photo", text, re.I):
        p.has_photo = True
    return p


def extract_username(text: str) -> str:
    m = _USERNAME.search(text or "")
    return m.group(1) if m else ""


def detect_signal(text: str) -> str | None:
    t = text or ""
    if _CAPTCHA.search(t):
        return "captcha"
    if _RATE_LIMIT.search(t):
        return "rate_limit"
    if _SHADOW.search(t):
        return "shadow"
    if _EMPTY_FEED.search(t):
        return "empty_feed"
    return None


def is_mutual_message(text: str) -> bool:
    return bool(_MUTUAL.search(text or ""))


def is_incoming_prompt(text: str) -> bool:
    return bool(_INCOMING.search(text or ""))


def is_profile_card(text: str) -> bool:
    if not text or len(text) < 8:
        return False
    if is_incoming_prompt(text) or is_mutual_message(text):
        return False
    if is_language_prompt(text) or is_info_screen(text):
        return False
    if _MAIN_MENU.search(text) or _OWN_PREVIEW.search(text):
        return False
    # "Имя, 23, Город – био" или классическая карточка
    if _NAME_AGE.search(text):
        return True
    if _AGE_ONLY.search(text) or "📍" in text:
        return True
    return False


def is_main_menu(text: str) -> bool:
    return bool(_MAIN_MENU.search(text or ""))


def is_verification_prompt(text: str) -> bool:
    t = (text or "").lower()
    return bool(
        re.search(r"вериф|verif|отправьте\s+вериф|пришлите\s+фото\s+с\s+листом", t)
    )


def is_language_prompt(text: str) -> bool:
    return bool(_LANGUAGE.search(text or ""))


def is_info_screen(text: str) -> bool:
    """Приветствие, предупреждения, дисклеймеры — жмём Ok / Скрыть / Давай начнем."""
    return bool(_INFO_SCREEN.search(text or ""))


def is_welcome_prompt(text: str) -> bool:
    """Совместимость со старым именем — теперь часть info-экранов."""
    return is_info_screen(text)


def is_bot_error(text: str) -> bool:
    return bool(_BOT_ERROR.search(text or ""))


def is_ack_button(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    # «Ok», «👌 Ok», «ОК ✅»
    if re.fullmatch(r"[✅👍👌]*\s*(?:ok(?:ay)?|ок)\s*[✅👍👌]*", t, re.I):
        return True
    return bool(BTN_ACK.search(t))


def wants_male(looking_for: str) -> bool:
    v = (looking_for or "").strip().lower()
    if not v:
        return True
    if v.startswith("f") or "дев" in v or "жен" in v or "girl" in v:
        return False
    return v.startswith("m") or "пар" in v or "муж" in v or "boy" in v or "guy" in v


def wants_female_gender(gender: str) -> bool:
    v = (gender or "").strip().lower()
    return v.startswith("f") or "жен" in v or "дев" in v or "girl" in v
