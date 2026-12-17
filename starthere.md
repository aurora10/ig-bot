# Instagram publisher — implementation plan (v2)

Status: rewritten 2026-12-15 after reviewing v1 (kept as `starthere.v1.md`).
**Build: M0–M4 code written and verified offline. Live on 2026-12-17: first Reel and
first feed image published to @constructief_bouw; S3 image host working. Remaining:
deploy the worker to the server (Docker + GitHub Actions) and a live multi-account
test.** See `README.md` for usage. The Facebook bot lives in `../fb-agent` and keeps
working. Do not edit it.

## What we are building

A separate bot that publishes finished media to Instagram accounts. You drop in a video
or image, a caption, and a publish time; the bot checks the file, fixes it if needed,
publishes it as a feed post, a Reel, or a Story, and records what happened. It can
publish to several accounts you administer, each with its own time zone. It does not
write post text, edit video, or read analytics.

## Decisions locked in this session

These came from you on 2026-12-15 and the plan below is built on them:

1. **Worker runs on an always-on server**, not this laptop.
2. **Image host is S3 or Cloudflare R2**, with a stable public URL.
3. **First live format is a Reel** (needs no image host). Account: `constructief`
   (Instagram `@constructief_bouw`, id `17841440950481404`; timezone Europe/Brussels).
4. **Image generation is deferred.** v2 publishes files you supply; image-from-prompt
   comes later.
5. **Only accounts you administer.** No App Review, no Business Verification.
6. **Catch-up:** if the server was down at the due time, publish late if within a
   **30-minute grace window**; otherwise mark the job `missed`.
