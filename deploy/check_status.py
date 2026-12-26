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
    'docker ps -a --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"',
    "ls /etc/nginx/sites-enabled/",
    "curl -fsS http://127.0.0.1:8000/health 2>&1 || echo no-backend",
    'curl -fsS -o /dev/null -w "%{http_code}" http://127.0.0.1:3002/ 2>&1 || echo no-frontend',
    "test -f /etc/letsencrypt/live/daivinchik.arix.vu/fullchain.pem && echo HAS_SSL || echo NO_SSL",
]
for cmd in cmds:
    print("=====", cmd)
    _, o, e = c.exec_command(cmd, timeout=30)
    print(o.read().decode() or e.read().decode())
c.close()
