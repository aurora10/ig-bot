#!/usr/bin/env python3
"""The timer: publishes due jobs, retries failures, reconciles after a crash.

  ig_worker.py            run forever (what systemd runs)
  ig_worker.py --once     run one pass and exit (used by the offline test)
"""
import argparse
import os
import time
from datetime import timedelta

from filelock import FileLock, Timeout

from ig_common import (
    die, dirs, ensure_dirs, iso, load_accounts, log, now_utc, parse_iso,
    resolve_media_path,
)
from ig_store import due_jobs, list_jobs, save_job, transition
from ig_jobs import ingest_inbox
import ig_api
import ig_host
import ig_media

POLL_INTERVAL = int(os.environ.get("IG_POLL_INTERVAL", "20"))
POLL_WAIT = float(os.environ.get("IG_POLL_WAIT", "15"))
CONTAINER_TIMEOUT = int(os.environ.get("IG_CONTAINER_TIMEOUT", "300"))
GRACE_MINUTES = int(os.environ.get("IG_GRACE_MINUTES", "30"))
MAX_ATTEMPTS = int(os.environ.get("IG_MAX_ATTEMPTS", "5"))


class RetryableError(Exception):
    pass


class PermanentError(Exception):
    pass


class ExpiredError(Exception):
    pass


def poll_until_ready(acct, container_id):
    deadline = time.time() + CONTAINER_TIMEOUT
    while True:
        data = ig_api.get_container_status(acct, container_id)
        code = data.get("status_code")
        if code in ("FINISHED", "PUBLISHED", "ERROR", "EXPIRED"):
            return code, data
        if time.time() >= deadline:
            raise RetryableError(f"container still {code} after {CONTAINER_TIMEOUT}s")
        time.sleep(POLL_WAIT)


def recover_media_id(job, acct):
    """Find the post id after a publish reply was lost."""
    if not acct:
        return "unknown"
    try:
        data = ig_api.recent_media(acct, limit=10)
    except Exception:
        return "unknown"
    expected_types = {"REEL": {"REELS", "VIDEO"}, "FEED_IMAGE": {"IMAGE"},
                      "STORY_PHOTO": {"IMAGE"}, "STORY_VIDEO": {"VIDEO"}}.get(
                          job.get("format"), set())
    anchor_str = job.get("publish_started_at")
    anchor = parse_iso(anchor_str) if anchor_str else now_utc()
    best = None
    for m in data.get("data", []):
        if expected_types and m.get("media_type") and m.get("media_type") not in expected_types:
            continue
        ts = m.get("timestamp")
        if not ts:
            continue
        try:
            t = parse_iso(ts)
        except Exception:
            continue
        delta = (t - anchor).total_seconds()
        if -120 <= delta <= 180:
            score = abs(delta)
            if best is None or score < best[2]:
                best = (m.get("id"), m.get("permalink"), score)
    if best:
        if best[1]:
            job["permalink"] = best[1]
        return best[0]
    return "unknown"


def finish_published(job, acct=None, media_id=None):
    if media_id:
        job["media_id"] = media_id
    if not job.get("media_id"):
        job["media_id"] = recover_media_id(job, acct)
    if acct and job.get("media_id") and job["media_id"] != "unknown" and not job.get("permalink"):
        try:
            job["permalink"] = ig_api.media_permalink(acct, job["media_id"])
        except Exception:
            pass
    transition(job, "published", published_at=iso(now_utc()))


