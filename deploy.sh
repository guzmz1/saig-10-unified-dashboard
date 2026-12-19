#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== Deploying #10 Unified Alert Dashboard & Human Review Loop (Port 8010) ==="

if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  echo "[1/2] Building and starting container via docker compose..."
  docker compose up -d --build
  echo "[2/2] Service started at http://127.0.0.1:8010"
else
  echo "[INFO] Docker not detected; starting local Python deployment..."
  python3 -m pip install -r requirements.txt
  python3 -m backend.seed_data
  exec python3 -m uvicorn backend.main:app --host 0.0.0.0 --port 8010
fi
