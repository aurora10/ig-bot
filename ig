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
  submit|drafts|publish-draft|list|cancel|report|add-account|accounts|host-check|ingest)
                        exec "$PY" scripts/ig_jobs.py "$cmd" "$@" ;;
  create-reel)          exec "$PY" scripts/ig_reel.py create "$@" ;;
  render-reel)          exec "$PY" scripts/ig_reel.py render "$@" ;;
  redo-scene)           exec "$PY" scripts/ig_reel.py redo-scene "$@" ;;
  redo-caption)         exec "$PY" scripts/ig_reel.py redo-caption "$@" ;;
  undo-reel)            exec "$PY" scripts/ig_reel.py undo "$@" ;;
  approve-reel)         exec "$PY" scripts/ig_reel.py approve "$@" ;;
  reels)                exec "$PY" scripts/ig_reel.py list "$@" ;;
  gui|preview)          exec "$PY" scripts/ig_preview.py "$@" ;;
  worker)               exec "$PY" scripts/ig_worker.py "$@" ;;
  push)                 exec "$PY" scripts/ig_push.py "$@" ;;
  verify)               exec bash verify.sh ;;
  ""|-h|--help|help)
    cat <<'EOF'
usage: ./ig <command> [args]

Reel Studio (prompt -> animated iconographic Reel -> preview -> redo):
  create-reel "PROMPT" [--brand constructief] [--bg FILE] [--scenes 5]
  reels                                         list generated Reels
  gui [REEL_ID] [--port 8765]                   open full Web GUI (prompt, upload, Q&A, preview, schedule)
  preview [REEL_ID] [--port 8765]               alias for gui
  redo-scene REEL_ID NUM "INSTRUCTION"          redo one scene (1-based) & re-render
  redo-caption REEL_ID ["INSTRUCTION"]          regenerate caption only
  render-reel REEL_ID [--safe-zones]            render MP4 + contact sheet
  undo-reel REEL_ID                             revert last edit/redo
  approve-reel REEL_ID [--draft|--now|--at HH:MM] [--account NAME]

Publisher:
  check                          verify token, permissions, account, quota
  token <short-user-token>       mint a long-lived Page token (--page-id, --account)
  add-account NAME --ig-user-id ID --page-id ID --token TOKEN --timezone TZ
  accounts                       list accounts
  host-check                     test S3/R2 upload + public URL
  ingest                         turn files in inbox/ into scheduled posts
  submit FILE FORMAT --at HH:MM [--date YYYY-MM-DD] [--account NAME] [--caption TEXT]
  submit FILE FORMAT --caption TEXT --draft      prepare without a publish time
  drafts                                        list prepared drafts
  publish-draft JOB_ID --at HH:MM | --now      schedule a prepared draft
  list                           show the queue
  cancel JOB_ID                  cancel a queued job
  report [--no-api]              failures, queue, published
  worker [--once]                run the publish timer
  push FILE --caption "..."      push a file + caption to the server and ingest
  verify                         offline pipeline test
EOF
    ;;
  *) echo "unknown command: $cmd" >&2; exit 1 ;;
esac
