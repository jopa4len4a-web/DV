#!/bin/bash
set -euo pipefail

APP_DIR=/opt/daivinchik
DOMAIN=daivinchik.arix.vu
EMAIL=admin@arix.vu
SITE_AVAIL=/etc/nginx/sites-available/daivinchik.arix.vu
SITE_ENABLED=/etc/nginx/sites-enabled/daivinchik.arix.vu

export DEBIAN_FRONTEND=noninteractive

echo "==> Ensuring Docker is available"
if ! command -v docker >/dev/null 2>&1; then
  apt-get update -y
  apt-get install -y ca-certificates curl gnupg
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/${ID} ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
  systemctl enable --now docker
fi

apt-get install -y nginx certbot python3-certbot-nginx >/dev/null 2>&1 || true

mkdir -p "$APP_DIR/data" "$APP_DIR/sessions" "$APP_DIR/uploads" /var/www/certbot
cd "$APP_DIR"

# Stop any previous stack that tried to bind host :80/:443 via docker nginx
if [ -f docker-compose.prod.yml ]; then
  docker compose -f docker-compose.prod.yml down --remove-orphans || true
fi
# Also stop old compose file nginx if any leftover containers
docker rm -f daivinchik-nginx-1 daivinchik-certbot-1 daivinchik-frontend-1 daivinchik-backend-1 2>/dev/null || true

echo "==> Building and starting app containers (localhost only)"
docker compose -f docker-compose.prod.yml up -d --build

echo "==> Waiting for backend health on 127.0.0.1:8000"
for i in $(seq 1 90); do
  if curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1; then
    echo "Backend healthy"
    break
  fi
  sleep 3
  if [ "$i" -eq 90 ]; then
    echo "Backend health check timed out"
    docker compose -f docker-compose.prod.yml logs --tail=120
    exit 1
  fi
done

echo "==> Waiting for frontend on 127.0.0.1:3002"
for i in $(seq 1 60); do
  if curl -fsS -o /dev/null http://127.0.0.1:3002/ >/dev/null 2>&1; then
    echo "Frontend up"
    break
  fi
  sleep 3
  if [ "$i" -eq 60 ]; then
    echo "Frontend health check timed out"
    docker compose -f docker-compose.prod.yml logs --tail=120
    exit 1
  fi
done

# Bootstrap HTTP nginx site for ACME + temporary access
cp "$APP_DIR/deploy/nginx.bootstrap.host.conf" "$SITE_AVAIL"
ln -sfn "$SITE_AVAIL" "$SITE_ENABLED"
# Disable default site if it steals the host
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload nginx

if [ ! -f "/etc/letsencrypt/live/${DOMAIN}/fullchain.pem" ]; then
  echo "==> Requesting Let's Encrypt certificate"
  certbot certonly --webroot -w /var/www/certbot \
    -d "$DOMAIN" \
    --email "$EMAIL" \
    --agree-tos \
    --no-eff-email \
    --non-interactive
fi

echo "==> Installing SSL nginx site"
cp "$APP_DIR/deploy/nginx.daivinchik.conf" "$SITE_AVAIL"
nginx -t
systemctl reload nginx

# Renew hook is handled by system certbot timer; ensure nginx reload on renew
mkdir -p /etc/letsencrypt/renewal-hooks/deploy
cat > /etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh <<'EOF'
#!/bin/bash
systemctl reload nginx
EOF
chmod +x /etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh

echo "==> Final checks"
docker compose -f docker-compose.prod.yml ps
curl -fsS "https://${DOMAIN}/health" || true
echo
curl -fsS -o /dev/null -w "frontend_https=%{http_code}\n" "https://${DOMAIN}/" || true
echo "DONE: https://${DOMAIN}"
