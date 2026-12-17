#!/usr/bin/env python3
"""Job store: one JSON file per job, with atomic writes.

A job moves between three folders based on its state:
  queue/   waiting or in progress
  done/    published
  failed/  failed, missed, or cancelled

Writes are atomic (temp file + rename), so a crash never leaves a torn file.
"""
import uuid
from pathlib import Path

from ig_common import atomic_write_json, dirs, iso, now_utc, parse_iso, read_json

STATES = {
    "pending", "validating", "validated", "draft", "uploading", "container_ready",
    "publishing", "published", "failed", "cancelled", "missed",
}
FINAL = {"published", "failed", "cancelled", "missed"}


def new_job_id():
    return uuid.uuid4().hex[:16]


def _where(status: str) -> str:
    if status == "published":
        return "done"
    if status in ("failed", "missed", "cancelled"):
        return "failed"
    return "queue"


def job_path(job_id, where="queue"):
    return dirs()[where] / f"{job_id}.json"


def load_job(job_id):
    for where in ("queue", "done", "failed"):
        p = job_path(job_id, where)
        if p.exists():
            return read_json(p)
    return None


def save_job(job):
    job["updated_at"] = iso(now_utc())
    where = _where(job["status"])
    for w in ("queue", "done", "failed"):
        p = job_path(job["job_id"], w)
        if w != where and p.exists():
            p.unlink()
    atomic_write_json(job_path(job["job_id"], where), job)
    return job


def transition(job, new_state, error=None, **fields):
    if new_state not in STATES:
        raise ValueError(f"bad state {new_state}")
    job["status"] = new_state
    if error is not None:
        job["error"] = error
    for k, v in fields.items():
        job[k] = v
    return save_job(job)


def list_jobs(where="queue", status=None, account=None):
    out = []
    for p in sorted(dirs()[where].glob("*.json")):
        j = read_json(p)
        if not j:
            continue
        if status is not None and j.get("status") != status:
            continue
        if account is not None and j.get("account") != account:
            continue
        out.append(j)
    return out


def due_jobs(now):
    """Jobs that should be attempted now (after a due check or a retry)."""
    out = []
    for j in list_jobs("queue"):
        if j.get("status") not in ("validated", "container_ready"):
            continue
        if parse_iso(j["publish_at"]) > now:
            continue
        na = j.get("next_attempt_at")
        if na and parse_iso(na) > now:
            continue
        out.append(j)
    out.sort(key=lambda j: j["publish_at"])
    return out
