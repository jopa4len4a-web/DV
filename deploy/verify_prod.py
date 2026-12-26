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
    "openssl x509 -in /etc/letsencrypt/live/daivinchik.arix.vu/fullchain.pem -noout -subject -dates -ext subjectAltName 2>&1",
    "echo | openssl s_client -servername daivinchik.arix.vu -connect 127.0.0.1:443 2>/dev/null | openssl x509 -noout -subject -ext subjectAltName 2>&1",
    "curl -fsSI https://daivinchik.arix.vu/ 2>&1 | head -20",
    "curl -fsS https://daivinchik.arix.vu/health",
    "curl -fsS https://daivinchik.arix.vu/api/stats",
    "curl -fsS -o /dev/null -w 'home=%{http_code}\\n' https://daivinchik.arix.vu/",
    "curl -fsS -o /dev/null -w 'api=%{http_code}\\n' https://daivinchik.arix.vu/api/accounts",
    "nginx -t 2>&1",
    "ls -la /etc/nginx/sites-enabled/",
    "grep -n server_name /etc/nginx/sites-enabled/daivinchik.arix.vu /etc/nginx/sites-available/daivinchik.arix.vu 2>&1 | head",
    "cd /opt/daivinchik && docker compose -f docker-compose.prod.yml ps",
    "cd /opt/daivinchik && docker compose -f docker-compose.prod.yml logs --tail=30 backend",
    "ss -tlnp | grep -E ':(80|443|8000|3002)\\b'",
]
for cmd in cmds:
    print("=====", cmd[:100])
    _, o, e = c.exec_command(cmd, timeout=60)
    out = o.read().decode("utf-8", "replace")
    err = e.read().decode("utf-8", "replace")
    print(out or err)
c.close()
