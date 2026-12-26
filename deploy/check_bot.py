import os
import sys
import time

import paramiko

sys.stdout.reconfigure(encoding="utf-8")
time.sleep(3)
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(
    "144.31.151.112",
    username="root",
    password=os.environ["DEPLOY_PASSWORD"],
    allow_agent=False,
    look_for_keys=False,
)
cmds = [
    "cd /opt/daivinchik && docker compose -f docker-compose.prod.yml logs --tail=30 panel-bot",
    "cd /opt/daivinchik && docker compose -f docker-compose.prod.yml ps panel-bot",
    # getMe via API
    "curl -fsS 'https://api.telegram.org/bot8867040507:AAF1v16v9WxpbxrCN_IV_NN1TIgPLmTrMy8/getMe'",
]
for cmd in cmds:
    print("=====")
    _, o, e = c.exec_command(cmd, timeout=30)
    print(o.read().decode("utf-8", "replace") or e.read().decode("utf-8", "replace"))
c.close()
