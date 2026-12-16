#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PY=".venv/bin/python"
if [ ! -x "$PY" ]; then
  PY="python3"
fi

cmd="${1:-}"
if [ $# -gt 0 ]; then shift; fi

case "$cmd" in
  check|token)          exec "$PY" scripts/ig_api.py "$cmd" "$@" ;;
  submit|list|cancel|report|add-account|accounts)
                        exec "$PY" scripts/ig_jobs.py "$cmd" "$@" ;;
  worker)               exec "$PY" scripts/ig_worker.py "$@" ;;
  verify)               exec bash verify.sh ;;
  ""|-h|--help|help)
    cat <<'EOF'
usage: ./ig <command> [args]

  check                          verify token, permissions, account, quota
  token <short-user-token>       mint a long-lived Page token (--page-id, --account)
  add-account NAME --ig-user-id ID --page-id ID --token TOKEN --timezone TZ
  accounts                       list accounts
  submit FILE FORMAT --at HH:MM [--date YYYY-MM-DD] [--account NAME] [--caption TEXT]
  list                           show the queue
  cancel JOB_ID                  cancel a queued job
  report [--no-api]              failures, queue, published
  worker [--once]                run the publish timer
  verify                         offline pipeline test
EOF
    ;;
  *) echo "unknown command: $cmd" >&2; exit 1 ;;
esac
