#!/usr/bin/env bash
# Production entrypoint for the native systemd deployment (see deploy/systemd/).
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
cd "$PROJECT_DIR"
HOST="${ARVS_HOST:-127.0.0.1}"
PORT="${ARVS_PORT:-8005}"
FORWARDED_ALLOW_IPS="${ARVS_FORWARDED_ALLOW_IPS:-127.0.0.1}"
exec "$PROJECT_DIR/venv/bin/python" -m uvicorn backend.api.main:app \
  --host "$HOST" --port "$PORT" \
  --proxy-headers --forwarded-allow-ips "$FORWARDED_ALLOW_IPS"
