#!/usr/bin/env bash
# Offline pipeline test. No network, no spend, no real post.
# Runs in a temp dir so the real queue/media/done are untouched.
set -euo pipefail
cd "$(dirname "$0")"

PY=".venv/bin/python"
if [ ! -x "$PY" ]; then PY="python3"; fi

PORT="${IG_MOCK_PORT:-8099}"
S3PORT="${IG_S3_PORT:-8100}"
export PORT S3PORT
export PYTHONPATH="$PWD/scripts${PYTHONPATH:+:$PYTHONPATH}"
export NO_PROXY="127.0.0.1,localhost"
export no_proxy="127.0.0.1,localhost"

TMP="$(mktemp -d)"
cleanup() {
  if [ -f "$TMP/mock.pid" ]; then kill "$(cat "$TMP/mock.pid")" 2>/dev/null || true; fi
  if [ -f "$TMP/mock_s3.pid" ]; then kill "$(cat "$TMP/mock_s3.pid")" 2>/dev/null || true; fi
  rm -rf "$TMP"
}
trap cleanup EXIT

export IG_HOME="$TMP"
export IG_ACCOUNTS_FILE="$TMP/accounts.json"
export IG_GRAPH_BASE_URL="http://127.0.0.1:$PORT"
export IG_RUPLOAD_BASE_URL="http://127.0.0.1:$PORT"
export IG_POLL_INTERVAL=1
export IG_POLL_WAIT=0.1
export IG_CONTAINER_TIMEOUT=30
export IG_GRACE_MINUTES=100000

# image host points at the local fake S3
export S3_BUCKET=testbucket
export S3_ENDPOINT_URL="http://127.0.0.1:$S3PORT"
export S3_ACCESS_KEY_ID=test
export S3_SECRET_ACCESS_KEY=test
export S3_REGION=auto
export PUBLIC_MEDIA_BASE_URL="http://127.0.0.1:$S3PORT/testbucket"

cat > "$IG_ACCOUNTS_FILE" <<'JSON'
{
  "mock":   { "ig_user_id": "u1", "page_id": "p1", "access_token": "mock-token", "timezone": "Europe/Brussels" },
  "second": { "ig_user_id": "u2", "page_id": "p2", "access_token": "mock-token-2", "timezone": "Europe/Brussels" },
  "sua":    { "ig_user_id": "u1", "access_token": "mock-sua-token", "timezone": "Europe/Brussels" }
}
JSON
chmod 600 "$IG_ACCOUNTS_FILE"

"$PY" scripts/mock_meta.py --port "$PORT" >"$TMP/mock.log" 2>&1 &
echo $! > "$TMP/mock.pid"
for _ in $(seq 1 50); do
  if curl -s "http://127.0.0.1:$PORT/__stats" >/dev/null 2>&1; then break; fi
  sleep 0.2
done
curl -s "http://127.0.0.1:$PORT/__stats" >/dev/null

"$PY" scripts/mock_s3.py --port "$S3PORT" >"$TMP/mock_s3.log" 2>&1 &
echo $! > "$TMP/mock_s3.pid"
for _ in $(seq 1 50); do
  if curl -s "http://127.0.0.1:$S3PORT/__stats" >/dev/null 2>&1; then break; fi
  sleep 0.2
done
curl -s "http://127.0.0.1:$S3PORT/__stats" >/dev/null

# --- test media -----------------------------------------------------------
ffmpeg -y -f lavfi -i "color=c=red:s=720x1280:d=4" \
  -f lavfi -i "sine=frequency=440:duration=4" \
  -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest \
  "$TMP/reel.mp4" >/dev/null 2>&1

"$PY" - "$TMP" <<'PY'
import sys
from PIL import Image
tmp = sys.argv[1]
Image.new("RGB", (800, 800), (200, 40, 40)).save(f"{tmp}/feed.jpg", "JPEG")
Image.new("RGB", (1080, 1920), (40, 40, 200)).save(f"{tmp}/story.jpg", "JPEG")
PY

