#!/usr/bin/env python3
"""Job commands: submit, list, cancel, report, add-account."""
import argparse
import os
import re
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

from ig_common import (
    accounts_path, atomic_write_json, die, dirs, ensure_dirs, get_account, iso,
    load_accounts, log, now_utc, parse_iso, read_json, rel_media_path,
    resolve_publish_at, save_accounts,
)
from ig_store import list_jobs, load_job, new_job_id, save_job, transition
import ig_media

HASHTAG_RE = re.compile(r"(?<!\w)#\w+")
MENTION_RE = re.compile(r"@[\w.]+")
MAX_CAPTION = 2200
MAX_HASHTAGS = 30
MAX_MENTIONS = 20


def _caption_errors(caption, fmt):
    errs = []
    if fmt.startswith("STORY"):
        if caption.strip():
            errs.append("Stories have no caption area; remove --caption "
                        "(put words inside the media).")
    else:
        if len(caption) > MAX_CAPTION:
            errs.append(f"caption is {len(caption)} chars, over {MAX_CAPTION}.")
        tags = HASHTAG_RE.findall(caption)
        if len(tags) > MAX_HASHTAGS:
            errs.append(f"caption has {len(tags)} hashtags, over {MAX_HASHTAGS}.")
        mentions = MENTION_RE.findall(caption)
        if len(mentions) > MAX_MENTIONS:
            errs.append(f"caption has {len(mentions)} @mentions, over {MAX_MENTIONS}.")
    return errs


def _default_account(explicit=None):
    if explicit:
        return explicit
    accts = load_accounts()
    if len(accts) == 1:
        return next(iter(accts))
    die("pass --account; known accounts: " + ", ".join(sorted(accts)))


def cmd_submit(args):
    fmt = args.format.upper()
    if fmt not in ig_media.ALL_FORMATS:
        die(f"format must be one of: {', '.join(ig_media.ALL_FORMATS)}")
    acct_name = _default_account(args.account)
    acct = get_account(acct_name)
    caption = args.caption or ""

    errs = _caption_errors(caption, fmt)
    if errs:
        die(" ".join(errs))

    src = Path(args.file)
    if not src.exists():
        die(f"file not found: {src}")

    ensure_dirs()
    job_id = new_job_id()
    ext = "jpg" if fmt in ig_media.IMAGE_FORMATS else "mp4"
    dst = dirs()["media"] / f"{job_id}.{ext}"

    try:
        ig_media.normalize(src, dst, fmt)
    except Exception as e:
        die(f"media normalization failed: {e}")

    tz = acct.get("timezone")
    if not tz:
        die(f"account '{acct_name}' has no timezone in accounts.json")

    if args.draft and args.dry_run:
        log(f"dry-run: valid {fmt} for account '{acct_name}' (draft, no publish time)")
        try:
            dst.unlink()
        except OSError:
            pass
        return

    publish_at = None
    local_txt = None
    local_dt = None
    if not args.draft:
        if args.now:
            publish_at = now_utc()
            local_dt = publish_at.astimezone(ZoneInfo(tz))
            local_txt = local_dt.strftime("%H:%M")
        else:
            if not args.at:
                die("pass --at HH:MM, --now, or --draft")
            publish_at = resolve_publish_at(args.date, args.at, tz)
            local_dt = publish_at.astimezone(ZoneInfo(tz))
            local_txt = args.at

        if args.dry_run:
            log(f"dry-run: valid {fmt} for account '{acct_name}'")
            log(f"dry-run: would publish at {local_dt.strftime('%Y-%m-%d %H:%M')} "
                f"{tz} ({iso(publish_at)} UTC)")
            log("dry-run: nothing queued, nothing sent")
            try:
                dst.unlink()
            except OSError:
                pass
            return

    job = {
        "job_id": job_id,
        "account": acct_name,
        "format": fmt,
        "media_file": rel_media_path(dst),
        "caption": caption,
        "publish_at_local": local_txt,
        "timezone": tz,
        "publish_at": iso(publish_at) if publish_at else None,
        "status": "draft" if args.draft else "validated",
        "attempts": 0,
        "container_id": None,
        "media_id": None,
        "permalink": None,
        "error": None,
        "created_at": iso(now_utc()),
        "updated_at": iso(now_utc()),
    }
    if args.draft:
        atomic_write_json(dirs()["drafts"] / f"{job_id}.json", job)
        log(f"drafted {job_id}  {fmt}  {acct_name}  (no publish time)")
        log(f"media: {dst}")
        return
    save_job(job)
    log(f"queued {job_id}  {fmt}  {acct_name}  "
        f"{local_dt.strftime('%Y-%m-%d %H:%M')} {tz}  ({iso(publish_at)} UTC)")
    log(f"media: {dst}")


