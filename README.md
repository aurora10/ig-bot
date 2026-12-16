# Instagram Publisher

Publishes videos and images to Instagram.

You give it a file, a caption, and a time. It checks the file, fixes it if needed
(crop, resize, transcode), posts it as a Reel, feed image, or Story, and records
the result.

The full plan is in [starthere.md](starthere.md).

---

## What you need

- **Python 3.11+** and **ffmpeg** (for checking and converting media).
- A **Meta app** with the Instagram product. We use Meta's
  **Instagram API with Unified Login** and a system-user token that never expires.
- An **Instagram professional account** (Business or Creator) for testing.
- Optional: an **S3 or Cloudflare R2 bucket** for feed images and photo Stories.
  Reels and video Stories upload straight to Meta and need no bucket.

---

## One-time setup

### 1. Install

```bash
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

If you don't have `uv`:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 2. Add the account

```bash
./ig add-account constructief \
  --ig-user-id 17841440950481404 \
  --token 'EAA...' \
  --timezone Europe/Brussels
```

The token comes from the Meta app: **Use Cases → Manage messaging & content on
Instagram → Customize → API setup with Unified login → Generate access tokens**.
No Facebook Page token is needed.

### 3. Verify

```bash
./ig check
```

You should see `check: ok`, `token valid: True`, `expires: never`, and the
account handle `@constructief_bouw`.

---

## Publish a post

```bash
# 1. Queue the post. The time is a wall clock in the account's timezone.
./ig submit myreel.mp4 reel --caption "your caption" --at 19:05

# 2. Start the worker. On a server it runs forever.
./ig worker
```

Publish right away instead of picking a time:

```bash
./ig submit myreel.mp4 reel --caption "your caption" --now
./ig worker --once
```

**Formats:** `reel`, `feed_image`, `story_photo`, `story_video`.

Formats that need a public image URL (`feed_image`, `story_photo`) use the bucket
keys in `.env` (`S3_*` and `PUBLIC_MEDIA_BASE_URL`).

---

## Useful commands

| Command | What it does |
| --- | --- |
| `./ig check` | Check the token, account, and post quota |
| `./ig submit FILE FORMAT --caption "..." --at 19:05` | Check, fix, and queue a post |
| `./ig submit FILE FORMAT --caption "..." --now` | Queue a post for the next worker pass |
| `./ig list` | Show waiting posts |
| `./ig cancel JOB_ID` | Cancel a waiting post |
| `./ig report` | Show failures, queue, and published posts |
| `./ig worker` | Run the timer that publishes due posts |
| `./ig worker --once` | Run one pass and exit |
| `./ig verify` | Run the offline test (nothing is posted) |
| `./ig accounts` | List accounts |

---

## Where things are stored

| Path | What it holds |
| --- | --- |
| `.env` | App keys and S3 keys (never commit) |
| `accounts.json` | Instagram account ids and token (never commit) |
| `inbox/` | Files you drop in |
| `queue/` | Waiting jobs |
| `done/` | Published jobs, with post ids |
| `failed/` | Failed, missed, or cancelled jobs |
| `media/` | Normalized files ready to post |
| `logs/` | Logs |
| `reports/` | Output from `./ig report` |

---

## Run it on a server

```bash
bash deploy/install.sh
journalctl -u ig-worker -f
```

The script installs `ffmpeg` if missing, creates the venv, installs dependencies,
rewrites the systemd unit to the current directory, and starts the worker. It
asks for `accounts.json` to exist first.

---

## Offline test

```bash
./ig verify
```

Starts a fake Meta server and a fake S3 server. It publishes a Reel, a feed image
and a Story photo, simulates a lost reply, a retry and a missed job, and checks
each result. Nothing leaves your machine and nothing is posted.