publish_time() {
  "$PY" - <<'PY'
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
now = datetime.now(ZoneInfo("Europe/Brussels")) - timedelta(minutes=1)
print(now.strftime("%Y-%m-%d"), now.strftime("%H:%M"))
PY
}

echo "== check =="
"$PY" scripts/ig_api.py check

echo "== submit reel =="
read -r DATE TIME < <(publish_time)
"$PY" scripts/ig_jobs.py submit "$TMP/reel.mp4" reel --account mock \
  --caption "test reel" --date "$DATE" --at "$TIME"

echo "== worker once =="
"$PY" scripts/ig_worker.py --once

"$PY" - <<'PY'
import json, os, urllib.request
from ig_store import list_jobs

done = list_jobs("done")
assert len(done) == 1, f"expected 1 done job, got {len(done)}"
job = done[0]
assert job["status"] == "published", job["status"]
assert job["media_id"], "media_id missing"
assert job["container_id"], "container_id missing"
stats = json.load(urllib.request.urlopen(f"http://127.0.0.1:{os.environ['PORT']}/__stats"))
assert stats["published"] == 1, stats
assert stats["publish_calls"] == 1, stats
print("basic reel: ok", job["media_id"])
PY

echo "== lost publish reply (must not double-post) =="
rm -f "$TMP"/done/*.json "$TMP"/queue/*.json "$TMP"/failed/*.json
curl -s -X POST "http://127.0.0.1:$PORT/__reset" >/dev/null
curl -s -X POST "http://127.0.0.1:$PORT/__lose_once" >/dev/null
read -r DATE TIME < <(publish_time)
"$PY" scripts/ig_jobs.py submit "$TMP/reel.mp4" reel --account mock \
  --caption "lost reply reel" --date "$DATE" --at "$TIME"
"$PY" scripts/ig_worker.py --once

"$PY" - <<'PY'
import json, os, urllib.request
from ig_store import list_jobs

done = list_jobs("done")
assert len(done) == 1, f"expected 1 done job, got {len(done)}"
job = done[0]
assert job["status"] == "published", job["status"]
assert job.get("media_id") not in (None, "unknown"), f"media_id not recovered: {job.get('media_id')}"
stats = json.load(urllib.request.urlopen(f"http://127.0.0.1:{os.environ['PORT']}/__stats"))
assert stats["published"] == 1, stats
assert stats["publish_calls"] == 1, f"published twice: {stats}"
print("lost reply: ok, recovered", job["media_id"])
PY

echo "== missed job (past the grace window) =="
rm -f "$TMP"/done/*.json "$TMP"/queue/*.json "$TMP"/failed/*.json
curl -s -X POST "http://127.0.0.1:$PORT/__reset" >/dev/null
YDAY=$("$PY" - <<'PY'
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
print((datetime.now(ZoneInfo("Europe/Brussels")) - timedelta(days=1)).strftime("%Y-%m-%d"))
PY
)
"$PY" scripts/ig_jobs.py submit "$TMP/reel.mp4" reel --account mock \
  --caption "missed reel" --date "$YDAY" --at "12:00"
IG_GRACE_MINUTES=1 "$PY" scripts/ig_worker.py --once
"$PY" - <<'PY'
from ig_store import list_jobs
failed = list_jobs("failed")
assert len(failed) == 1 and failed[0]["status"] == "missed", failed
print("missed: ok")
PY

echo "== container ERROR marks the job failed =="
rm -f "$TMP"/done/*.json "$TMP"/queue/*.json "$TMP"/failed/*.json
curl -s -X POST "http://127.0.0.1:$PORT/__reset" >/dev/null
curl -s -X POST "http://127.0.0.1:$PORT/__error_next" >/dev/null
read -r DATE TIME < <(publish_time)
"$PY" scripts/ig_jobs.py submit "$TMP/reel.mp4" reel --account mock \
  --caption "error reel" --date "$DATE" --at "$TIME"
"$PY" scripts/ig_worker.py --once
"$PY" - <<'PY'
import json, os, urllib.request
from ig_store import list_jobs
failed = list_jobs("failed")
assert len(failed) == 1 and failed[0]["status"] == "failed", failed
assert "ERROR" in (failed[0].get("error") or ""), failed[0]
stats = json.load(urllib.request.urlopen(f"http://127.0.0.1:{os.environ['PORT']}/__stats"))
assert stats["published"] == 0 and stats["publish_calls"] == 0, stats
print("container error: ok")
PY

echo "== feed image + story photo on two accounts =="
rm -f "$TMP"/done/*.json "$TMP"/queue/*.json "$TMP"/failed/*.json
curl -s -X POST "http://127.0.0.1:$PORT/__reset" >/dev/null
curl -s -X POST "http://127.0.0.1:$S3PORT/__reset" >/dev/null
read -r DATE TIME < <(publish_time)
"$PY" scripts/ig_jobs.py submit "$TMP/feed.jpg" feed_image --account second \
  --caption "feed test" --date "$DATE" --at "$TIME"
"$PY" scripts/ig_jobs.py submit "$TMP/story.jpg" story_photo --account mock \
  --date "$DATE" --at "$TIME"
"$PY" scripts/ig_worker.py --once
"$PY" - <<'PY'
import json, os, urllib.request
from ig_store import list_jobs

done = list_jobs("done")
assert len(done) == 2, f"expected 2 done, got {len(done)}"
pairs = {(j["account"], j["format"]) for j in done}
assert pairs == {("second", "FEED_IMAGE"), ("mock", "STORY_PHOTO")}, pairs
for j in done:
    assert j["status"] == "published", j["status"]
    assert j.get("image_url"), "image_url missing"
objs = json.load(urllib.request.urlopen(
    f"http://127.0.0.1:{os.environ['S3PORT']}/__stats"))["objects"]
assert len(objs) == 2, objs
assert all(o["content_type"] == "image/jpeg" for o in objs), objs
stats = json.load(urllib.request.urlopen(
    f"http://127.0.0.1:{os.environ['PORT']}/__stats"))
assert stats["published"] == 2, stats
print("image formats + two accounts: ok")
PY

echo "== transient publish failure retries =="
rm -f "$TMP"/done/*.json "$TMP"/queue/*.json "$TMP"/failed/*.json
curl -s -X POST "http://127.0.0.1:$PORT/__reset" >/dev/null
curl -s -X POST "http://127.0.0.1:$PORT/__fail_next_publish" >/dev/null
read -r DATE TIME < <(publish_time)
"$PY" scripts/ig_jobs.py submit "$TMP/reel.mp4" reel --account mock \
  --caption "transient reel" --date "$DATE" --at "$TIME"
"$PY" scripts/ig_worker.py --once
"$PY" - <<'PY'
from ig_store import list_jobs
q = list_jobs("queue")
assert len(q) == 1 and q[0]["status"] == "container_ready", q
assert q[0]["attempts"] == 1, q[0]["attempts"]
print("transient: queued for retry")
PY
sleep 3
"$PY" scripts/ig_worker.py --once
"$PY" - <<'PY'
import json, os, urllib.request
from ig_store import list_jobs
done = list_jobs("done")
assert len(done) == 1 and done[0]["status"] == "published", done
stats = json.load(urllib.request.urlopen(
    f"http://127.0.0.1:{os.environ['PORT']}/__stats"))
assert stats["published"] == 1, stats
print("transient retry: ok")
PY

echo "== caption validation =="
"$PY" - <<'PY'
from ig_jobs import _caption_errors
assert _caption_errors("hello #world", "FEED_IMAGE") == []
assert _caption_errors("x" * 2201, "FEED_IMAGE")
assert _caption_errors(" ".join(["#tag"] * 31), "FEED_IMAGE")
assert _caption_errors(" ".join(["@user"] * 21), "FEED_IMAGE")
assert _caption_errors(" ".join(["@user"] * 20), "FEED_IMAGE") == []
assert _caption_errors("story caption", "STORY_PHOTO")
assert _caption_errors("", "STORY_PHOTO") == []
print("caption validation: ok")
PY

echo "== timezone resolution across DST =="
"$PY" - <<'PY'
from datetime import timezone
from ig_common import resolve_publish_at
# 2027 EU spring forward: 02:00 -> 03:00 on 2027-03-28 (CEST, UTC+2)
dt = resolve_publish_at("2027-03-28", "03:30", "Europe/Brussels")
assert dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M") == "2027-03-28T01:30", dt
# 2027 EU fall back: 03:00 -> 02:00 on 2027-10-31; 02:30 happens twice. One instant is pinned.
dt = resolve_publish_at("2027-10-31", "02:30", "Europe/Brussels")
assert dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M") == "2027-10-31T00:30", dt
print("dst resolution: ok")
PY

echo "== quota guard defers at 100/100 =="
rm -f "$TMP"/done/*.json "$TMP"/queue/*.json "$TMP"/failed/*.json
curl -s -X POST "http://127.0.0.1:$PORT/__reset" >/dev/null
curl -s -X POST "http://127.0.0.1:$PORT/__set_quota/100" >/dev/null
read -r DATE TIME < <(publish_time)
"$PY" scripts/ig_jobs.py submit "$TMP/reel.mp4" reel --account mock \
  --caption "quota reel" --date "$DATE" --at "$TIME"
"$PY" scripts/ig_worker.py --once
"$PY" - <<'PY'
import json, os, urllib.request
from ig_store import list_jobs
q = list_jobs("queue")
assert len(q) == 1 and q[0]["status"] == "validated", q
assert "quota" in (q[0].get("error") or ""), q[0]
assert list_jobs("done") == []
stats = json.load(urllib.request.urlopen(
    f"http://127.0.0.1:{os.environ['PORT']}/__stats"))
assert stats["published"] == 0, stats
print("quota guard: ok")
PY
curl -s -X POST "http://127.0.0.1:$PORT/__set_quota/0" >/dev/null

echo "== media normalization =="
"$PY" - "$TMP" <<'PY'
import sys
from ig_media import normalize
tmp = sys.argv[1]
r = normalize(f"{tmp}/feed.jpg", f"{tmp}/out_feed.jpg", "FEED_IMAGE")
assert 320 <= r["width"] <= 1440, r
r = normalize(f"{tmp}/story.jpg", f"{tmp}/out_story.jpg", "STORY_PHOTO")
assert r["width"] == 1080 and r["height"] == 1920, r
r = normalize(f"{tmp}/reel.mp4", f"{tmp}/out_reel.mp4", "REEL")
assert r["width"] == 1080 and r["height"] == 1920, r
print("normalize: ok")
PY

echo "== inbox ingest =="
rm -f "$TMP"/done/*.json "$TMP"/queue/*.json "$TMP"/failed/*.json
mkdir -p "$TMP/inbox"
cp "$TMP/feed.jpg" "$TMP/inbox/auto-post.jpg"
{
  echo "account: mock"
  echo "Auto test post #bouwen"
} > "$TMP/inbox/auto-post.txt"
touch -t 202001010000 "$TMP/inbox/auto-post.jpg" "$TMP/inbox/auto-post.txt"
"$PY" scripts/ig_jobs.py ingest
"$PY" - <<'PY'
import os
from pathlib import Path
from ig_store import list_jobs
q = list_jobs("queue")
assert len(q) == 1, q
j = q[0]
assert j["format"] == "FEED_IMAGE" and j["status"] == "validated", j
assert j["account"] == "mock", j
assert "Auto test post" in j["caption"], j["caption"]
assert j["publish_at_local"] == "19:05", j["publish_at_local"]
assert j["timezone"] == "Europe/Brussels", j["timezone"]
assert Path(os.environ["IG_HOME"], "inbox", "processed", "auto-post.jpg").exists()
print("ingest: ok")
PY

echo
echo "verify: ok"