def cmd_drafts(args):
    files = sorted(dirs()["drafts"].glob("*.json"))
    if not files:
        print("no drafts")
        return
    print(f"{'job_id':16} {'format':11} {'account':12} caption")
    for p in files:
        j = read_json(p)
        if not j:
            continue
        cap = (j.get("caption") or "").replace("\n", " ")[:50]
        print(f"{j['job_id']:16} {j['format']:11} {j['account']:12} {cap}")


def cmd_publish_draft(args):
    p = dirs()["drafts"] / f"{args.job_id}.json"
    job = read_json(p, None)
    if not job:
        die(f"no draft {args.job_id}")
    acct = get_account(job["account"])
    tz = acct.get("timezone") or job.get("timezone")
    if not tz:
        die(f"account '{job['account']}' has no timezone")
    if args.now:
        publish_at = now_utc()
        local_txt = publish_at.astimezone(ZoneInfo(tz)).strftime("%H:%M")
    else:
        if not args.at:
            die("pass --at HH:MM or --now")
        publish_at = resolve_publish_at(args.date, args.at, tz)
        local_txt = args.at
    job["publish_at"] = iso(publish_at)
    job["publish_at_local"] = local_txt
    job["timezone"] = tz
    job["status"] = "validated"
    job["updated_at"] = iso(now_utc())
    save_job(job)
    p.unlink()
    local_dt = publish_at.astimezone(ZoneInfo(tz))
    log(f"scheduled {job['job_id']}  {local_dt.strftime('%Y-%m-%d %H:%M')} {tz} "
        f"({iso(publish_at)} UTC)")


def cmd_list(args):
    queued = list_jobs("queue")
    if not queued:
        print("queue is empty")
        return
    queued.sort(key=lambda j: j.get("publish_at", ""))
    print(f"{'job_id':16} {'status':15} {'format':11} {'account':12} "
          f"{'publish_at (UTC)':20} caption")
    for j in queued:
        cap = (j.get("caption") or "").replace("\n", " ")[:40]
        print(f"{j['job_id']:16} {j['status']:15} {j['format']:11} "
              f"{j['account']:12} {j.get('publish_at',''):20} {cap}")


def cmd_cancel(args):
    from filelock import FileLock, Timeout

    ensure_dirs()
    lock = FileLock(str(dirs()["root"] / "run.lock"))
    try:
        lock.acquire(timeout=10)
    except Timeout:
        die("worker is busy holding run.lock; retry cancel in a moment")
    try:
        job = load_job(args.job_id)
        if not job:
            die(f"no job {args.job_id}")
        if job["status"] == "published":
            die("already published; delete it in the Instagram app instead")
        if job["status"] == "publishing":
            die("job is currently mid-publish; wait for worker to finish or reconcile")
        transition(job, "cancelled", error="cancelled by user")
        log(f"cancelled {args.job_id}")
    finally:
        lock.release()