7. **Failures surface through a `report` command** you run; no push notifications.
8. **Media is auto-fixed with ffmpeg** (crop, resize, transcode) rather than rejected.
9. **Token setup is Instagram API with Unified Login** (Meta's recommended setup), using
   a Business Integration System User token (SUAT) that shows Expiration: Never. No
   Facebook Page token is needed.

## What changed from v1

The v1 plan was right about the two-call publish and most limits, but it would have
double-posted or lost posts in three situations, and it left the timer's edge cases
undefined. v2 fixes:

- **Publish is made safe against a lost reply.** The container's `status_code` is the
  only source of truth; the worker never re-publishes blindly. See "The publish
  transaction".
- **Crash recovery is explicit.** A job left mid-publish is reconciled against Meta on
  restart, not trusted from the local file.
- **All four container states are handled** (`FINISHED`, `IN_PROGRESS`, `ERROR`,
  `EXPIRED`, plus `PUBLISHED` after the fact), not just "ready / not ready".
- **Media validation uses ffprobe, not eyeballing**, and ffmpeg normalizes to the exact
  limits below.
- **The image host serves stable URLs only** — never short-lived presigned links.
- **Catch-up, DST, locking, atomic writes, rate limits, and failure reporting are all
  defined**, where v1 said only "own timer".

## Facts the code relies on

Publishing is two calls plus polling: create a media container, poll until it is ready,
then publish it. Store the container id before publishing.

Sources: [Content Publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing),
[IG User Media reference](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media/),
and [Resumable uploads](https://developers.facebook.com/documentation/instagram-platform/content-publishing/resumable-uploads).

### Per-format limits

| Format | Input | Limits |
| --- | --- | --- |
| Feed image | `image_url` (public address Meta can download) | JPEG (not MPO/JPS), max 8 MB, ratio 4:5–1.91:1, width 320–1440 px, sRGB |
| Reel | resumable upload to Meta, or `video_url` | MOV/MP4, H.264 or HEVC, AAC ≤48 kHz (mono/stereo), 3 s–15 min, max 300 MB, max 1920 px wide, 23–60 fps, max 25 Mbps, closed GOP, 4:2:0, progressive, moov atom first, no edit lists; aspect 0.01:1–10:1 required, 9:16 recommended |
| Story photo | `image_url` (public address) | JPEG, max 8 MB, sRGB; 9:16 recommended |
| Story video | resumable upload to Meta, or `video_url` | same codec rules as Reel; 3–60 s, max 100 MB; aspect 0.1:1–10:1 required, 9:16 recommended |

The bot still normalizes every image and video to 9:16 for Reels and Stories even though
Meta only recommends it — a guaranteed frame beats an unexpected crop. Verified against
the [IG User Media reference](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media)
and [Content Publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing).

### The publish transaction (the part that must not be wrong)

The container's `status_code` field is the only honest signal. Do not guess from timing.

```
1. POST /{ig-user-id}/media          -> container id. Save it to the job BEFORE anything else.
2. GET  /{container-id}?fields=status_code,status   about once a minute, ceiling ~5 min:
     FINISHED    -> go to step 3
     IN_PROGRESS -> poll again
     ERROR       -> permanent: record status (subcode), mark job failed, do NOT retry
     EXPIRED     -> the container was never published within 24 h; create a NEW
                    container and restart step 2 (not a seconds-scale race)
3. Re-read status_code immediately before publishing (the guard):
     FINISHED    -> POST /{ig-user-id}/media_publish {creation_id}
     PUBLISHED   -> the post already went out (we lost the earlier reply). Recover the
                    post id, mark published. Do NOT publish again.
4. Publish reply:
     success     -> store the returned id (the post id), move job to done
     network/timeout error
                 -> do NOT blind-retry. Poll the container once more:
                       FINISHED   -> publish again (it had not gone out)
                       PUBLISHED  -> recover id, mark published
     API error that clearly says "not published" -> back off and retry, or fail
```

The reason for step 3/4: Meta's `media_publish` has **no idempotency key**, and in the
field it returns either the Reel id again or an error (`24` / `2207006`) for an
already-published container. `status_code == PUBLISHED` is the reliable "it already
went out" signal. This is documented across Meta's container reference and third-party
runbooks ([IG Container reference](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-container),
[status troubleshooting](https://ferryman.io/blog/instagram-media-container-status-troubleshooting)).

**Recovering the id when a publish reply was lost:** query
`GET /{ig-user-id}/media?fields=id,timestamp,permalink`, take the newest post whose
`timestamp` matches our publish attempt within ±2 minutes, and store that. If nothing
matches, mark the job `published` with `media_id: "unknown"` and say so in `report` so
a human verifies — never a second post.

### Other rules

- Each account can publish at most **100 posts per 24 hours** (carousels count as one).
  Check with `GET /{ig-user-id}/content_publishing_limit?fields=quota_usage` before
  publishing; if the quota is exhausted, defer the job to the next window.
- An account can create at most **400 containers per rolling 24 hours**, and a container
  expires 24 hours after it was created. Meta recommends polling a container about once
  a minute for no more than 5 minutes.
- The Graph API also rate-limits API calls (Meta's current publishing docs do not state
  a fixed number). The worker spaces container polls, backs off on throttling errors,
  and defers jobs rather than hammering. See "Rate budget".
- Publishing fails if the Page requires **Page Publishing Authorization (PPA)** that has
  not been completed, or if the Page requires two-factor authentication and the Facebook
  user has not done it. The API cannot tell you in advance; the error appears on publish.
  Tell app users to complete both.
- Permissions for content publishing: `instagram_basic` and `instagram_content_publish`.
  The setup we use is **Instagram API with Unified Login**, whose access token is a
  Business Integration System User token (SUAT); no Facebook Page token is needed. The
  legacy Facebook Login setup also needs `pages_read_engagement`, plus `ads_management`
  or `ads_read` when the Page role came through Business Manager.
- Image posts support optional `alt_text` (≤1,000 characters). Reels and Stories do not.
- JPEG is the only supported image format (MPO and JPS are rejected). The bot always
  writes JPEG, so a PNG/WebP input is converted at submit time.
- There is no reliable native scheduling in the public API. The bot runs its own timer.
  Meta's scheduled-publish parameter is gated to a whitelist; do not build on it.
- Stories disappear 24 hours after publishing, and Stories have no caption area (words
  must be inside the media). A Story job with a caption is rejected at submit.
- Feed captions carry no clickable links. Limit 2,200 characters, 30 hashtags, and 20
  @-mentions. The bot enforces these at submit.
- Direct video upload (resumable upload) is why video needs no hosting. Images still
  need a public URL.
- **The Meta app must be Live, not in Development.** In Development, Instagram posts can
  be invisible to everyone except you — `fb-agent` already hit this exact failure.
- **Token lifecycle:** the Unified Login system-user token is used directly (no exchange
  step) and its configuration shows Expiration: **Never**. Meta still invalidates tokens
  if the app sits **90 days idle** or access is revoked. `check` reads the token's expiry
  from `debug_token`.

## The job model

A job = one account + one format + one media file + one caption + one publish time.

You normally do not create jobs by hand: drop a media file plus a same-name `.txt`
caption into `inbox/`, and the worker ingests it. Video defaults to a Reel, image to a
feed post; `-story` in the filename makes a Story; `format:` and `account:` lines in the
txt override. The ingest assigns the next free slot every 2 days at 19:05 in the account
timezone and moves handled files to `inbox/processed/` (errors to `inbox/rejected/`).

### State machine

```
pending ──> validating ──> validated ──(due time)──> uploading ──> container_ready
              │                                                          │
              └───────────────> failed (bad file/caption)                │
                                                                         ▼
             published <── publishing <── container_ready <── (guard re-read)
                  ▲             │
                  └─────────────┘   (reconcile loop)
```

Final states: `published`, `failed` (permanent), `cancelled` (you cancelled before
publish), `missed` (due time passed the grace window while the worker was down).

- `uploading` applies to video (resumable upload). Images skip to `container_ready`
  (their URL is already hosted).
- `container_ready` means the container id is stored but the post is not yet confirmed.
  This is the state that must survive a crash.
- `publishing` means a publish call was sent and its result is not yet known.

### Job file schema

One JSON file per job in `queue/`, named by id. Writes are **atomic**: write to
`queue/.tmp-<id>` then `os.replace` to the final name, so a crash never leaves a torn
file. The worker holds an exclusive lock (`run.lock`) so submit and worker never write
the same file at once.

```json
{
  "job_id": "8f3c…",
  "account": "constructief",
  "format": "REEL",                     // REEL | FEED_IMAGE | STORY_PHOTO | STORY_VIDEO
  "media_file": "media/8f3c.mp4",       // normalized file
  "caption": "…",                       // empty for Stories
  "publish_at_local": "19:05",
  "timezone": "Europe/Brussels",
  "publish_at": "2026-12-20T18:05:00Z", // resolved once at submit (UTC)
  "status": "validated",
  "attempts": 0,
  "container_id": null,
  "media_id": null,
  "permalink": null,
  "error": null,
  "created_at": "…",
  "updated_at": "…"
}
```

`publish_at` is resolved to an absolute instant once, at submit time, using the
account's IANA time zone — so a 19:05 slot stays 19:05 wall-clock across daylight-saving
changes, and the worker only ever compares `now >= publish_at`.

### Submit-time validation (before anything reaches Meta)

- Caption ≤ 2,200 characters, ≤ 30 hashtags (count lines starting with `#`).
- Story jobs must have no caption; reject with a clear message.
- Media exists and is readable; `ffprobe` reads real dimensions, codec, fps, duration,
  bitrate — never trust the file extension.
- Normalize with ffmpeg to the limits table, then re-probe to confirm the result.
- The 100-posts/24h quota is checked at publish time, not submit time (a submit far
  ahead can't know future quota).

## Folder layout

```
ig-agent/
  .env                 app keys, OpenAI key, PUBLIC_MEDIA_BASE_URL, image-host keys
  accounts.json        per-account ids + tokens + time zone (gitignored, chmod 600)
  inbox/               media you drop in
  drafts/              prepared posts waiting for a publish time
  queue/               one JSON per job (source of truth)
  done/                finished jobs, with Meta's post ids and permalinks
  failed/              failed/missed jobs, with the error recorded
  media/               normalized files (gitignored)
  logs/
  reports/             generated by `report`
  run.lock             worker lock (gitignored)
  scripts/
    ig_api.py          Graph calls: token/app check, container create/status/publish,
                       quota, reconcile, media-list lookup
    ig_jobs.py         submit / list / cancel / report
    ig_media.py        ffprobe validation + ffmpeg normalization
    ig_host.py         upload image to R2/S3, return stable public URL
    ig_worker.py       the timer: publishes due jobs, retries, reconciles on startup
    mock_meta.py       a fake Meta server for offline tests
  verify.sh            offline pipeline test (no network, no spend, no real post)
```

## Image hosting (R2/S3)

- Upload the normalized JPEG to the bucket, then publish the **stable public URL**
  (public-read object, or a custom domain). Store the object key in the job so it can be
  cleaned up.
- **Never** use a presigned URL: Meta may fetch the image later and may retry, and an
  expired presigned link fails the publish.
- Set `Content-Type: image/jpeg` on upload.
- Delete the object after the job is `published` plus a 24-hour grace (Meta has finished
  fetching by then). Keep the local `media/` copy for the archive.

## The timer and server

- Runs as a persistent loop in a **Docker container** (`restart: unless-stopped`), not
  cron — it must hold a lock and keep polling a container mid-publish across restarts.
  The GitHub Actions workflow builds the image and restarts the container.
- Every loop (say every 20 s): take the lock, find jobs where
  `publish_at <= now`, and publish them.
- **Catch-up grace window (30 min):** a job is published late if it is still within
  `publish_at + 30 min`; older jobs are marked `missed` and appear in `report`.
- **DST:** handled by resolving `publish_at` from the IANA zone at submit; the worker
  compares instants, so it never double-fires or skips a repeated wall-clock hour.
- **On startup:** before publishing anything, sweep `queue/` for jobs in
  `uploading` / `container_ready` / `publishing` and reconcile each against Meta
  (poll the container, recover the id if `PUBLISHED`). This is the crash-recovery pass.

## Retry and rate budget

- **Retryable** (transient network error, HTTP 5xx, rate-limit 4xx): exponential backoff
  (2 s, 4 s, 8 s, … capped at 5 min), max N attempts (e.g. 5), then `failed`.
- **Permanent** (file rejected, `ERROR` container status, permission error, bad token):
  no retry; record `error` and move to `failed/`.
- **Rate budget per account:** one quota check before publish. Track used quota in
  memory and re-check on the API's own quota error.
- **Call budget:** each publish is ~1 create + up to 10 polls + 1 publish. With several
  accounts this stays far under 200/hour; if a poll backoff is hit, the worker sleeps and
  resumes rather than hammering.

## Failure and reporting

`./ig report` prints, per account: every job and its state, the next due job, any
`failed`/`missed` jobs with their error, and the published posts with permalinks. A
failed job is never silent — it sits in `failed/` and shows in `report` until you act.

Commands:

| Command | Purpose |
| --- | --- |
| `ig check` | token (expiry + permissions) + account + page link + quota |
| `ig token <short-user-token>` | mint a long-lived Page token (`--page-id`, `--account`) |
| `ig add-account NAME ...` | write one account into `accounts.json` |
| `ig accounts` | list accounts |
| `ig submit <file> <format> --caption … --at 19:05 [--account …]` | validate, normalize, queue |
| `ig submit ... --draft` | validate and prepare a post; no publish time yet |
| `ig submit ... --dry-run` | validate and print the plan; nothing queued |
| `ig drafts` | list prepared drafts |
| `ig publish-draft <job-id> --at HH:MM` | give a draft a publish time and queue it |
| `ig list` | queue with states and next due time |
| `ig cancel <job-id>` | cancel before publish |
| `ig report` | failures, missed, published, quota |
| `ig ingest` | turn files dropped in `inbox/` into scheduled posts |
| `ig push FILE --caption "..."` | send a file + caption to the server inbox over SSH |
| `ig verify` | one end-to-end run against the mock, nothing real |
| `ig worker` | start the timer (what the Docker container runs) |

## Security

- `.env` and `accounts.json` are gitignored and `chmod 600`. Tokens live only there.
- Logs must never print access tokens, app secrets, or the full image URL with any
  signed query parameters.
- `accounts.json` holds one token per account; no token appears in two places.

## Milestones (each tested with one real post before the next starts)

- **M0 — skeleton.** Load `.env`, read `accounts.json`; `ig check` prints account name,
  token status (`expires: never`, has `instagram_content_publish`), page link, and quota.
  (App Live mode is set by hand in the Dashboard; the API does not expose it.)
  `verify.sh` passes. **Accept:** `check` is green on the real account.
- **M1 — one live Reel.** Full path: submit → validate/transcode → resumable upload →
  container → poll → publish → done with permalink. Dry-run against the mock, plus one
  real Reel. **Accept:** one real Reel is live and recorded; a `kill -9` mid-publish then
  restart produces no second post (tested in the mock).
- **M2 — feed image and Story photo.** R2/S3 host live; image validate/crop/normalize;
  publish both formats. **Accept:** one real feed image and one real Story photo go out.
- **M3 — worker on the server.** Due jobs publish on time; retry/backoff; startup
  reconciliation; 100-posts/24h and call budget; 30-minute catch-up; `report`. Docker
  container with `restart: unless-stopped`, deployed by GitHub Actions. **Accept:** a
  queued Reel publishes on schedule from the server, and a missed-time job is either
  published late or marked `missed`.
- **M4 — many accounts.** Add-account flow; per-account queue, token, and time zone.
  **Accept:** two accounts publish on their own clocks.
- **M5 (deferred) — image generation** from a prompt for feed posts, reusing
  `fb-agent`'s provider and `shared/image_style.txt`. Carry over the cost guard: test one
  image before a batch, and keep a quality lever.

## Setup runbook (done once; current as of 2026-12-16)

Meta now recommends **Instagram API with Unified Login**; the Page-token "Facebook Login"
setup is legacy. The bot uses a Business Integration System User access token (SUAT), so
no Facebook Page token is needed. Docs:
[Get started with Unified Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/get-started),
[Instagram Platform overview](https://developers.facebook.com/documentation/instagram-platform/overview).

1. In the Meta app, open **Use Cases → Manage messaging & content on Instagram →
   Customize**. (Use cases sit behind the Use Cases left-menu item / Dashboard cards in
   the current dashboard.)
2. Select **API setup with Unified login**.
3. **Configure your app:** create or pick a Facebook Login for Business configuration.
   Keep the **Instagram account** asset and make sure `instagram_basic` and
   `instagram_content_publish` are in its permissions. Register an HTTPS redirect URL
   (e.g. the website home page) if asked. The configuration we use shows **System-user
   access token (SUAT)**, Expiration **Never**.
4. **Generate access tokens:** **Add account** → invite `@constructief_bouw` as an
   **Instagram Tester** → accept the invite in Instagram on the web (**Settings →
   Website permissions → Apps and websites → Tester Invites**) → **Generate token** and
   complete the login. The token is shown only once; copy it.
5. Confirm it with `GET /me/assigned_instagram_accounts?fields=id,username` → returns
   `17841440950481404` / `constructief_bouw`.
6. Save the account (no page id needed):
   `./ig add-account constructief --ig-user-id 17841440950481404 --token <token> --timezone Europe/Brussels`
   then `./ig check`.
7. Keep the app **Live**.
8. Create the R2/S3 bucket, set `PUBLIC_MEDIA_BASE_URL` and the host keys in `.env`.
9. Provision the Docker server, put `.env` at `/opt/ig-agent/.env` and `accounts.json`
   at `/opt/ig-agent/data/accounts.json`, then deploy with GitHub Actions (the image
   contains ffmpeg and ffprobe). See `docs/deploy.md`.

## Open items to fill in

- The **account name** for the first live Reel (M1).
- The **R2/S3 bucket and public domain** to use.
- The **server host** (which VPS/provider) for M3.
