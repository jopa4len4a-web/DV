"""Quick tests for bot message parser."""
from app.services.bot_parser import (
    is_profile_card,
    parse_profile_card,
    is_mutual_message,
    extract_username,
)

SAMPLE = """Аня, 23
📍 Москва

Люблю путешествия и кофе ☕"""

MUTUAL = "У вас взаимная симпатия! Напишите @ivan_petrov"

assert is_profile_card(SAMPLE)
p = parse_profile_card(SAMPLE)
assert p.name == "Аня" and p.age == 23 and "Москва" in p.city
assert is_mutual_message(MUTUAL)
assert extract_username(MUTUAL) == "ivan_petrov"

from app.services.bot_parser import (
    BTN_CONFIRM_PROFILE,
    BTN_CONFIRM_YES,
    BTN_EDIT_PROFILE,
    BTN_GENDER_F,
    BTN_LANGUAGE_RU,
    BTN_LETS_START,
    BTN_LOOKING_F,
    BTN_LOOKING_M,
    BTN_MY_PROFILE,
    BTN_REGISTER,
    is_ack_button,
    is_bot_error,
    is_info_screen,
    is_language_prompt,
    is_welcome_prompt,
)

assert BTN_MY_PROFILE.search("2 👤 Моя анкета")
assert not BTN_MY_PROFILE.search("1 👀 Смотреть анкеты")
assert BTN_EDIT_PROFILE.search("Изменить анкету")
assert BTN_EDIT_PROFILE.search("Заполнить анкету заново")
assert not BTN_REGISTER.search("Изменить анкету")
assert not BTN_REGISTER.search("1 👀 Смотреть анкеты")
assert BTN_CONFIRM_YES.search("Да")
assert BTN_CONFIRM_YES.search("✅")
assert not BTN_CONFIRM_YES.search("Изменить анкету")
assert not BTN_CONFIRM_PROFILE.search("Изменить анкету")
assert BTN_LANGUAGE_RU.search("🇷🇺 Русский")
assert BTN_LETS_START.search("Давай начнем")
assert BTN_LETS_START.search("🚀 Давай начнём")
assert BTN_LOOKING_M.search("Парни")
assert BTN_LOOKING_F.search("Девушки")
assert BTN_GENDER_F.search("Я девушка")
assert not BTN_GENDER_F.search("Парни")
assert is_language_prompt("Choose your language 👇")
assert is_language_prompt("Выберите язык 👇")
assert is_language_prompt("Выбери язык 👇")
assert is_welcome_prompt("Уже миллионы людей знакомятся в Дайвинчике")
assert is_info_screen(
    "Помните, что в интернете люди могут выдавать себя за других"
)
assert is_ack_button("Ok")
assert is_ack_button("ОК")
assert is_ack_button("Ok ✅")
assert is_ack_button("Скрыть")
assert is_ack_button("Давай начнем")
assert is_ack_button("Мне не интересно")
assert is_ack_button("Понятно")
assert not is_ack_button("Смотреть анкеты")
assert is_bot_error("No such option")
assert is_bot_error("Нет такого варианта")

from app.services.daivinchik_client import DaivinchikClient

assert DaivinchikClient._is_age_prompt("Сколько лет?")
assert DaivinchikClient._is_age_prompt("Сколько тебе лет?")
assert DaivinchikClient._is_name_prompt("Как меня называть?")
assert DaivinchikClient._is_name_prompt("Как тебя зовут?")
assert DaivinchikClient._is_name_prompt("Как мне тебя называть?")
assert DaivinchikClient._is_looking_prompt("Кого показывать?")
assert DaivinchikClient._is_looking_prompt("Кого мне показывать?")
assert not DaivinchikClient._is_looking_prompt(
    "Расскажи о себе и кого хочешь найти, чем предлагаешь заняться"
)
assert DaivinchikClient._is_bio_prompt(
    "Расскажи о себе и кого хочешь найти, чем предлагаешь заняться"
)
assert DaivinchikClient._is_confirm_prompt("Все верно?")
assert DaivinchikClient._is_confirm_prompt("Так выглядит твоя анкета:")
assert DaivinchikClient._is_gender_self_prompt("Ты парень или девушка?")
assert DaivinchikClient._is_gender_self_prompt("Теперь определимся с полом")
assert not DaivinchikClient._is_gender_self_prompt("Кого показывать?")
assert DaivinchikClient._is_age_prompt("Укажи правильный возраст. Только цифры. От 13 до 112")
assert is_ack_button("👌 Ok")
print("All parser tests passed")
