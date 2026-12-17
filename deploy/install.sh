#!/usr/bin/env bash
# Install or update the bot on the server and restart the worker.
# Safe to run again on every deploy.
set -euo pipefail
cd "$(dirname "$0")/.."
APP_DIR="$(pwd)"
APP_USER="$(id -un)"
APP_GROUP="$(id -gn)"

if [ ! -f accounts.json ]; then
  echo "accounts.json is missing. Put it next to .env first (see docs/deploy.md)." >&2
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
  if [ ! -x .venv/bin/python ]; then
    if ! python3 -m venv .venv; then
      if command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update
        sudo apt-get install -y python3-venv python3-pip
        python3 -m venv .venv
      else
        echo "could not create the Python venv" >&2
        exit 1
      fi
    fi
  fi
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
fi

chmod 600 .env accounts.json 2>/dev/null || true

sed -e "s#/opt/ig-agent#$APP_DIR#g" \
    -e "s#__APP_USER__#$APP_USER#g" \
    -e "s#__APP_GROUP__#$APP_GROUP#g" \
    deploy/ig-worker.service \
  | sudo tee /etc/systemd/system/ig-worker.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable ig-worker
sudo systemctl restart ig-worker
echo "installed and restarted ig-worker for $APP_DIR (user $APP_USER)"
echo "logs: journalctl -u ig-worker -f"
