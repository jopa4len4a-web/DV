# CharmFlow — локальный запуск бэкенда и панели
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not (Test-Path "$root\.env")) {
    Write-Host "Нет файла .env — копирую из .env.example" -ForegroundColor Yellow
    Copy-Item "$root\.env.example" "$root\.env"
    Write-Host "Заполните TELEGRAM_API_ID и TELEGRAM_API_HASH в .env, затем запустите снова." -ForegroundColor Yellow
    exit 1
}

# Два инстанса Next ломают общий кэш .next, поэтому освобождаем порты заранее.
foreach ($port in 8000, 3000) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($procId in ($conns | Select-Object -ExpandProperty OwningProcess -Unique)) {
        Write-Host "Освобождаю порт $port (PID $procId)" -ForegroundColor DarkGray
        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
    }
}

if (-not (Test-Path "$root\frontend\node_modules")) {
    Write-Host "Устанавливаю зависимости панели..." -ForegroundColor Cyan
    Push-Location "$root\frontend"
    npm install
    Pop-Location
}

Write-Host "Запускаю бэкенд на :8000..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\backend'; python -m uvicorn app.main:app --reload --port 8000"

Start-Sleep -Seconds 3

Write-Host "Запускаю панель на :3000..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\frontend'; npm run dev"

Write-Host ""
Write-Host "Готово. Панель: http://localhost:3000" -ForegroundColor Green
Write-Host "API:           http://127.0.0.1:8000/health" -ForegroundColor Green
