import os
import sys

import paramiko

sys.stdout.reconfigure(encoding="utf-8")
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(
    "144.31.151.112",
    username="root",
    password=os.environ["DEPLOY_PASSWORD"],
    allow_agent=False,
    look_for_keys=False,
    timeout=20,
)

cmds = [
    # Force HTTP/1.1 for websocket handshake
    (
        "curl -sS -i -N --http1.1 "
        "-H 'Connection: Upgrade' "
        "-H 'Upgrade: websocket' "
        "-H 'Sec-WebSocket-Version: 13' "
        "-H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' "
        "https://daivinchik.arix.vu/api/ws --max-time 5 2>&1 | head -30"
    ),
    (
        "curl -sS -i -N --http1.1 "
        "-H 'Connection: Upgrade' "
        "-H 'Upgrade: websocket' "
        "-H 'Sec-WebSocket-Version: 13' "
        "-H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' "
        "http://127.0.0.1:8000/api/ws --max-time 5 2>&1 | head -30"
    ),
    (
        "docker exec daivinchik-backend-1 python - <<'PY'\n"
        "from app.main import app\n"
        "for r in app.routes:\n"
        "    p=getattr(r,'path',None)\n"
        "    if p and ('ws' in p or 'health' in p or p.startswith('/api')):\n"
        "        print(type(r).__name__, p)\n"
        "PY"
    ),
]
for cmd in cmds:
    print("=====")
    print(cmd[:120])
    _, o, e = c.exec_command(cmd, timeout=30)
    print(o.read().decode("utf-8", "replace"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR:", err[:500])
c.close()
