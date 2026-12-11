#!/usr/bin/env bash
# Обновление native-установки без пересоздания пользователя/nginx site.
# sudo bash deploy/debian/update.sh [/path/to/new/repo]
set -euo pipefail

REPO_DIR="${1:-$(cd "$(dirname "$0")/../.." && pwd)}"
APP_ROOT="/opt/stratum"
WEB_ROOT="/var/www/stratum"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Запустите от root: sudo bash $0"
  exit 1
fi

/usr/bin/python3 -I "/usr/local/libexec/stratum-check-deploy-tree.py" "${APP_ROOT}"
rsync -a --delete --chown=root:root --chmod=go-w \
  --exclude '.git' \
  --exclude '.venv' \
  --exclude 'frontend/node_modules' \
  --exclude 'frontend/dist' \
  --exclude '.env' \
  "${REPO_DIR}/" "${APP_ROOT}/"

"${APP_ROOT}/.venv/bin/pip" install -r "${APP_ROOT}/backend/requirements.txt"

cd "${APP_ROOT}/frontend"
npm ci
npm run build
rsync -a --delete --chown=root:root --chmod=go-w "${APP_ROOT}/frontend/dist/" "${WEB_ROOT}/"

ENV_FILE="/etc/stratum/stratum.env"
# shellcheck disable=SC1090
[[ -f "${ENV_FILE}" ]] && set -a && source "${ENV_FILE}" && set +a || true
HTTP_PORT="${STRATUM_HTTP_PORT:-80}"
API_PORT="${STRATUM_API_PORT:-8000}"
SERVER_NAME="${STRATUM_SERVER_NAME:-_}"
DEFAULT_SERVER=" default_server"
if [[ -f /etc/nginx/sites-enabled/klaris || -d /opt/klaris ]]; then
  DEFAULT_SERVER=""
  API_PORT="${STRATUM_API_PORT:-8001}"
fi

# Re-render nginx; if LE cert for SERVER_NAME exists, keep :443 (do NOT wipe TLS → Klaris).
RENDER="${APP_ROOT}/deploy/debian/render_stratum_nginx.py"
if [[ -f "${RENDER}" ]]; then
  python3 "${RENDER}" \
    --output /etc/nginx/sites-available/stratum \
    --server-name "${SERVER_NAME}" \
    --http-port "${HTTP_PORT}" \
    --api-port "${API_PORT}" \
    --default-server "${DEFAULT_SERVER}"
  ln -sfn /etc/nginx/sites-available/stratum /etc/nginx/sites-enabled/stratum
elif [[ -f "${APP_ROOT}/deploy/debian/nginx-stratum.conf" ]]; then
  echo "WARN: render_stratum_nginx.py missing — falling back to HTTP-only template" >&2
  python3 - <<PY
from pathlib import Path
src = Path("${APP_ROOT}/deploy/debian/nginx-stratum.conf").read_text()
src = src.replace("__STRATUM_HTTP_PORT__", "${HTTP_PORT}")
src = src.replace("__STRATUM_API_PORT__", "${API_PORT}")
src = src.replace("__STRATUM_SERVER_NAME__", "${SERVER_NAME}")
src = src.replace("__STRATUM_DEFAULT_SERVER__", """${DEFAULT_SERVER}""")
Path("/etc/nginx/sites-available/stratum").write_text(src)
PY
  ln -sfn /etc/nginx/sites-available/stratum /etc/nginx/sites-enabled/stratum
fi

if command -v systemctl >/dev/null 2>&1 && systemctl list-units >/dev/null 2>&1; then
  systemctl restart stratum-api
  nginx -t && systemctl reload nginx
fi

echo "Обновление завершено."
HOST_HDR=()
if [[ -n "${SERVER_NAME}" && "${SERVER_NAME}" != "_" ]]; then
  HOST_HDR=(-H "Host: ${SERVER_NAME}")
fi
curl -fsS "${HOST_HDR[@]}" "http://127.0.0.1:${HTTP_PORT}/api/health" \
  || curl -fsS "http://127.0.0.1:${API_PORT}/api/health" || true
echo
