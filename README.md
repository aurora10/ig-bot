# Instagram Reel Studio & Publisher

Create animated iconographic Instagram Reels from a prompt and publish them on a
schedule.

1. **Reel Studio** (runs locally): give it a detailed prompt and upload photos,
   videos, or audio → answer quick clarifying questions if anything is unclear →
   preview the rendered 9:16 Reel(s) with Instagram safe-zone overlays → ask for
   targeted changes to any scene or caption → approve and schedule 1 or many videos.
2. **Publisher** (local or Docker server): checks media with `ffprobe`/`ffmpeg`,
   publishes Reels, feed images, and Stories to one or more Instagram accounts, and
   records every result safely.

The original publisher plan is in [starthere.md](starthere.md).

---

## What you need

- **Python 3.11+** and **ffmpeg** (for checking, finalizing, and converting media).
- **Node.js 22+ / npm** *(for Reel Studio only — not required on the publishing server)*.
- An **OpenAI API key** (`OPENAI_API_KEY` and `OPENAI_MODEL` in `.env`) for prompt
  planning, clarifying questions, and AI scene/caption edits.
- A **Meta app** with the Instagram product (**Instagram API with Unified Login**
  and a system-user token that never expires).
- An **Instagram professional account** (Business or Creator).
- Optional: an **S3 or Cloudflare R2 bucket** for feed images and photo Stories.
  Reels and video Stories upload straight to Meta and need no bucket.

---

## One-time setup

### 1. Install Python dependencies

```bash
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

If you don't have `uv`:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 2. Install Reel Studio (Remotion)

Required only on the machine where you generate and preview Reels:

```bash
npm --prefix studio install
```

On the very first render, Remotion automatically downloads its headless Chromium
binary and caches it in `studio/node_modules/.remotion/`.

### 3. Configure `.env`

Copy `.env.example` to `.env` and fill in your keys:

- `OPENAI_API_KEY` and `OPENAI_MODEL` (used by Reel Studio)
- `FB_APP_ID` and `FB_APP_SECRET` (used by `./ig check`)
- Optional `S3_*` and `PUBLIC_MEDIA_BASE_URL` (needed for `feed_image` / `story_photo`)
- Optional `IG_REMOTE` / `IG_REMOTE_INBOX` (for `./ig push`)

### 4. Add the Instagram account

```bash
./ig add-account constructief \
  --ig-user-id 17841440950481404 \
  --token 'EAA...' \
  --timezone Europe/Brussels
```

The token comes from the Meta app: **Use Cases → Manage messaging & content on
Instagram → Customize → API setup with Unified login → Generate access tokens**.
No Facebook Page token is needed.

### 5. Verify

```bash
./ig check
```

You should see `check: ok`, `token valid: True`, `expires: never`, missing
permissions: `none`, and the account handle `@constructief_bouw`.

---

## Create & schedule Reels with the Web GUI

Start the local Studio web app:

```bash
./ig gui
```

This opens `http://127.0.0.1:8765` in your browser (use `./ig gui REEL_ID` to jump
straight to an existing Reel, or `--port 8766` / `--no-browser` if needed).

### Workflow

1. **Brief & Assets**
   - Write a prompt describing the topic, facts, angle, and CTA.
   - Drag and drop **photos** (`.jpg`, `.png`, `.webp`), **videos** (`.mp4`, `.mov`,
     `.m4v`, `.webm`), or **audio** (`.mp3`, `.wav`, `.m4a`, `.aac`), or import
     existing files from `inbox/` with one click.
   - Choose your brand, **number of Reels (`1`–`5`)**, and **scenes per Reel (`4`–`7`)**.
2. **Clarify**
   - Click **Continue & Ask Questions →**. The AI director asks up to 4 concise
     questions with clickable chips and free-text inputs if anything is unclear
     (or click **Skip Q&A & Generate Now**).
