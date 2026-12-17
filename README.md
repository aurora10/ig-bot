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

## Drop it in the inbox (auto-schedule)

1. Put the media in `inbox/`.
2. Put the caption in a text file next to it with the same name: `myreel.mp4` +
   `myreel.txt`.
3. For a Story, add `-story` to the name (`photo-story.jpg`) — no caption file needed.
4. Run `./ig ingest`, or keep `./ig worker` running; the worker ingests automatically.

The bot validates and normalizes the file and gives it the next free slot:
**every 2 days at 19:05** in the account's timezone, starting tomorrow.

Defaults: video → Reel, image → feed post. The first line of the text file can
override the format: `format: feed_image`, `format: reel`, `format: story_photo`, or
`format: story_video`. With more than one account, add a line `account: NAME`.

Check `./ig list` to see the slots; cancel one with `./ig cancel JOB_ID`. Handled
files move to `inbox/processed/`; files with an error move to `inbox/rejected/`.

## Push from your laptop (SSH)

When the worker runs on a server, send a file and caption from this folder:

1. In `.env` set:

```env
IG_REMOTE=albert@your-server
IG_REMOTE_INBOX=/opt/ig-agent/data/inbox
```

`IG_REMOTE` can also be an ssh config alias. `IG_SSH_KEY` and `IG_SSH_PORT` are
optional.

2. Push:

```bash
./ig push myreel.mp4 --caption "your caption"
./ig push photo-story.jpg --story
```

It copies the file and a same-name `.txt` caption into the server's inbox; the
running worker picks it up and schedules it on the next free slot.

Optional: `--account NAME` (for several accounts), `--format reel|feed_image|story_photo|story_video`,
and `--dry-run` to print the commands without doing anything.

---

## Useful commands

| Command | What it does |
| --- | --- |
| `./ig check` | Check the token, account, and post quota |
| `./ig submit FILE FORMAT --caption "..." --at 19:05` | Check, fix, and queue a post |
| `./ig submit FILE FORMAT --caption "..." --now` | Queue a post for the next worker pass |
| `./ig submit FILE FORMAT --caption "..." --draft` | Prepare a post now, with no publish time |
| `./ig ingest` | Turn files dropped in `inbox/` into scheduled posts |
| `./ig push FILE --caption "..."` | Copy a file + caption to the server inbox |
| `./ig drafts` | List prepared drafts |
| `./ig publish-draft JOB_ID --at 19:05` | Schedule a prepared draft |
| `./ig publish-draft JOB_ID --now` | Schedule a prepared draft for the next worker pass |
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
| `drafts/` | Prepared posts waiting for a publish time |
| `queue/` | Waiting jobs |
| `done/` | Published jobs, with post ids |
| `failed/` | Failed, missed, or cancelled jobs |
| `media/` | Normalized files ready to post |
| `logs/` | Logs |
| `reports/` | Output from `./ig report` |

On the Docker server, `accounts.json` and all the state folders live under `data/`
(mounted into the container as `/data`). Locally they stay in the paths above.

---

## Run it on a server (Docker)

The bot runs as a Docker container. The image has Python and ffmpeg inside it; the
container restarts itself unless stopped. It has no web server, so it needs no ports
and no Traefik labels.

The GitHub Actions workflow does the deploy: push to `main` (or **Actions → Deploy → Run
workflow**). It runs the offline test, builds the Docker image, pushes it to GitHub
Container Registry, then pulls and restarts it on the server. Server setup, GHCR access,
and secrets: [docs/deploy.md](docs/deploy.md).

To update by hand on the server:

```bash
cd /opt/ig-agent
bash deploy/docker-up.sh
docker compose logs -f worker
```

On the server, `.env` stays in `/opt/ig-agent/` and `accounts.json` goes in
`/opt/ig-agent/data/`.

---

## Offline test

```bash
./ig verify
```

Starts a fake Meta server and a fake S3 server. It publishes a Reel, a feed image
and a Story photo, simulates a lost reply, a retry and a missed job, and checks
each result. Nothing leaves your machine and nothing is posted.
