#!/usr/bin/env python3
"""Job commands: submit, list, cancel, report, add-account."""
import argparse
import re
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

from ig_common import (
    accounts_path, atomic_write_json, die, dirs, ensure_dirs, get_account, iso,
    load_accounts, log, now_utc, parse_iso, read_json, resolve_publish_at,
    save_accounts,
)
from ig_store import list_jobs, load_job, new_job_id, save_job, transition
import ig_media

HASHTAG_RE = re.compile(r"#\w+")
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
    if args.now:
        publish_at = now_utc()
        local_txt = publish_at.astimezone(ZoneInfo(tz)).strftime("%H:%M")
    else:
        if not args.at:
            die("pass --at HH:MM or --now")
        publish_at = resolve_publish_at(args.date, args.at, tz)
        local_txt = args.at

    if args.dry_run:
        log(f"dry-run: valid {fmt} for account '{acct_name}'")
        log(f"dry-run: would publish at {publish_at.strftime('%Y-%m-%d %H:%M')} "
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
        "media_file": str(dst),
        "caption": caption,
        "publish_at_local": local_txt,
        "timezone": tz,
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
    log(f"queued {job_id}  {fmt}  {acct_name}  "
        f"{publish_at.strftime('%Y-%m-%d %H:%M')} {tz}  ({iso(publish_at)} UTC)")
    log(f"media: {dst}")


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
    job = load_job(args.job_id)
    if not job:
        die(f"no job {args.job_id}")
    if job["status"] == "published":
        die("already published; delete it in the Instagram app instead")
    transition(job, "cancelled", error="cancelled by user")
    log(f"cancelled {args.job_id}")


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
    if not args.no_api and done:
        pass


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
    s.add_argument("--dry-run", action="store_true",
                   help="validate and print; do not queue")
    s.set_defaults(func=cmd_submit)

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

    s = sub.add_parser("accounts", help="list accounts")
    s.set_defaults(func=cmd_accounts)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