def cmd_report(args):
    accounts = load_accounts()
    print("=== accounts ===")
    for name in sorted(accounts):
        a = accounts[name]
        line = (f"{name}: ig_user_id={a.get('ig_user_id')} "
                f"page_id={a.get('page_id')} tz={a.get('timezone')}")
        if not args.no_api:
            try:
                import ig_api
                used = ig_api.quota(a)
                line += f" quota={used}/100"
            except Exception as e:
                line += f" quota=unavailable ({e})"
        print(line)

    queued = list_jobs("queue")
    queued.sort(key=lambda j: j.get("publish_at", ""))
    print(f"\n=== queued ({len(queued)}) ===")
    now = now_utc()
    for j in queued:
        late = ""
        if j.get("publish_at"):
            due = parse_iso(j["publish_at"])
            if due <= now:
                late = f" [due {int((now - due).total_seconds() // 60)}m ago]"
        print(f"{j['job_id']}  {j['status']:15} {j['format']:11} {j['account']:12} "
              f"{j.get('publish_at','')}{late}")
        if j.get("error"):
            print(f"    error: {j['error']}")

    failed = list_jobs("failed")
    failed.sort(key=lambda j: j.get("updated_at", ""))
    print(f"\n=== failed / missed / cancelled ({len(failed)}) ===")
    for j in failed:
        print(f"{j['job_id']}  {j['status']:15} {j['format']:11} {j['account']:12} "
              f"{j.get('publish_at','')}")
        if j.get("error"):
            print(f"    error: {j['error']}")

    done = list_jobs("done")
    done.sort(key=lambda j: j.get("updated_at", ""), reverse=True)
    print(f"\n=== published ({len(done)}) ===")
    for j in done[:20]:
        print(f"{j['job_id']}  media_id={j.get('media_id')}  "
              f"{j.get('permalink') or ''}")


def _read_accounts_lenient():
    accts = read_json(accounts_path(), None)
    if accts is None:
        return {}
    if isinstance(accts, list):
        return {r["name"]: r for r in accts if r.get("name")}
    if isinstance(accts, dict) and "accounts" in accts:
        inner = accts["accounts"]
        return inner if isinstance(inner, dict) else {r["name"]: r for r in inner}
    return accts


def cmd_add_account(args):
    accts = _read_accounts_lenient()
    if args.name in accts and not args.force:
        die(f"account '{args.name}' exists; pass --force to overwrite")
    accts[args.name] = {
        "ig_user_id": args.ig_user_id,
        "page_id": args.page_id or "",
        "access_token": args.token,
        "timezone": args.timezone,
    }
    save_accounts(accts)
    log(f"saved account '{args.name}' to {accounts_path()} (chmod 600)")


def cmd_host_check(args):
    """Upload a tiny test image, fetch it from its public URL, then delete it."""
    import tempfile
    import requests
    from PIL import Image
    import ig_host

    fd, tmp = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    try:
        Image.new("RGB", (64, 64), (240, 240, 240)).save(tmp, "JPEG", quality=80)
        key = f"ig/_hostcheck_{new_job_id()}.jpg"
        url = ig_host.upload_image(tmp, key)
        r = requests.get(url, timeout=30)
        print("public url :", url)
        print("http status:", r.status_code, "content-type:", r.headers.get("content-type"))
        if r.status_code != 200 or not r.content.startswith(b"\xff\xd8"):
            die("public URL did not return the test image. Check the bucket policy "
                "and Block Public Access (bucket and account).")
        ig_host.delete_key(key)
        print("host-check: ok")
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass



INGEST_EVERY_DAYS = 2
INGEST_SLOT_HOUR = 19
INGEST_SLOT_MINUTE = 5
INGEST_GRACE_SECONDS = 5


def _media_kind(path):
    ext = path.suffix.lower()
    if ext in (".mp4", ".mov", ".m4v"):
        return "video"
    if ext in (".jpg", ".jpeg", ".png", ".webp"):
        return "image"
    return None


def _parse_sidecar(text):
    fmt = None
    account = None
    caption_lines = []
    for line in text.splitlines():
        m = re.match(r"^\s*(format|account)\s*[:=]\s*(.+?)\s*$", line, re.I)
        if m:
            if m.group(1).lower() == "format":
                fmt = m.group(2).strip().lower()
            else:
                account = m.group(2).strip()
        else:
            caption_lines.append(line)
    return fmt, account, "\n".join(caption_lines).strip()


def _unique_dest(folder, name):
    dest = folder / name
    if not dest.exists():
        return dest
    stem = Path(name).stem
    suffix = Path(name).suffix
    i = 1
    while True:
        cand = folder / f"{stem}-{i}{suffix}"
        if not cand.exists():
            return cand
        i += 1


def _move_to(folder, path):
    folder.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(_unique_dest(folder, path.name)))