def attempt_publish(job, acct):
    fmt = job["format"]

    if not job.get("container_id"):
        if fmt in ig_media.VIDEO_FORMATS:
            transition(job, "uploading")
            media_type = "REELS" if fmt == "REEL" else "STORIES"
            media_path = resolve_media_path(job["media_file"])
            thumb_offset_ms = None
            if fmt == "REEL":
                if job.get("thumb_offset_ms") is not None:
                    thumb_offset_ms = int(job["thumb_offset_ms"])
                else:
                    try:
                        info = ig_media.probe(media_path)
                        dur_s = float(info.get("format", {}).get("duration") or 0)
                        if dur_s > 0.5:
                            # Pick ~2.0s in (or mid-clip if shorter) so IG shows the crisp hero frame as cover.
                            thumb_offset_ms = min(2000, int(dur_s * 500))
                    except Exception:
                        thumb_offset_ms = 2000
            container = ig_api.create_resumable_container(
                acct, media_type,
                caption=job.get("caption") or None,
                share_to_feed=(fmt == "REEL"),
                thumb_offset_ms=thumb_offset_ms,
            )
            # Persist container_id BEFORE uploading so a crash/timeout never orphans it.
            job["container_id"] = container["id"]
            job["container_uri"] = container.get("uri")
            if thumb_offset_ms is not None:
                job["thumb_offset_ms"] = thumb_offset_ms
            job["uploaded"] = False
            save_job(job)
            ig_api.upload_video(acct, container, str(media_path))
            job["uploaded"] = True
            transition(job, "container_ready")
        else:
            if not job.get("image_url"):
                key = f"ig/{job['job_id']}.jpg"
                job["image_url"] = ig_host.upload_image(
                    str(resolve_media_path(job["media_file"])), key
                )
                job["image_key"] = key
                save_job(job)
            cid = ig_api.create_image_container(
                acct, job["image_url"],
                caption=job.get("caption") or None,
                is_story=(fmt == "STORY_PHOTO"),
            )
            job["container_id"] = cid
            transition(job, "container_ready")
    elif fmt in ig_media.VIDEO_FORMATS and job.get("uploaded") is False:
        # Container was created before a failed upload; retry uploading to the same container.
        ig_api.upload_video(
            acct,
            {"id": job["container_id"], "uri": job.get("container_uri")},
            str(resolve_media_path(job["media_file"])),
        )
        job["uploaded"] = True
        transition(job, "container_ready")

    code, data = poll_until_ready(acct, job["container_id"])
    if code == "ERROR":
        raise PermanentError(f"container ERROR: {data.get('status')}")
    if code == "EXPIRED":
        raise ExpiredError("container expired")
    if code == "PUBLISHED":
        finish_published(job, acct)
        return

    # FINISHED. Re-read the status as a guard right before publishing.
    guard = ig_api.get_container_status(acct, job["container_id"]).get("status_code")
    if guard == "PUBLISHED":
        finish_published(job, acct)
        return
    if guard != "FINISHED":
        raise RetryableError(f"container state changed to {guard} before publish")

    transition(job, "publishing", publish_started_at=iso(now_utc()))
    try:
        mid = ig_api.publish(acct, job["container_id"])
    except ig_api.ApiError as e:
        # Unknown outcome. Ask Meta whether the post went out before retrying.
        try:
            after = ig_api.get_container_status(acct, job["container_id"]).get("status_code")
        except ig_api.ApiError:
            after = None
        if after == "PUBLISHED":
            finish_published(job, acct)
            return
        if e.retryable() or after is None:
            raise RetryableError(f"publish uncertain: {e}") from e
        raise PermanentError(f"publish rejected: {e}") from e
    finish_published(job, acct, media_id=mid)


def handle_error(job, e):
    retryable = isinstance(e, RetryableError)
    if isinstance(e, ExpiredError):
        job["container_id"] = None
        job["container_uri"] = None
        job["uploaded"] = None
        retryable = True
    elif isinstance(e, ig_api.ApiError):
        retryable = e.retryable()
    job["attempts"] = int(job.get("attempts", 0)) + 1
    job["error"] = str(e)
    if retryable and job["attempts"] <= MAX_ATTEMPTS:
        back = min(300, 2 ** job["attempts"])
        job["next_attempt_at"] = iso(now_utc() + timedelta(seconds=back))
        job["status"] = "container_ready" if job.get("container_id") else "validated"
        save_job(job)
        log(f"  retry {job['job_id']} in {back}s "
            f"(attempt {job['attempts']}): {e}")
    else:
        job["status"] = "failed"
        save_job(job)
        log(f"  failed {job['job_id']}: {e}")


