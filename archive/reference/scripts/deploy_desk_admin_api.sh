#!/usr/bin/env bash
# Deploy / refresh desk-admin-api on the host: pull repo, restart systemd, verify health.
set -euo pipefail

ROOT="${DESK_ROOT:-/root/Desk}"
UNIT="${DESK_ADMIN_UNIT:-desk-admin-api.service}"
HOST="${DESK_ADMIN_HEALTH_HOST:-127.0.0.1}"
PORT="${DESK_ADMIN_PORT:-9001}"

cd "$ROOT"

if command -v git >/dev/null 2>&1 && [[ -d .git ]]; then
  git pull --ff-only || git pull
fi

if [[ -f admin-api/desk-admin-api.service ]] && [[ -d /etc/systemd/system ]]; then
  install -m 0644 admin-api/desk-admin-api.service "/etc/systemd/system/${UNIT}"
  systemctl daemon-reload
fi

systemctl enable "${UNIT}" 2>/dev/null || true
systemctl restart "${UNIT}"

sleep 1
curl -sfS "http://${HOST}:${PORT}/health" | python3 -m json.tool
echo
echo "OK: ${UNIT} is up; /health shows runtimeSha256 / earlyRouteJitter."
