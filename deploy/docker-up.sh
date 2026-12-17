#!/usr/bin/env bash
# Server: pull the image built by GitHub Actions and (re)start the worker.
# Local: `bash deploy/docker-up.sh --build` builds the image from this code instead.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v docker >/dev/null 2>&1; then
  echo "docker is not installed" >&2
  exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
  echo "the docker compose plugin is required" >&2
  exit 1
fi
if [ ! -f .env ]; then
  echo ".env is missing in $(pwd)" >&2
  exit 1
fi
if [ ! -f data/accounts.json ]; then
  echo "data/accounts.json is missing. Put accounts.json in ./data/ first." >&2
  exit 1
fi

mkdir -p data
export HOST_UID="$(id -u)"
export HOST_GID="$(id -g)"

if [ "${1:-}" = "--build" ]; then
  docker compose up -d --build
else
  docker compose pull worker
  docker compose up -d --no-build
fi
docker compose ps
