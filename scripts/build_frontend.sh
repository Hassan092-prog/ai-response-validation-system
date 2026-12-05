#!/usr/bin/env bash
# Production frontend build script for the native deployment.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
if [[ -d "$HOME/.local/bin" ]]; then
  export PATH="$HOME/.local/bin:$PATH"
fi
cd "$PROJECT_ROOT/frontend"
echo "Node: $(node -v) | npm: $(npm -v)"
echo "=== Running Frontend Build ==="
npm run build
echo "=== Build Completed Successfully ==="
ls -lt "$PROJECT_ROOT/frontend/dist/assets" | head -n 5
