# Instagram publisher — start here

Status: workspace created 2026-12-15. No code yet; this file is the plan.
The Facebook bot lives in `../fb-agent` and keeps working. Do not edit it.

## What we are building

A separate bot that publishes finished media to Instagram accounts. It does not
invent post ideas or make the videos. You supply a video or image, a caption and a
publish time; the bot checks the file, publishes it as a feed post, a Reel or a
Story, and records what happened. It can optionally generate the image for a
regular feed post from a prompt.

Why it is separate from the Facebook bot:

- The Facebook bot handles one square still, one Page, and scheduling done by
  Facebook itself.
- The Instagram bot needs video files, several accounts, a public address for
  images, per-account time zones and its own timer.
- Keeping them apart means the working Facebook publisher is not touched.

## v1 scope

In:

- one Instagram account first, stored in an account registry built for many;
- feed image, Reel, Story (photo and video);
- a job = account + format + caption + media file + publish time;
- videos uploaded straight to Meta (no public URL needed for video);
- image hosting for feed images and photo Stories;
- a local worker (timer) that publishes due jobs, retries failures, records
  status and cannot publish the same job twice;
- optional image generation for feed posts.

Out (for now): writing post text from topics, video editing, analytics, comment
replies, carousels, onboarding of accounts owned by other people.

## Facts the code will rely on

Publishing is two calls: create a media container, wait until it is ready, then
publish that container. Store the container id before publishing so a retry
cannot create a second post.

Sources: [Content Publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing)
and [IG User Media reference](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media/).

| Format | Input | Limits |
| --- | --- | --- |
| Feed image | `image_url` (public address Meta can download) | JPEG, max 8 MB, aspect ratio 4:5 to 1.91:1 |
| Reel | video file uploaded to Meta, or `video_url` | MP4/MOV, H.264 + AAC, 3 seconds to 15 minutes, max 300 MB, max 1920 px wide, 23–60 fps, max 25 Mbps |
| Story photo | `image_url` (public address) | JPEG, max 8 MB, 9:16 |
| Story video | video file uploaded to Meta, or `video_url` | 3 to 60 seconds, max 100 MB, 9:16 |

Other rules:

- Each account can publish at most 100 posts through the API in 24 hours
  (carousels count as one). Check it with `GET /{ig-user-id}/content_publishing_limit`.
- There is no reliable native scheduling in the public API. The bot must run its
  own timer. Meta has a scheduled-publish parameter for Instagram, but it is
  gated to accounts on a whitelist, so do not build on it.
- Stories disappear 24 hours after they are published. Use them as same-day
  teasers, not as a queue weeks ahead.
- Stories have no caption area: the words must be inside the image or video.
  Link, poll and location stickers cannot be added through the API.
- Feed captions cannot carry clickable links either. Caption limit is 2,200
  characters and 30 hashtags.
