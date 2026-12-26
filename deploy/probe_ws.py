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
cmd = (
    "curl -sS -i -N "
    "-H 'Connection: Upgrade' "
    "-H 'Upgrade: websocket' "
    "-H 'Sec-WebSocket-Version: 13' "
    "-H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' "
    "https://daivinchik.arix.vu/api/ws --max-time 5 2>&1 | head -25"
)
_, o, e = c.exec_command(cmd, timeout=20)
print(o.read().decode("utf-8", "replace"))
print(e.read().decode("utf-8", "replace"))
c.close()
