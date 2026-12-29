# 🎬 Instagram Reel Studio & Publisher

<p align="left">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Node.js-22%2B-339933?style=for-the-badge&logo=nodedotjs&logoColor=white" alt="Node.js 22+" />
  <img src="https://img.shields.io/badge/Remotion-4.x-0B84F3?style=for-the-badge&logo=react&logoColor=white" alt="Remotion" />
  <img src="https://img.shields.io/badge/FFmpeg-H.264%20%2F%20AAC-007808?style=for-the-badge&logo=ffmpeg&logoColor=white" alt="FFmpeg" />
  <img src="https://img.shields.io/badge/OpenAI-Planner%20%26%20Edits-412991?style=for-the-badge&logo=openai&logoColor=white" alt="OpenAI" />
  <img src="https://img.shields.io/badge/Instagram_API-v27.0-E4405F?style=for-the-badge&logo=instagram&logoColor=white" alt="Instagram API" />
  <img src="https://img.shields.io/badge/Docker-Worker-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker" />
</p>

Turn a detailed prompt + your photos/videos into **animated iconographic Instagram Reels**, refine both **Content** and **Visual Style** in a local Web GUI, preview every frame with IG safe-zone overlays, and publish on a safe, automated schedule.

```mermaid
flowchart LR
    A["📝 Brief & Assets<br/>Prompt · Photos · Videos · Audio"] --> B["💬 Clarify (Q&A)<br/>Smart AI Questions"]
    B --> C["🎨 Preview & Refine<br/>Content Tab · Visual Style Tab"]
    C --> D["🚀 Approve & Schedule<br/>1 or Many Reels · Series Slots"]
    D --> E["✅ Instagram Publisher<br/>thumb_offset · Safe Publish"]

    style A fill:#1b2634,stroke:#E5A54B,stroke-width:2px,color:#F4EFE6
    style B fill:#1a2930,stroke:#5BB4B6,stroke-width:2px,color:#F4EFE6
    style C fill:#2a1f16,stroke:#F97316,stroke-width:2px,color:#F4EFE6
    style D fill:#1f1c33,stroke:#A78BFA,stroke-width:2px,color:#F4EFE6
    style E fill:#132a22,stroke:#34D399,stroke-width:2px,color:#F4EFE6
```

> [!NOTE]
> The original publisher architecture plan is kept in [starthere.md](starthere.md).

---

## ✨ What You Need

| Requirement | Color Tag | Used For |
| --- | --- | --- |
| **Python 3.11+** | 🔵 Core | Studio backend, publisher worker, CLI |
| **ffmpeg / ffprobe** | 🟢 Media | Validation, audio loudness, H.264 / BT.709 / AAC finalize |
| **Node.js 22+ & npm** | 🟡 Studio Only | Remotion animated video renderer *(not needed on the server)* |
| **OpenAI API key** | 🟣 AI | Clarifying Q&A, storyboards, Content & Visual Style AI edits |
| **Meta App (Unified Login)** | 🔴 Instagram | Never-expiring system-user token (`instagram_basic`, `instagram_content_publish`) |
| **S3 / Cloudflare R2** *(optional)* | 🟠 Images | Needed only for `feed_image` and `story_photo` *(Reels upload directly)* |

---

## ⚡ One-Time Setup

### 1. Install Python dependencies

```bash
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

Without `uv`:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 2. Install Reel Studio (Remotion)

Run this once on the machine where you generate and preview Reels:

```bash
npm --prefix studio install
```

> [!TIP]
> On your first render, Remotion automatically downloads and caches headless Chromium inside `studio/node_modules/.remotion/`.

### 3. Configure `.env`

Copy `.env.example` to `.env` and fill in your values:

- 🟣 `OPENAI_API_KEY` and `OPENAI_MODEL` — Reel Studio planning & AI editing
- 🔴 `FB_APP_ID` and `FB_APP_SECRET` — `./ig check`
- 🟠 `S3_*` and `PUBLIC_MEDIA_BASE_URL` *(optional)* — `feed_image` / `story_photo`
- 🔵 `IG_REMOTE` and `IG_REMOTE_INBOX` *(optional)* — `./ig push` to your server

### 4. Add your Instagram account

```bash
./ig add-account constructief \
  --ig-user-id 17841440950481404 \
  --token 'EAA...' \
  --timezone Europe/Brussels
