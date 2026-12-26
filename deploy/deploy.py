"""Upload project to VPS and run production setup (host nginx + docker apps)."""
from __future__ import annotations

import os
import secrets
import sys
import time
from pathlib import Path

import paramiko

HOST = os.environ.get("DEPLOY_HOST", "144.31.151.112")
USER = os.environ.get("DEPLOY_USER", "root")
PASSWORD = os.environ.get("DEPLOY_PASSWORD", "")
REMOTE_DIR = "/opt/daivinchik"
DOMAIN = "daivinchik.arix.vu"

ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {
    "node_modules",
    ".next",
    ".git",
    ".history",
    ".venv",
    "venv",
    "__pycache__",
    ".cursor",
    "sow",
    "deploy/certbot",
    # Keep live production state on the server
    "data",
    "sessions",
    "uploads",
}
SKIP_FILES = {".DS_Store", "Thumbs.db"}
SKIP_SUFFIXES = {".pyc", ".tsbuildinfo", ".session-journal"}


def should_skip(rel: Path) -> bool:
    if rel.name in SKIP_FILES:
        return True
    if rel.suffix in SKIP_SUFFIXES:
        return True
    for part in rel.parts:
        if part in SKIP_DIRS:
            return True
    return False


def connect() -> paramiko.SSHClient:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    print(f"Connecting to {USER}@{HOST}...")
    client.connect(
        HOST,
        username=USER,
        password=PASSWORD,
        timeout=30,
        allow_agent=False,
        look_for_keys=False,
    )
    return client


def run(
    client: paramiko.SSHClient, cmd: str, check: bool = True, timeout: int = 600
) -> tuple[int, str, str]:
    print(f"$ {cmd}")
    _, stdout, stderr = client.exec_command(cmd, timeout=timeout, get_pty=True)
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    code = stdout.channel.recv_exit_status()
    if out.strip():
        print(out[-5000:] if len(out) > 5000 else out)
    if err.strip():
        print(err[-2000:] if len(err) > 2000 else err)
    if check and code != 0:
        raise RuntimeError(f"Command failed ({code}): {cmd}\n{out}\n{err}")
    return code, out, err


def ensure_remote_dir(sftp: paramiko.SFTPClient, path: str) -> None:
    parts = path.strip("/").split("/")
    cur = ""
    for p in parts:
        cur += "/" + p
        try:
            sftp.stat(cur)
        except FileNotFoundError:
            sftp.mkdir(cur)


def upload_tree(sftp: paramiko.SFTPClient) -> None:
    ensure_remote_dir(sftp, REMOTE_DIR)
    count = 0
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT)
        if should_skip(rel):
            continue
        # Preserve remote production .env / data / sessions / uploads unless uploading source
        if rel.as_posix() in {".env"}:
            continue
        remote = f"{REMOTE_DIR}/{rel.as_posix()}"
        if path.is_dir():
            ensure_remote_dir(sftp, remote)
            continue
        parent = remote.rsplit("/", 1)[0]
        if parent:
            ensure_remote_dir(sftp, parent)
        # Normalize text configs to LF so bash/nginx on Linux don't break
        if path.suffix in {".sh", ".conf", ".yml", ".yaml", ".env"} or path.name.endswith(
            ".yml"
        ):
            data = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
            with sftp.file(remote, "wb") as rf:
                rf.write(data)
        else:
            sftp.put(str(path), remote)
        count += 1
        if count % 50 == 0:
            print(f"  uploaded {count} files...")
    print(f"Uploaded {count} files to {REMOTE_DIR}")