def reconcile(accounts):
    for job in list_jobs("queue"):
        if job["status"] == "validated":
            continue
        acct = accounts.get(job["account"])
        if not acct:
            continue
        cid = job.get("container_id")
        if not cid:
            job["status"] = "validated"
            save_job(job)
            continue
        try:
            data = ig_api.get_container_status(acct, cid)
        except ig_api.ApiError as e:
            log(f"reconcile {job['job_id']}: cannot read container ({e}); leaving")
            continue
        code = data.get("status_code")
        if code == "PUBLISHED":
            finish_published(job, acct)
            log(f"reconcile {job['job_id']}: already published")
        elif code == "FINISHED":
            if job["status"] != "container_ready":
                job["status"] = "container_ready"
                save_job(job)
        elif code == "EXPIRED":
            job["container_id"] = None
            job["container_uri"] = None
            job["uploaded"] = None
            job["status"] = "validated"
            save_job(job)
            log(f"reconcile {job['job_id']}: container expired, will recreate")
        elif code == "ERROR":
            job["status"] = "failed"
            job["error"] = f"container ERROR: {data.get('status')}"
            save_job(job)
            log(f"reconcile {job['job_id']}: container ERROR")
        # IN_PROGRESS: leave for the poll loop


def sweep_catch_up():
    cutoff = now_utc() - timedelta(minutes=GRACE_MINUTES)
    for job in list_jobs("queue"):
        if job["status"] != "validated" or job.get("container_id"):
            continue
        try:
            due = parse_iso(job["publish_at"])
        except Exception:
            continue
        if due < cutoff:
            job["status"] = "missed"
            job["error"] = f"missed: more than {GRACE_MINUTES} minutes late"
            save_job(job)
            log(f"missed {job['job_id']}: >{GRACE_MINUTES}m late")


def cleanup_hosted():
    if not os.environ.get("S3_BUCKET"):
        return
    cutoff = now_utc() - timedelta(hours=24)
    for job in list_jobs("done"):
        key = job.get("image_key")
        if not key:
            continue
        pub = job.get("published_at")
        if pub and parse_iso(pub) > cutoff:
            continue
        try:
            ig_host.delete_key(key)
            job["image_key"] = None
            save_job(job)
        except Exception as e:
            log(f"cleanup {job['job_id']}: {e}")


def run(once=False):
    ensure_dirs()
    lock = FileLock(str(dirs()["root"] / "run.lock"))
    try:
        lock.acquire(timeout=0)
    except Timeout:
        die("another worker holds run.lock")
    try:
        accounts = load_accounts()
        reconcile(accounts)
        while True:
            accounts = load_accounts()
            sweep_catch_up()
            cleanup_hosted()
            for job in due_jobs(now_utc()):
                acct = accounts.get(job["account"])
                if not acct:
                    job["status"] = "failed"
                    job["error"] = f"unknown account {job['account']}"
                    save_job(job)
                    continue
                log(f"publishing {job['job_id']} ({job['format']}, {job['account']})")
                try:
                    used = ig_api.quota(acct)
                    if used >= 100:
                        job["error"] = f"quota {used}/100 posts in 24h; waiting"
                        job["next_attempt_at"] = iso(now_utc() + timedelta(hours=1))
                        save_job(job)
                        log("  quota reached; deferring")
                        continue
                    attempt_publish(job, acct)
                    log(f"  published {job['job_id']} media_id={job.get('media_id')}")
                except Exception as e:
                    handle_error(job, e)
            try:
                ingest_inbox()
            except Exception as e:
                log(f"ingest failed: {e}")
            if once:
                break
            time.sleep(POLL_INTERVAL)
    finally:
        lock.release()


def main(argv=None):
    p = argparse.ArgumentParser(description="Instagram publish worker")
    p.add_argument("--once", action="store_true", help="one pass, then exit")
    args = p.parse_args(argv)
    run(once=args.once)


if __name__ == "__main__":
    main()
