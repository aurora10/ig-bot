#!/usr/bin/env bash
# One-time server install. Run from the project directory on the always-on box.
# Installs ffmpeg, creates the venv, installs deps, and enables the systemd unit.
set -euo pipefail
cd "$(dirname "$0")/.."
APP_DIR="$(pwd)"

if [ ! -f accounts.json ]; then
  echo "accounts.json is missing. Create it first (see README)." >&2
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update
    sudo apt-get install -y ffmpeg
  else
    echo "ffmpeg is not installed; install it with your package manager." >&2
    exit 1
  fi
fi

if command -v uv >/dev/null 2>&1; then
  uv venv .venv
  uv pip install --python .venv/bin/python -r requirements.txt
else
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
fi

chmod 600 .env accounts.json 2>/dev/null || true

sed "s#/opt/ig-agent#$APP_DIR#g" deploy/ig-worker.service \
  | sudo tee /etc/systemd/system/ig-worker.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now ig-worker
echo "installed and started ig-worker for $APP_DIR"
echo "logs: journalctl -u ig-worker -f"
