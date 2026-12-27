@echo off
chcp 65001 >nul
title CharmFlow — Запуск
setlocal enabledelayedexpansion

echo ============================================
echo   CharmFlow — Автозапуск
echo ============================================
echo.

:: ═══════════════════════════════════════════
::  1. PYTHON
:: ═══════════════════════════════════════════
where python >nul 2>&1
if errorlevel 1 (
    echo [!] Python не найден. Скачайте: https://www.python.org/downloads/
    echo     Поставьте галочку "Add to PATH" при установке!
    pause
    exit /b 1
)
for /f "tokens=2" %%v in ('python --version 2^>^&1') do echo [OK] Python %%v

:: ═══════════════════════════════════════════
::  2. OLLAMA
:: ═══════════════════════════════════════════
set "OLLAMA_FOUND=0"
where ollama >nul 2>&1 && set "OLLAMA_FOUND=1"

if "!OLLAMA_FOUND!"=="0" (
    set "OLLAMA_DIR="
    if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_DIR=%LOCALAPPDATA%\Programs\Ollama"
    if exist "%USERPROFILE%\AppData\Local\Programs\Ollama\ollama.exe" set "OLLAMA_DIR=%USERPROFILE%\AppData\Local\Programs\Ollama"
    if exist "C:\Users\Administrator\AppData\Local\Programs\Ollama\ollama.exe" set "OLLAMA_DIR=C:\Users\Administrator\AppData\Local\Programs\Ollama"
    if exist "%ProgramFiles%\Ollama\ollama.exe" set "OLLAMA_DIR=%ProgramFiles%\Ollama"
    if exist "C:\Ollama\ollama.exe" set "OLLAMA_DIR=C:\Ollama"

    if defined OLLAMA_DIR (
        echo [*] Ollama найдена: !OLLAMA_DIR!
        set "PATH=!OLLAMA_DIR!;!PATH!"
        set "OLLAMA_FOUND=1"
    )
)

if "!OLLAMA_FOUND!"=="0" (
    echo.
    echo [!] Ollama не найдена, качаю установщик...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest 'https://ollama.com/download/OllamaSetup.exe' -OutFile '%TEMP%\OllamaSetup.exe' -UseBasicParsing"

    if not exist "%TEMP%\OllamaSetup.exe" (
        echo [ОШИБКА] Не удалось скачать.
        echo Скачайте вручную: https://ollama.com/download
        pause
        exit /b 1
    )

    echo [*] Запускаю установщик Ollama...
    echo     Установите, затем нажмите любую клавишу здесь.
    start "" "%TEMP%\OllamaSetup.exe"
    pause >nul
    del "%TEMP%\OllamaSetup.exe" >nul 2>&1

    for /f "tokens=2*" %%a in ('reg query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v Path 2^>nul') do set "SYSPATH=%%b"
    for /f "tokens=2*" %%a in ('reg query "HKCU\Environment" /v Path 2^>nul') do set "USRPATH=%%b"
    set "PATH=!SYSPATH!;!USRPATH!"

    where ollama >nul 2>&1
    if errorlevel 1 (
        echo [ОШИБКА] Ollama не найдена после установки.
        echo Перезапустите start.bat
        pause
        exit /b 1
    )
    echo [OK] Ollama установлена
) else (
    echo [OK] Ollama найдена
)

:: Запуск Ollama сервера если не запущен
tasklist /fi "imagename eq ollama.exe" 2>nul | find /i "ollama.exe" >nul
if errorlevel 1 (
    echo [*] Запускаю Ollama сервер...
    start "" ollama serve
    timeout /t 5 /nobreak >nul
)

:: Проверяем есть ли модель
ollama list 2>nul | find /i "llama3.2" >nul
if errorlevel 1 (
    echo [*] Качаю модель llama3.2 (~2 ГБ, подождите)...
    ollama pull llama3.2
    if errorlevel 1 (
        echo [!] Не удалось скачать модель.
        echo     Можно скачать позже: ollama pull llama3.2
    ) else (
        echo [OK] Модель llama3.2 готова
    )
) else (
    echo [OK] Модель llama3.2 есть
)

:: ═══════════════════════════════════════════
::  3. .ENV — первая настройка
:: ═══════════════════════════════════════════
set "NEED_SETUP=0"