- Direct video upload ("resumable upload") is the reason video needs no hosting.
  Images still need a public URL. See [Resumable uploads](https://developers.facebook.com/documentation/instagram-platform/content-publishing/resumable-uploads).

## Accounts

Use the same Meta app as `fb-agent`. Each Instagram account must be a
professional (Business or Creator) account linked to a Facebook Page.

Planned record per account, kept in `accounts.json` (gitignored, chmod 600):

```json
{
  "name": "constructief",
  "ig_user_id": "1784...",
  "page_id": "123...",
  "access_token": "EAAG...",
  "timezone": "Europe/Brussels"
}
```

The registry lets one worker serve many accounts. Each account's posting times
are wall-clock times in its own time zone, as `POST_TZ` is for the Facebook bot.

Standard Access of the Meta app is enough for accounts you administer, because
you have a role on the app. Publishing to accounts owned by other people needs
Advanced Access (App Review + Business Verification). Decide whether that is in
scope before promising it.

## Setup once per app and account

1. In the existing Meta app, add the Instagram use case/product through
   **Instagram API with Facebook Login**. Do not switch the app to Instagram
   Login; that would break the Page-token method the Facebook bot uses.
2. Tick the permissions `instagram_basic`, `instagram_content_publish`,
   `pages_show_list`, `pages_read_engagement`.
3. Make the Instagram account professional and link it to the Page.
4. Mint a fresh Page token with the new permissions (Graph API Explorer, fresh
   short-lived user token, then the token exchange). The Page token already in
   `../fb-agent/.env` lacks the Instagram permissions; it is not copied here and
   must not be reused.
5. Read the Instagram id: `GET /{page-id}?fields=instagram_business_account`.
6. Create `accounts.json` with the name, ids, token and time zone.

App credentials and the OpenAI key stay in `.env`; account tokens go in
`accounts.json`.

## Credentials now in this folder

`.env` was created on 2026-12-15 by copying these keys from `../fb-agent/.env`:
`FB_APP_ID`, `FB_APP_SECRET`, `OPENAI_API_KEY`, `OPENAI_MODEL`.

Not copied: the Page and user tokens (they lack Instagram permissions; the new
app will mint its own) and the Reddit credentials (not used here).

The Facebook bot still reads its own copy. Nothing was removed from `fb-agent`.
If you want the shared keys removed from there, say so; the Facebook bot will
stop working until they are put back.

## Planned folder layout

```
ig-agent/
  .env                 app keys and OpenAI key (already here)
  accounts.json        per-account ids + tokens (to create; gitignored)
  inbox/               media you drop in
  queue/               one JSON per publication job (source of truth)
  done/                finished jobs, with Meta's post ids
  media/               generated or normalized files
  logs/
  scripts/
    ig_api.py          Graph calls: token check, container create/status/publish
    ig_jobs.py         submit / list / cancel jobs
    ig_media.py        validate files; crop to 9:16 when needed; direct upload
    ig_imagegen.py     optional image generation (reuse fb-agent's approach)
    ig_worker.py       timer: publishes due jobs
```

## Image generation

- Copy the brand inputs when we start: `../fb-agent/data/persona.txt`,
  `../fb-agent/data/cta.txt`, `../fb-agent/shared/image_style.txt`.
- A square 1024x1024 image is a valid feed post. For a photo Story the frame
  must be 9:16 (1080x1920); the image provider's tallest option is 1024x1536
  (2:3), so a crop/pad step is needed for generated Story photos. Video Stories
  avoid this.
- Instagram captions cannot carry a clickable link. Keep the call to action but
  point to the profile ("link in bio") or put it in the picture.

## Milestones

- **M0 — skeleton.** Load `.env`, read `accounts.json`, Graph helper, `check`
  command that prints the account name and token status.
- **M1 — one live publish.** First format end to end (Reel first if the image
  host is not decided, because video needs no host). Dry-run plus one real post.
- **M2 — all three formats.** Feed image and Story need the public image host.
- **M3 — worker.** Due jobs in each account's time zone, retry, status, cancel,
  the 100-posts-per-24-hours guard.
- **M4 — image generation** and brand inputs for regular feed posts.
- **M5 — many accounts.** Add-account flow, per-account queue and tokens. Only
  if clients are in scope: App Review and Business Verification.

Each milestone is tested with one real post before the next starts.

## Open decisions

1. **Image host:** Cloudflare R2 or S3 bucket, or a public folder on the
   website? Needed for feed images and photo Stories; not for Reels.
2. **Where the worker runs:** this laptop, or an always-on server? A laptop that
   sleeps cannot be relied on for scheduled posts.
3. **First account and first format** for the live test.
4. **Image generation:** build it in, or only publish files you supply? Earlier
   you said the app should also generate images; confirm before M4.
5. **Clients:** will the bot publish to accounts owned by other people? If yes,
   start App Review and Business Verification early.

## First actions next session

1. Get answers to open decisions 1–3 at least.
2. Add the Instagram permissions to the Meta app, mint the new token and read
   the Instagram account id.
3. Create `accounts.json`.
4. Scaffold M0 and test one publish.