3. **Preview & Refine**
   - Switch between generated Reels in the top batch strip while they render
     sequentially in the background.
   - Preview the looping 9:16 MP4 with an instant **Show IG Safe Zones** toggle and
     scene-by-scene contact sheet.
   - Use **Ask for Changes (AI Editor)** to request targeted updates in plain language
     (for example: *"make scene 2 a bigger stat"*, *"use my uploaded construction video
     on scene 1"*, or *"rewrite the caption shorter"*).
   - Or open any scene card to edit template type, background (`blueprint`, `beams`,
     `photo`, `video`), uploaded asset, duration, icon, and copy directly — or run
     **AI Redo** on just that one scene.
   - Every change saves a snapshot so you can click **Undo** or restore any earlier
     version from **Version History**.
4. **Approve & Schedule**
   - Select 1 or multiple rendered Reels.
   - Choose the Instagram account and schedule mode:
     - **Auto-schedule series**: pick start date, time (e.g. `19:05`), and spacing
       (every 1, 2, 3, or 7 days) and preview every exact slot before confirming.
     - **Save as Drafts** (unscheduled, in `drafts/`).
     - **Publish Now** (next worker pass).
5. **Library & Queue**
   - Reopen any Reel to keep editing, or inspect live `queue/`, `drafts/`, `done/`
     (with Instagram permalinks), and `failed/` jobs.

> To publish scheduled jobs, keep `./ig worker` running (locally or on your Docker
> server).

---

## Reel Studio CLI (optional)

You can also run the same pipeline from the terminal:

```bash
# Generate and render a new Reel from a prompt
./ig create-reel "Explain Constructief's 4 guarantees: screened teams, A1/Limosa compliance, 14-day trial, pay on results. Close with link in bio CTA." \
  --brand constructief \
  --bg inbox/magnific_construction-site_UPqSs7twny.png \
  --scenes 5

# List generated Reels
./ig reels

# Redo just one scene (1-based) and re-render
./ig redo-scene REEL_ID 3 "Switch to a 4-step timeline with crisp icons"

# Rewrite only the caption
./ig redo-caption REEL_ID "Shorter hook, mention Belgium and Netherlands"

# Undo the last edit/redo and re-render
./ig undo-reel REEL_ID

# Re-render manually (add --safe-zones to bake visual IG guides into a debug MP4)
./ig render-reel REEL_ID

# Approve into drafts/ or schedule into queue/
./ig approve-reel REEL_ID --draft
./ig approve-reel REEL_ID --at 19:05 --account constructief
```

Optional flags on `create-reel`: `--audio FILE`, `--id CUSTOM_ID`, `--no-render`.
Optional flags on `redo-scene` / `undo-reel`: `--no-render`.
Optional flags on `approve-reel`: `--now`, `--date YYYY-MM-DD`, `--at HH:MM`.

### Brands & visual templates

Brand configs live in `brands/<name>.json` (for example
[brands/constructief.json](brands/constructief.json)), defining palette, handle,
website, language, tone, audience, default CTA, and hashtags. Add a new JSON file
there to support another account or visual identity.

Available animated Remotion scene templates in `studio/src/scenes/`:
`hero_hook`, `stat_showcase`, `icon_list`, `step_timeline`, `comparison`,
`bento_grid`, and `cta_outro`. Run `npm --prefix studio run studio` if you want
Remotion's own frame-by-frame Studio timeline.

---

## Publish a finished file directly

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
   `myreel.mp4.txt` (or `myreel.txt`).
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

It uploads the file and caption atomically (via `.part` + rename) into the server's
inbox; the running worker picks it up and schedules it on the next free slot.

Optional: `--account NAME` (for several accounts), `--format reel|feed_image|story_photo|story_video`,
and `--dry-run` to print the commands without doing anything.

---

## Useful commands

| Command | What it does |
| --- | --- |
| `./ig gui [REEL_ID]` | Open the Reel Studio Web GUI (`./ig preview` is an alias) |
| `./ig create-reel "PROMPT"` | Plan and render an animated iconographic Reel from a prompt |
| `./ig reels` | List generated Reels |
| `./ig redo-scene REEL_ID NUM "INST"` | AI-redo one scene (1-based) and re-render |
| `./ig redo-caption REEL_ID ["INST"]` | Regenerate only the caption |
| `./ig render-reel REEL_ID [--safe-zones]` | Re-render MP4 + contact sheet |
| `./ig undo-reel REEL_ID` | Revert the last edit or redo |
| `./ig approve-reel REEL_ID --draft\|--now\|--at HH:MM` | Send a rendered Reel into the publisher |
| `./ig check` | Check the token, permissions, account, and post quota |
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
| `.env` | App keys, OpenAI key, S3 keys, SSH push settings (never commit) |
| `accounts.json` | Instagram account ids and token (never commit) |
| `brands/` | Brand configs (palette, tone, language, CTA, hashtags) |
| `studio/` | Remotion project (scenes, icons, fonts, safe-zone overlay) |
| `reels/` | Generated Reel specs, rendered MP4s, contact sheets, version history, and `_uploads/` |
| `inbox/` | Files you drop in for auto-scheduling or import into Reel Studio |
| `drafts/` | Prepared posts waiting for a publish time |
| `queue/` | Waiting jobs |
| `done/` | Published jobs, with post ids |
| `failed/` | Failed, missed, or cancelled jobs |
| `media/` | Normalized files ready to post |
| `logs/` | Logs |
| `reports/` | Output from `./ig report` |

On the Docker server, `accounts.json` and all the publisher state folders live under
`data/` (mounted into the container as `/data`). `studio/`, `reels/`, and `brands/`
are excluded from the Docker image so the publishing worker stays lightweight.

---

## Run the publisher on a server (Docker)

The publishing worker runs as a Docker container. The image has Python and ffmpeg
inside it; the container restarts itself unless stopped. It has no web server, so it
needs no ports and no Traefik labels.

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