if not exist ".env" (
    if exist ".env.example" (
        copy .env.example .env >nul
    ) else (
        echo [ОШИБКА] Нет .env.example
        pause
        exit /b 1
    )
    set "NEED_SETUP=1"
)

if "!NEED_SETUP!"=="0" (
    for /f "usebackq tokens=1,2 delims==" %%a in (".env") do (
        if "%%a"=="TELEGRAM_API_ID" if "%%b"=="" set "NEED_SETUP=1"
        if "%%a"=="ADMIN_BOT_TOKEN" if "%%b"=="" set "NEED_SETUP=1"
        if "%%a"=="ADMIN_TELEGRAM_IDS" if "%%b"=="" set "NEED_SETUP=1"
    )
)

if "!NEED_SETUP!"=="1" (
    echo.
    echo ============================================
    echo   Первоначальная настройка
    echo ============================================
    echo.

    echo --- Telegram API ---
    echo Перейдите на https://my.telegram.org
    echo   ^> API development tools ^> Создайте приложение
    echo.
    set /p "TG_API_ID=TELEGRAM_API_ID (цифры): "
    set /p "TG_API_HASH=TELEGRAM_API_HASH: "

    echo.
    echo --- Админ-бот ---
    echo @BotFather ^> /newbot ^> скопируйте токен
    echo.
    set /p "BOT_TOKEN=Токен бота: "

    echo.
    echo --- Ваш Telegram ID ---
    echo @userinfobot ^> /start ^> скопируйте Id
    echo.
    set /p "ADMIN_ID=Ваш Telegram ID: "

    powershell -NoProfile -Command ^
        "$c = Get-Content '.env' -Raw -Encoding UTF8; " ^
        "$c = $c -replace 'TELEGRAM_API_ID=.*', 'TELEGRAM_API_ID=!TG_API_ID!'; " ^
        "$c = $c -replace 'TELEGRAM_API_HASH=.*', 'TELEGRAM_API_HASH=!TG_API_HASH!'; " ^
        "$c = $c -replace 'ADMIN_BOT_TOKEN=.*', 'ADMIN_BOT_TOKEN=!BOT_TOKEN!'; " ^
        "$c = $c -replace 'ADMIN_TELEGRAM_IDS=.*', 'ADMIN_TELEGRAM_IDS=!ADMIN_ID!'; " ^
        "[IO.File]::WriteAllText('.env', $c)"

    echo.
    echo [OK] Настройки сохранены
)

:: ═══════════════════════════════════════════
::  4. VENV + ЗАВИСИМОСТИ
:: ═══════════════════════════════════════════
if not exist "backend\venv" (
    echo.
    echo [*] Создаю виртуальное окружение...
    python -m venv backend\venv
    echo [*] Устанавливаю зависимости...
    call backend\venv\Scripts\pip install --upgrade pip -q 2>nul
    call backend\venv\Scripts\pip install -r backend\requirements.txt -q
    call backend\venv\Scripts\pip install pystray Pillow -q
    echo [OK] Зависимости установлены
) else (
    echo [OK] Виртуальное окружение готово
    :: Доставляем pystray если не стоит
    backend\venv\Scripts\python -c "import pystray" >nul 2>&1
    if errorlevel 1 (
        echo [*] Доставляю pystray + Pillow...
        call backend\venv\Scripts\pip install pystray Pillow -q
    )
)

:: Копируем .env в backend
copy /y .env backend\.env >nul 2>&1

:: Создаём папки
if not exist "sessions" mkdir sessions
if not exist "uploads" mkdir uploads
if not exist "data" mkdir data

:: ═══════════════════════════════════════════
::  5. ЗАПУСК В ТРЕЙ
:: ═══════════════════════════════════════════
echo.
echo [OK] Запускаю CharmFlow в трей...
echo     Иконка появится в области уведомлений.
echo     Правый клик — меню (панель, перезапуск, выход).

:: pythonw запускает без консольного окна
start "" backend\venv\Scripts\pythonw.exe backend\tray_launcher.py

:: Даём секунду чтобы процесс стартовал, потом закрываем это окно
timeout /t 2 /nobreak >nul
exit