```

Get the token in your Meta app: **Use Cases → Manage messaging & content on Instagram → Customize → API setup with Unified login → Generate access tokens**. No Facebook Page token is needed.

### 5. Verify connection

```bash
./ig check
```

Expected output: `check: ok`, `token valid: True`, `expires: never`, `missing permissions: none`, and `@constructief_bouw`.

---

## 🎨 Create & Publish with the Web GUI

```bash
./ig gui
```

Opens **`http://127.0.0.1:8765`** in your browser.
*(Shortcut: `./ig gui demo-constructief` opens a specific Reel, `--port 8766` changes the port, `--no-browser` skips auto-open.)*

### The 4-Step Workflow

#### 1️⃣ Brief & Assets
- Write a detailed prompt describing the topic, numbers/facts, audience, and CTA.
- Drag and drop **photos** (`.jpg`, `.png`, `.webp`), **videos** (`.mp4`, `.mov`, `.m4v`, `.webm`), or **audio** (`.mp3`, `.wav`, `.m4a`, `.aac`), or **import from `inbox/`** with one click.
- Pick your **Brand**, **number of Reels (`1`–`5`)**, and **scenes per Reel (`4`–`7`)**.

#### 2️⃣ Clarify (Smart Q&A)
- Click **Continue & Ask Questions →**. The AI director asks up to **4 concise questions** with clickable option chips and custom text inputs (or click **Skip Q&A & Generate Now**).

#### 3️⃣ Preview & Refine — Two Separate Tabs!
The right panel splits editing into two clean tabs so copy edits and visual edits never interfere with each other:

| Tab | What You Can Do |
| --- | --- |
| 🔵 **Content** | AI Content Editor chat (*copy, scenes, icons, timing, uploaded media*), Instagram caption editor + **AI Rewrite**, manual scene-by-scene editor (template, background mode `blueprint` / `beams` / `photo` / `video`, duration, Lucide icon, per-scene **AI Redo**), and keyframe **Contact Sheet**. |
| 🟠 **Visual Style** | Dedicated AI Designer chat (*"Change H1s to orange"*, *"Make headlines 15% bigger"*, *"Brighter photo overlay"*), live **color pickers + hex inputs** (H1, Subheadlines, Primary Accent, Secondary Accent, Background, Card Surface), sliders (**Headline Scale**, **Body Scale**, **Overlay Darkness**, **Corner Radius**), **per-scene style overrides**, and **Reset to Brand**. |

> [!TIP]
> Every Reel preview includes an instant **Show IG Safe Zones** toggle (`top 190px`, `bottom 340px`, `right 120px`), **Download MP4**, and full **Version History** with one-click **Undo** / **Restore** across both tabs.

#### 4️⃣ Approve & Schedule (1 or Many Videos)
- Select 1 or multiple rendered Reels and pick your Instagram account:
  - 🟣 **Auto-schedule series**: start date, time (e.g. `19:05`), and spacing (`1`, `2`, `3`, or `7` days) with live slot previews before confirming.
  - 🟡 **Save as Drafts**: stored unscheduled in `drafts/`.
  - 🟢 **Publish Now (starts immediately)**: queues **and** immediately launches a live publish pass, polling until Instagram returns the clickable permalink.

> [!WARNING]
> **Duplicate guard:** Step 4 automatically flags if a selected Reel already has a matching job in `queue/` so you don't accidentally double-post.

#### 📚 Library & Queue
- Reopen any generated Reel to edit or re-render.
- Inspect live `queue/`, `drafts/`, `done/` (with Instagram permalinks), and `failed/`.
- Click **▶ Run Due Jobs Now** to flush waiting local jobs, or **Cancel** on any queued job right from the table.

