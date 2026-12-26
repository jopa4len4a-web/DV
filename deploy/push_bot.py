"""Upload miniapp bot files and restart panel-bot on VPS."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import paramiko

HOST = "144.31.151.112"
PASSWORD = os.environ["DEPLOY_PASSWORD"]
REMOTE = "/opt/daivinchik"
ROOT = Path(__file__).resolve().parents[1]

sys.stdout.reconfigure(encoding="utf-8")


def put_lf(sftp: paramiko.SFTPClient, local: Path, remote: str) -> None:
    data = local.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    with sftp.file(remote, "wb") as f:
        f.write(data)
    print("uploaded", remote, len(data))


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, allow_agent=False, look_for_keys=False)
    sftp = c.open_sftp()

    put_lf(sftp, ROOT / "backend/app/telegram/miniapp_bot.py", f"{REMOTE}/backend/app/telegram/miniapp_bot.py")
    put_lf(sftp, ROOT / "docker-compose.prod.yml", f"{REMOTE}/docker-compose.prod.yml")

    # Patch .env keys without rewriting whole secret set blindly
    with sftp.file(f"{REMOTE}/.env", "r") as f:
        env = f.read().decode("utf-8", "replace")
    lines = env.splitlines()
    kv = {
        "PANEL_BOT_TOKEN": "8867040507:AAF1v16v9WxpbxrCN_IV_NN1TIgPLmTrMy8",
        "PANEL_EMOJI_ID": "5911484439505936397",
        "WEB_PANEL_URL": "https://daivinchik.arix.vu",
    }
    out: list[str] = []
    seen: set[str] = set()
    for line in lines:
        if "=" in line and not line.strip().startswith("#"):
            k = line.split("=", 1)[0].strip()
            if k in kv:
                out.append(f"{k}={kv[k]}")
                seen.add(k)
                continue
        out.append(line)
    for k, v in kv.items():
        if k not in seen:
            out.append(f"{k}={v}")
    data = ("\n".join(out) + "\n").encode("utf-8")
    with sftp.file(f"{REMOTE}/.env", "wb") as f:
        f.write(data)
    print("updated .env panel bot keys")
    sftp.close()

    cmds = [
        f"cd {REMOTE} && docker compose -f docker-compose.prod.yml up -d --build panel-bot",
        f"cd {REMOTE} && docker compose -f docker-compose.prod.yml ps panel-bot",
        f"cd {REMOTE} && docker compose -f docker-compose.prod.yml logs --tail=40 panel-bot",
    ]
    for cmd in cmds:
        print("$", cmd)
        _, o, e = c.exec_command(cmd, timeout=600, get_pty=True)
        print(o.read().decode("utf-8", "replace")[-4000:])
        err = e.read().decode("utf-8", "replace")
        if err.strip():
            print(err[-1000:])
    c.close()


if __name__ == "__main__":
    main()
