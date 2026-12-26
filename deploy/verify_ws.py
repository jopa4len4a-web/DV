import json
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
# Use python on server to briefly open websocket
script = r"""
import asyncio, json
try:
    import websockets
except ImportError:
    import subprocess, sys
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', 'websockets'])
    import websockets

async def main():
    uri = 'wss://daivinchik.arix.vu/api/ws'
    async with websockets.connect(uri, open_timeout=10) as ws:
        msg = await asyncio.wait_for(ws.recv(), timeout=10)
        data = json.loads(msg)
        keys = list(data.keys()) if isinstance(data, dict) else type(data).__name__
        print('WS_OK', keys)

asyncio.run(main())
"""
_, o, e = c.exec_command("python3 - <<'PY'\n" + script + "\nPY", timeout=60)
print(o.read().decode("utf-8", "replace") or e.read().decode("utf-8", "replace"))

_, o, e = c.exec_command(
    "cd /opt/daivinchik && docker compose -f docker-compose.prod.yml logs --tail=20 frontend; "
    "grep -E 'ERROR|Error|Traceback|WARN' <(docker compose -f /opt/daivinchik/docker-compose.prod.yml logs --tail=100) || echo 'no recent errors in compose logs'",
    timeout=30,
)
print(o.read().decode("utf-8", "replace"))
print(e.read().decode("utf-8", "replace"))
c.close()