---

## 🖼️ Thumbnails & Video Quality (Built-In)

> [!IMPORTANT]
> Every rendered Reel is guaranteed to look crisp on the Instagram grid **and** in feed:
> - **No black frame 0:** Scene 0 starts immediately at `opacity: 1` with a readable hero hook right from the first frame.
> - **Explicit cover thumbnail:** On publish, `ig_worker.py` automatically sends `thumb_offset` (~`2000 ms`, overridable via `job["thumb_offset_ms"]`) to Meta's Reels API so Instagram chooses the fully settled hero frame.
> - **IG-compliant output:** `1080×1920`, `30 fps`, H.264 High, `yuv420p`, `bt709`, closed GOP, CRF 19, AAC `48 kHz` stereo, `faststart`.

---

## 🖌️ Brands & Visual Templates

Brand configs live in `brands/<name>.json` (example: [brands/constructief.json](brands/constructief.json)). Adding a new `.json` file automatically adds it to the GUI **Brand** dropdown.

### Default `constructief` Palette

| Role | Color | Hex |
| --- | --- | --- |
| Background | ![#0E1318](https://placehold.co/14x14/0E1318/0E1318.png) | `#0E1318` |
| Card Surface | ![#172029](https://placehold.co/14x14/172029/172029.png) | `#172029` |
| Headlines / Text | ![#F4EFE6](https://placehold.co/14x14/F4EFE6/F4EFE6.png) | `#F4EFE6` |
| Muted Body | ![#A5B3C2](https://placehold.co/14x14/A5B3C2/A5B3C2.png) | `#A5B3C2` |
| Primary Accent | ![#E5A54B](https://placehold.co/14x14/E5A54B/E5A54B.png) | `#E5A54B` |
| Secondary Accent | ![#5BB4B6](https://placehold.co/14x14/5BB4B6/5BB4B6.png) | `#5BB4B6` |
| Danger / Problem | ![#E06C65](https://placehold.co/14x14/E06C65/E06C65.png) | `#E06C65` |

### 7 Animated Scene Templates (`studio/src/scenes/`)
`hero_hook` · `stat_showcase` · `icon_list` · `step_timeline` · `comparison` · `bento_grid` · `cta_outro`

*(Run `npm --prefix studio run studio` to inspect templates in Remotion's native timeline preview.)*

---

## 🧩 Reel Studio CLI (Optional)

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

Optional flags: `--audio FILE`, `--id CUSTOM_ID`, `--no-render` (`create-reel`); `--no-render` (`redo-scene` / `undo-reel`); `--now`, `--date YYYY-MM-DD`, `--at HH:MM` (`approve-reel`).

---

## 🧠 When Is the LLM Used?

Only in **5 creative places** — everything else runs locally with zero API calls:

| Uses OpenAI (🟣) | Runs 100% Locally (🟢) |
| --- | --- |
| Clarifying Q&A (`plan_questions`) | Remotion rendering & `ffmpeg` encoding |
| Storyboard & caption generation | Color pickers, sliders & manual scene edits |
| **Content** tab AI editor chat | Assigning uploaded photos/videos/audio |
| **Visual Style** tab AI designer chat | Safe-zone overlay, contact sheet, Undo/Restore |
| Single-scene **AI Redo** & **AI Rewrite** caption | Scheduling, queue, retries & Instagram publishing |

---

## 📤 Direct Publishing, Inbox & SSH Push

### Publish a finished file directly

```bash
./ig submit myreel.mp4 reel --caption "your caption" --at 19:05
./ig worker            # persistent loop (or --once for a single pass)
```

Formats: `reel`, `feed_image`, `story_photo`, `story_video`.

### Drop files into `inbox/` (auto-schedule)

1. Put the media file in `inbox/` with a sidecar caption file: `myreel.mp4` + `myreel.mp4.txt` (or `myreel.txt`).
2. Add `-story` to the filename for Stories (`photo-story.jpg`, no caption needed).
3. Run `./ig ingest` (or leave `./ig worker` running).

Auto-schedules **every 2 days at 19:05** in the account's timezone. Override with `format: ...` or `account: ...` inside the `.txt`.

### Push to a remote Docker worker (SSH)

```env
IG_REMOTE=albert@your-server
IG_REMOTE_INBOX=/opt/ig-agent/data/inbox
```

```bash
./ig push myreel.mp4 --caption "your caption"
./ig push photo-story.jpg --story
```

Uploads atomically via `.part` + rename so slow transfers are never ingested half-written.

---

## 🛠️ Command Reference

| Command | Group | What It Does |
| --- | --- | --- |
| `./ig gui [REEL_ID]` | 🎨 Studio | Open the Web GUI (`./ig preview` is an alias) |
| `./ig create-reel "PROMPT"` | 🎨 Studio | Plan and render an iconographic Reel |
| `./ig reels` | 🎨 Studio | List generated Reels |
| `./ig redo-scene REEL_ID NUM "INST"` | 🎨 Studio | AI-redo one scene (1-based) and re-render |
| `./ig redo-caption REEL_ID ["INST"]` | 🎨 Studio | Regenerate only the caption |
| `./ig render-reel REEL_ID [--safe-zones]` | 🎨 Studio | Re-render MP4 + contact sheet |
| `./ig undo-reel REEL_ID` | 🎨 Studio | Revert last edit/redo |
| `./ig approve-reel REEL_ID ...` | 🎨 Studio | Send a rendered Reel to `drafts/` or `queue/` |
| `./ig check` | 🔴 Meta | Verify token, permissions, account, quota |
| `./ig submit FILE FORMAT ...` | 🟢 Publisher | Validate, normalize, and queue a post |
| `./ig drafts` / `./ig publish-draft ID ...` | 🟢 Publisher | List or schedule prepared drafts |
| `./ig ingest` / `./ig push FILE ...` | 🟢 Publisher | Ingest local `inbox/` or push via SSH |
| `./ig list` / `./ig cancel JOB_ID` | 🟢 Publisher | Inspect or cancel queued posts |
| `./ig report` | 🟢 Publisher | Show failures, queue, and published posts |
| `./ig worker [--once]` | 🟢 Publisher | Run the publish timer |
| `./ig verify` | 🧪 Test | Run offline mock Meta + S3 pipeline test |
| `./ig accounts` | 🔴 Meta | List configured Instagram accounts |

---

## 🗂️ Folder Layout

| Path | What It Holds |
| --- | --- |
| `.env` | API keys, OpenAI key, S3 keys, SSH settings *(never commit)* |
| `accounts.json` | Instagram account IDs & tokens *(never commit)* |
| `brands/` | Brand JSON configs (palette, tone, language, CTA, hashtags) |
| `studio/` | Remotion project (templates, Lucide icons, bundled fonts, safe zones) |
| `reels/` | Reel specs, rendered MP4s, contact sheets, version history, `_uploads/` |
| `inbox/` | Media drop folder for auto-scheduling or GUI import |
| `drafts/` · `queue/` · `done/` · `failed/` | Job state folders |
| `media/` · `logs/` · `reports/` | Normalized files, logs, reports |

On the Docker server, `accounts.json` and publisher state live in `data/` (mounted as `/data`). `studio/`, `reels/`, and `brands/` stay excluded from the Docker image so the publishing worker stays slim.

---

## 🐳 Server Deployment (Docker + GitHub Actions)

Push to `main` (or run **Actions → Deploy → Run workflow**) to run `verify.sh`, build and push the worker image to GHCR, and restart it over SSH. See [docs/deploy.md](docs/deploy.md).

```bash
cd /opt/ig-agent
bash deploy/docker-up.sh
docker compose logs -f worker
```

---

## 🧪 Offline Test

```bash
./ig verify
```

Spins up local fake Meta and S3 servers — publishes a Reel, feed image, and Story photo, simulates a lost reply, retry, container error, quota guard, and missed job. Nothing leaves your machine and nothing is posted.
