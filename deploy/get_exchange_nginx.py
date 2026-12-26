import os
import paramiko

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(
    "144.31.151.112",
    username="root",
    password=os.environ["DEPLOY_PASSWORD"],
    allow_agent=False,
    look_for_keys=False,
)
_, o, _ = c.exec_command("cat /etc/nginx/sites-available/exchange.arix.vu", timeout=30)
print(o.read().decode("utf-8", "replace"))
c.close()
