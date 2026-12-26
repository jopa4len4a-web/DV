@echo off
chcp 65001 >nul
title CharmFlow — Установка

echo ============================================
echo   CharmFlow — Первоначальная установка
echo ============================================
echo.

:: Проверка Python
where python >nul 2>&1
if errorlevel 1 (
    echo [ОШИБКА] Python не найден!
    echo.
    echo 1. Скачайте Python 3.11+: https://www.python.org/downloads/
    echo 2. При установке ОБЯЗАТЕЛЬНО отметьте "Add Python to PATH"
    echo 3. Перезапустите этот файл
    echo.
    pause
    exit /b 1
)

for /f "tokens=2 delims= " %%v in ('python --version 2^>^&1') do set PYVER=%%v
echo [OK] Python %PYVER%

:: Создание venv
echo.
echo [1/4] Создаю виртуальное окружение...
if exist "backend\venv" (
    echo       (уже есть, пересоздаю)
    rmdir /s /q backend\venv
)
python -m venv backend\venv
if errorlevel 1 (
    echo [ОШИБКА] Не удалось создать venv
    pause
    exit /b 1
)

:: Установка зависимостей
echo [2/4] Устанавливаю зависимости...
call backend\venv\Scripts\pip install --upgrade pip -q
call backend\venv\Scripts\pip install -r backend\requirements.txt -q
if errorlevel 1 (
    echo [ОШИБКА] Ошибка установки зависимостей
    pause
    exit /b 1
)
echo       Готово!

:: Создание .env
echo [3/4] Настройка конфигурации...
if not exist ".env" (
    copy .env.example .env >nul
    echo       Создан .env — нужно заполнить!
) else (
    echo       .env уже существует
)

:: Создание папок
echo [4/4] Создаю папки...
if not exist "sessions" mkdir sessions
if not exist "uploads" mkdir uploads
if not exist "data" mkdir data

echo.
echo ============================================
echo   Установка завершена!
echo ============================================
echo.
echo Следующие шаги:
echo   1. Откройте .env в блокноте и заполните:
echo      - TELEGRAM_API_ID и TELEGRAM_API_HASH
echo        (получить на https://my.telegram.org)
echo      - ADMIN_BOT_TOKEN
echo        (создать бота через @BotFather)
echo      - ADMIN_TELEGRAM_IDS
echo        (ваш Telegram ID, узнать через @userinfobot)
echo.
echo   2. Запустите start.bat
echo.

set /p OPEN_ENV="Открыть .env для редактирования? (y/n): "
if /i "%OPEN_ENV%"=="y" notepad .env

pause
