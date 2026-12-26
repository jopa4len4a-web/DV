@echo off
chcp 65001 >nul
title CharmFlow Bot

echo ============================================
echo   CharmFlow — Запуск
echo ============================================
echo.

:: Проверка Python
where python >nul 2>&1
if errorlevel 1 (
    echo [ОШИБКА] Python не найден!
    echo Скачайте: https://www.python.org/downloads/
    echo При установке отметьте "Add Python to PATH"
    pause
    exit /b 1
)

:: Проверка .env
if not exist ".env" (
    if exist ".env.example" (
        copy .env.example .env >nul
        echo [!] Создан .env из примера
        echo [!] ОБЯЗАТЕЛЬНО заполните значения в .env:
        echo     - TELEGRAM_API_ID
        echo     - TELEGRAM_API_HASH
        echo     - ADMIN_BOT_TOKEN
        echo     - ADMIN_TELEGRAM_IDS
        echo.
        echo Откройте .env в блокноте и заполните, потом запустите снова.
        notepad .env
        pause
        exit /b 1
    ) else (
        echo [ОШИБКА] Нет файла .env и .env.example
        pause
        exit /b 1
    )
)

:: Установка зависимостей (только первый раз)
if not exist "backend\venv" (
    echo [1/3] Создаю виртуальное окружение...
    python -m venv backend\venv
    echo [2/3] Устанавливаю зависимости...
    call backend\venv\Scripts\pip install -r backend\requirements.txt -q
    echo [3/3] Готово!
    echo.
) else (
    echo [OK] Виртуальное окружение найдено
)

:: Копируем .env в backend если нужно
copy /y .env backend\.env >nul 2>&1

:: Запуск
echo.
echo Запускаю CharmFlow бота...
echo Управление: через Telegram-бота (@ваш_бот)
echo Нажмите Ctrl+C для остановки
echo ============================================
echo.

cd backend
call venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

pause