def write_prod_env(sftp: paramiko.SFTPClient, preserve_secret: bool = True) -> None:
    local_env = ROOT / ".env"
    base = local_env.read_text(encoding="utf-8") if local_env.exists() else ""
    vals: dict[str, str] = {}
    for line in base.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        vals[k.strip()] = v.strip()

    existing_secret = ""
    try:
        with sftp.file(f"{REMOTE_DIR}/.env", "r") as f:
            for line in f.read().decode("utf-8", "replace").splitlines():
                if line.startswith("API_SECRET_KEY="):
                    existing_secret = line.split("=", 1)[1].strip()
    except FileNotFoundError:
        pass

    api_secret = (
        existing_secret
        if preserve_secret and existing_secret
        else secrets.token_urlsafe(48)
    )

    content = f"""# Production — {DOMAIN}
TELEGRAM_API_ID={vals.get('TELEGRAM_API_ID', '')}
TELEGRAM_API_HASH={vals.get('TELEGRAM_API_HASH', '')}

ADMIN_BOT_TOKEN={vals.get('ADMIN_BOT_TOKEN', '')}
ADMIN_TELEGRAM_IDS={vals.get('ADMIN_TELEGRAM_IDS', '')}
WEB_PANEL_URL=https://{DOMAIN}

PANEL_BOT_TOKEN={vals.get('PANEL_BOT_TOKEN', '')}
PANEL_EMOJI_ID={vals.get('PANEL_EMOJI_ID', '5911484439505936397')}

DAIVINCHIK_BOT={vals.get('DAIVINCHIK_BOT', 'leomatchbot')}

# No Ollama on VPS by default — enable after installing LLM
LLM_ENABLED=false
LLM_BASE_URL=http://127.0.0.1:11434/v1
LLM_MODEL=llama3.2
LLM_API_KEY=ollama

OPENAI_API_KEY={vals.get('OPENAI_API_KEY', '')}
OPENAI_MODEL={vals.get('OPENAI_MODEL', 'gpt-4o-mini')}

MAX_LIKES_PER_HOUR={vals.get('MAX_LIKES_PER_HOUR', '25')}
MAX_LIKES_PER_DAY={vals.get('MAX_LIKES_PER_DAY', '120')}
MAX_INCOMING_PER_HOUR={vals.get('MAX_INCOMING_PER_HOUR', '15')}
SWIPE_DELAY_MIN_SEC={vals.get('SWIPE_DELAY_MIN_SEC', '8')}
SWIPE_DELAY_MAX_SEC={vals.get('SWIPE_DELAY_MAX_SEC', '45')}
SESSION_BREAK_MIN_SEC={vals.get('SESSION_BREAK_MIN_SEC', '120')}
SESSION_BREAK_MAX_SEC={vals.get('SESSION_BREAK_MAX_SEC', '420')}
DAILY_ACTIVE_HOURS={vals.get('DAILY_ACTIVE_HOURS', '9-23')}

WARMUP_MESSAGES_BEFORE_OFFER={vals.get('WARMUP_MESSAGES_BEFORE_OFFER', '3')}
REPLY_DELAY_MIN_SEC={vals.get('REPLY_DELAY_MIN_SEC', '15')}
REPLY_DELAY_MAX_SEC={vals.get('REPLY_DELAY_MAX_SEC', '90')}
TYPING_CHARS_PER_SECOND={vals.get('TYPING_CHARS_PER_SECOND', '12')}

DEBUG=false
API_SECRET_KEY={api_secret}
CORS_ORIGINS=https://{DOMAIN},http://{DOMAIN}
NEXT_PUBLIC_API_URL=https://{DOMAIN}
"""
    with sftp.file(f"{REMOTE_DIR}/.env", "w") as f:
        f.write(content)
    print("Wrote production .env")


def main() -> int:
    if not PASSWORD:
        print("Set DEPLOY_PASSWORD env var", file=sys.stderr)
        return 1

    # Force UTF-8 console on Windows
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    client = connect()
    try:
        run(client, "uname -a && cat /etc/os-release | head -5")
        sftp = client.open_sftp()
        try:
            upload_tree(sftp)
            write_prod_env(sftp)
            run(client, f"chmod +x {REMOTE_DIR}/deploy/remote_setup.sh")
        finally:
            sftp.close()

        print("==> Running remote setup (may take several minutes)...")
        run(client, f"bash {REMOTE_DIR}/deploy/remote_setup.sh", timeout=1800)

        print("==> Verifying endpoints...")
        time.sleep(2)
        run(
            client,
            f"curl -fsS https://{DOMAIN}/health && echo && "
            f"curl -fsS -o /dev/null -w 'home=%{{http_code}} api=%{{http_code}}\\n' "
            f"https://{DOMAIN}/ https://{DOMAIN}/api/stats || true",
            check=False,
        )
        run(
            client,
            f"cd {REMOTE_DIR} && docker compose -f docker-compose.prod.yml ps && "
            f"docker compose -f docker-compose.prod.yml logs --tail=50",
            check=False,
        )

        print(f"\nDeploy complete: https://{DOMAIN}")
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
