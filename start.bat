@echo off
chcp 65001 >nul
title CharmFlow Bot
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
    echo [!] Python не найден, устанавливаю...
    echo.
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
        "$url = (Invoke-RestMethod 'https://endoflife.date/api/python.json')[0].latest; " ^
        "$v = $url; " ^
        "$dl = \"https://www.python.org/ftp/python/$v/python-$v-amd64.exe\"; " ^
        "Write-Host \"Качаю Python $v...\"; " ^
        "Invoke-WebRequest $dl -OutFile \"$env:TEMP\python_setup.exe\" -UseBasicParsing; " ^
        "Write-Host 'Устанавливаю...'; " ^
        "Start-Process \"$env:TEMP\python_setup.exe\" -ArgumentList '/quiet InstallAllUsers=1 PrependPath=1 Include_pip=1' -Wait; " ^
        "Remove-Item \"$env:TEMP\python_setup.exe\" -Force"

    :: Обновляем PATH в текущей сессии
    for /f "tokens=2*" %%a in ('reg query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v Path 2^>nul') do set "SYSPATH=%%b"
    for /f "tokens=2*" %%a in ('reg query "HKCU\Environment" /v Path 2^>nul') do set "USRPATH=%%b"
    set "PATH=!SYSPATH!;!USRPATH!"

    where python >nul 2>&1
    if errorlevel 1 (
        echo [ОШИБКА] Python не установился. Скачайте вручную:
        echo https://www.python.org/downloads/
        pause
        exit /b 1
    )
)
for /f "tokens=2" %%v in ('python --version 2^>^&1') do echo [OK] Python %%v

:: ═══════════════════════════════════════════
::  2. OLLAMA
:: ═══════════════════════════════════════════
where ollama >nul 2>&1
if errorlevel 1 (
    if not exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
        echo.
        echo [!] Ollama не найдена, устанавливаю...
        powershell -NoProfile -ExecutionPolicy Bypass -Command ^
            "Write-Host 'Качаю Ollama...'; " ^
            "Invoke-WebRequest 'https://ollama.com/download/OllamaSetup.exe' -OutFile \"$env:TEMP\OllamaSetup.exe\" -UseBasicParsing; " ^
            "Write-Host 'Устанавливаю (это может занять пару минут)...'; " ^
            "Start-Process \"$env:TEMP\OllamaSetup.exe\" -ArgumentList '/VERYSILENT /NORESTART' -Wait; " ^
            "Remove-Item \"$env:TEMP\OllamaSetup.exe\" -Force"

        :: Добавляем в PATH текущей сессии
        if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
            set "PATH=%LOCALAPPDATA%\Programs\Ollama;!PATH!"
            echo [OK] Ollama установлена
        ) else (
            echo [!] Ollama не установилась автоматически
            echo     Скачайте вручную: https://ollama.com/download
            echo     Потом запустите start.bat снова
            pause
            exit /b 1
        )
    ) else (
        set "PATH=%LOCALAPPDATA%\Programs\Ollama;!PATH!"
    )
) else (
    echo [OK] Ollama найдена
)

:: Запуск Ollama сервера если не запущен
tasklist /fi "imagename eq ollama.exe" 2>nul | find /i "ollama.exe" >nul
if errorlevel 1 (
    echo [*] Запускаю Ollama сервер...
    start /b "" ollama serve >nul 2>&1
    timeout /t 3 /nobreak >nul
)

:: Проверяем есть ли модель
ollama list 2>nul | find /i "llama3.2" >nul
if errorlevel 1 (
    echo [*] Качаю модель llama3.2 (это займёт ~2 ГБ)...
    ollama pull llama3.2
    if errorlevel 1 (
        echo [!] Не удалось скачать модель. Проверьте интернет.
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

:: Проверяем заполнены ли ключевые поля
if "!NEED_SETUP!"=="0" (
    for /f "tokens=1,2 delims==" %%a in (.env) do (
        if "%%a"=="TELEGRAM_API_ID" if "%%b"=="" set "NEED_SETUP=1"
        if "%%a"=="TELEGRAM_API_ID" if "%%b"=="12345678" set "NEED_SETUP=1"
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
    echo Нужно заполнить 4 значения. Следуйте инструкциям.
    echo.

    :: TELEGRAM_API_ID
    echo --- Telegram API ---
    echo Перейдите на https://my.telegram.org
    echo   ^> API development tools ^> Создайте приложение
    echo   ^> Скопируйте App api_id и App api_hash
    echo.
    set /p "TG_API_ID=Введите TELEGRAM_API_ID (цифры): "
    set /p "TG_API_HASH=Введите TELEGRAM_API_HASH: "

    :: ADMIN BOT
    echo.
    echo --- Админ-бот ---
    echo Откройте @BotFather в Telegram
    echo   ^> /newbot ^> дайте имя ^> скопируйте токен
    echo.
    set /p "BOT_TOKEN=Введите токен бота: "

    :: ADMIN ID
    echo.
    echo --- Ваш Telegram ID ---
    echo Откройте @userinfobot в Telegram ^> /start
    echo   ^> Скопируйте ваш Id (цифры)
    echo.
    set /p "ADMIN_ID=Введите ваш Telegram ID: "

    :: Записываем в .env
    powershell -NoProfile -Command ^
        "$c = Get-Content '.env' -Raw; " ^
        "$c = $c -replace 'TELEGRAM_API_ID=.*', 'TELEGRAM_API_ID=!TG_API_ID!'; " ^
        "$c = $c -replace 'TELEGRAM_API_HASH=.*', 'TELEGRAM_API_HASH=!TG_API_HASH!'; " ^
        "$c = $c -replace 'ADMIN_BOT_TOKEN=.*', 'ADMIN_BOT_TOKEN=!BOT_TOKEN!'; " ^
        "$c = $c -replace 'ADMIN_TELEGRAM_IDS=.*', 'ADMIN_TELEGRAM_IDS=!ADMIN_ID!'; " ^
        "$c | Set-Content '.env' -NoNewline"

    echo.
    echo [OK] Настройки сохранены в .env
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
    echo [OK] Зависимости установлены
) else (
    echo [OK] Виртуальное окружение готово
)

:: Копируем .env в backend
copy /y .env backend\.env >nul 2>&1

:: Создаём папки
if not exist "sessions" mkdir sessions
if not exist "uploads" mkdir uploads
if not exist "data" mkdir data

:: ═══════════════════════════════════════════
::  5. ЗАПУСК
:: ═══════════════════════════════════════════
echo.
echo ============================================
echo   Всё готово! Запускаю CharmFlow...
echo   Управление: через вашего Telegram-бота
echo   Остановка: Ctrl+C
echo ============================================
echo.

cd backend
call venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

pause
