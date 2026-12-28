#!/data/data/com.termux/files/usr/bin/bash
# Генерация Telethon .session в Termux → Downloads

set -e

echo "=== Генератор .session для Telethon ==="
echo ""

# Установка зависимостей
pkg install -y python 2>/dev/null || true
pip install telethon 2>/dev/null || true

# Запрос данных
read -p "API ID: " API_ID
read -p "API Hash: " API_HASH
read -p "Имя сессии (без .session): " SESS_NAME

SESS_NAME="${SESS_NAME:-account}"
WORK_DIR="$HOME/session_gen"
mkdir -p "$WORK_DIR"

# Генерация скрипта
cat > "$WORK_DIR/gen.py" << 'PYEOF'
import sys, os, shutil
from telethon.sync import TelegramClient

api_id = int(sys.argv[1])
api_hash = sys.argv[2]
name = sys.argv[3]

sess_path = os.path.join(os.path.dirname(__file__), name)

with TelegramClient(sess_path, api_id, api_hash) as client:
    me = client.get_me()
    phone = me.phone or "unknown"
    print(f"\n✅ Авторизован: {me.first_name} (+{phone})")

src = sess_path + ".session"
downloads = "/storage/emulated/0/Download"
os.makedirs(downloads, exist_ok=True)
dst = os.path.join(downloads, name + ".session")
shutil.copy2(src, dst)
print(f"📁 Сохранено: {dst}")
PYEOF

# Запуск
cd "$WORK_DIR"
python gen.py "$API_ID" "$API_HASH" "$SESS_NAME"

echo ""
echo "Файл в загрузках: ${SESS_NAME}.session"