def _reject_ingest(media, caption_file, rejected, reason):
    print(f"rejected {media.name}: {reason}", file=sys.stderr)
    _move_to(rejected, media)
    if caption_file.exists():
        _move_to(rejected, caption_file)


def _taken_slots(account):
    taken = []
    for j in list_jobs("queue", account=account):
        if j.get("publish_at"):
            try:
                taken.append(parse_iso(j["publish_at"]))
            except ValueError:
                pass
    return taken


def _next_slot(acct, taken, now):
    zone = ZoneInfo(acct["timezone"])
    day = now.astimezone(zone).date() + timedelta(days=1)
    while True:
        local = datetime(day.year, day.month, day.day,
                         INGEST_SLOT_HOUR, INGEST_SLOT_MINUTE, tzinfo=zone)
        cand = local.astimezone(timezone.utc)
        if cand > now and all(abs((cand - t).total_seconds()) > 3600 for t in taken):
            return cand
        day += timedelta(days=INGEST_EVERY_DAYS)


def ingest_inbox():
    """Turn media files dropped in inbox/ into queued jobs.

    Same-name .txt holds the caption. Optional metadata lines:
      format: reel | feed_image | story_photo | story_video
      account: <name>
    A filename ending in -story is a Story and needs no caption file.
    Default schedule: every 2 days at 19:05 in the account timezone.
    """
    from filelock import FileLock, Timeout
    ensure_dirs()
    inbox = dirs()["inbox"]
    processed = inbox / "processed"
    rejected = inbox / "rejected"
    lock = FileLock(str(dirs()["root"] / "ingest.lock"))
    try:
        lock.acquire(timeout=0)
    except Timeout:
        return 0
    try:
        now_ts = time.time()
        media_files = []
        for p in sorted(inbox.iterdir(), key=lambda x: (x.stat().st_mtime, x.name)):
            if not p.is_file() or p.suffix.lower() == ".txt":
                continue
            if _media_kind(p) is None:
                continue
            if now_ts - p.stat().st_mtime < INGEST_GRACE_SECONDS:
                continue
            media_files.append(p)
        if not media_files:
            return 0
        accts = load_accounts()
        taken_cache = {}
        count = 0
        for media in media_files:
            kind = _media_kind(media)
            exact_txt = media.with_name(media.name + ".txt")
            txt = exact_txt if exact_txt.exists() else media.with_suffix(".txt")
            is_story_name = media.stem.lower().endswith("-story")
            fmt = "REEL" if kind == "video" else "FEED_IMAGE"
            caption = ""
            account_name = None
            if txt.exists():
                fmt_side, account_name, caption = _parse_sidecar(
                    txt.read_text(encoding="utf-8"))
                if fmt_side:
                    fmt = fmt_side.upper()
                if fmt not in ig_media.ALL_FORMATS:
                    _reject_ingest(media, txt, rejected, f"unknown format '{fmt}'")
                    continue
            elif not is_story_name:
                continue  # no caption file yet: wait
            if is_story_name and not txt.exists():
                fmt = "STORY_VIDEO" if kind == "video" else "STORY_PHOTO"
            if fmt.startswith("STORY"):
                if caption:
                    print(f"note: story '{media.name}' has no caption; text ignored",
                          file=sys.stderr)
                caption = ""
            errs = _caption_errors(caption, fmt)
            if errs:
                _reject_ingest(media, txt, rejected, " ".join(errs))
                continue
            if account_name:
                if account_name not in accts:
                    _reject_ingest(media, txt, rejected,
                                   f"unknown account '{account_name}'")
                    continue
                acct_name = account_name
            elif len(accts) == 1:
                acct_name = next(iter(accts))
            else:
                _reject_ingest(media, txt, rejected,
                               "several accounts: add 'account: NAME' to the txt")
                continue
            acct = accts[acct_name]
            if not acct.get("timezone"):
                _reject_ingest(media, txt, rejected, "account has no timezone")
                continue
            job_id = new_job_id()
            ext = "jpg" if fmt in ig_media.IMAGE_FORMATS else "mp4"
            dst = dirs()["media"] / f"{job_id}.{ext}"
            try:
                ig_media.normalize(media, dst, fmt)
            except Exception as e:
                _reject_ingest(media, txt, rejected, f"normalization failed: {e}")
                continue
            if acct_name not in taken_cache:
                taken_cache[acct_name] = _taken_slots(acct_name)
            publish_at = _next_slot(acct, taken_cache[acct_name], now_utc())
            taken_cache[acct_name].append(publish_at)
            slot_label = f"{INGEST_SLOT_HOUR:02d}:{INGEST_SLOT_MINUTE:02d}"
            job = {
                "job_id": job_id,
                "account": acct_name,
                "format": fmt,
                "media_file": rel_media_path(dst),
                "caption": caption,
                "publish_at_local": slot_label,
                "timezone": acct["timezone"],
                "publish_at": iso(publish_at),
                "status": "validated",
                "attempts": 0,
                "container_id": None,
                "media_id": None,
                "permalink": None,
                "error": None,
                "created_at": iso(now_utc()),
                "updated_at": iso(now_utc()),
            }
            save_job(job)
            _move_to(processed, media)
            if txt.exists():
                _move_to(processed, txt)
            local = publish_at.astimezone(ZoneInfo(acct["timezone"]))
            print(f"ingested {media.name} -> {job_id}  {fmt}  "
                  f"{local.strftime('%Y-%m-%d %H:%M')} {acct['timezone']}")
            count += 1
        return count
    finally:
        lock.release()


def cmd_ingest(args):
    n = ingest_inbox()
    print(f"ingested {n} file(s)")


def cmd_accounts(args):
    accts = _read_accounts_lenient()
    if not accts:
        print("no accounts")
        return
    for name in sorted(accts):
        a = accts[name]
        print(f"{name}: ig_user_id={a.get('ig_user_id')} "
              f"page_id={a.get('page_id')} tz={a.get('timezone')} "
              f"token={'set' if a.get('access_token') else 'MISSING'}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Instagram job commands")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("submit", help="normalize and queue a post")
    s.add_argument("file")
    s.add_argument("format", choices=[f.lower() for f in ig_media.ALL_FORMATS] +
                   [f for f in ig_media.ALL_FORMATS])
    s.add_argument("--account")
    s.add_argument("--caption", default="")
    s.add_argument("--date", help="YYYY-MM-DD in the account timezone")
    s.add_argument("--at", help="HH:MM wall clock in the account timezone")
    s.add_argument("--now", action="store_true", help="publish on the next worker pass")
    s.add_argument("--draft", action="store_true",
                   help="prepare only; no publish time, worker ignores it")
    s.add_argument("--dry-run", action="store_true",
                   help="validate and print; do not queue")
    s.set_defaults(func=cmd_submit)

    s = sub.add_parser("drafts", help="list prepared drafts")
    s.set_defaults(func=cmd_drafts)

    s = sub.add_parser("publish-draft", help="schedule a prepared draft")
    s.add_argument("job_id")
    s.add_argument("--date")
    s.add_argument("--at")
    s.add_argument("--now", action="store_true")
    s.set_defaults(func=cmd_publish_draft)

    s = sub.add_parser("list", help="show the queue")
    s.set_defaults(func=cmd_list)

    s = sub.add_parser("cancel", help="cancel a queued job")
    s.add_argument("job_id")
    s.set_defaults(func=cmd_cancel)

    s = sub.add_parser("report", help="failures, queue, published")
    s.add_argument("--no-api", action="store_true", help="skip quota calls")
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("add-account", help="write one account into accounts.json")
    s.add_argument("name")
    s.add_argument("--ig-user-id", required=True)
    s.add_argument("--page-id", help="optional; only needed for Page-token accounts")
    s.add_argument("--token", required=True)
    s.add_argument("--timezone", required=True)
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_add_account)

    s = sub.add_parser("host-check", help="test the S3/R2 upload and public URL")
    s.set_defaults(func=cmd_host_check)

    s = sub.add_parser("ingest", help="turn files dropped in inbox/ into queued jobs")
    s.set_defaults(func=cmd_ingest)

    s = sub.add_parser("accounts", help="list accounts")
    s.set_defaults(func=cmd_accounts)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
