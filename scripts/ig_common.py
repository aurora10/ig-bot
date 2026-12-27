#!/usr/bin/env python3
"""Shared config, paths, and small helpers for the Instagram publisher.

All paths are resolved from IG_HOME (default: the project root) so that the
offline test can run in a throwaway directory. The secrets file is always
read from the project root.
"""
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

SCRIPTS = Path(__file__).resolve().parent
PROJECT = SCRIPTS.parent

# Load the real .env from the project root, never from IG_HOME.
load_dotenv(PROJECT / ".env")

GRAPH_VERSION = os.environ.get("IG_GRAPH_VERSION", "v27.0")
GRAPH_BASE = os.environ.get("IG_GRAPH_BASE_URL", "https://graph.facebook.com").rstrip("/")
RUPLOAD_BASE = os.environ.get("IG_RUPLOAD_BASE_URL", "https://rupload.facebook.com").rstrip("/")

_TOKEN_URL_RE = re.compile(r"(access_token=)[^&\s'\"]+", re.I)
_BEARER_RE = re.compile(r"(Bearer\s+|OAuth\s+)[A-Za-z0-9._\-]+", re.I)


def redact_secrets(text: str) -> str:
    s = str(text)
    s = _TOKEN_URL_RE.sub(r"\1[REDACTED]", s)
    s = _BEARER_RE.sub(r"\1[REDACTED]", s)
    return s


def resolve_media_path(media_file: str) -> Path:
    p = Path(media_file)
    if p.is_absolute():
        return p
    return data_root() / p


def rel_media_path(path: Path) -> str:
    p = Path(path).resolve()
    root = data_root().resolve()
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


def data_root() -> Path:
    return Path(os.environ.get("IG_HOME", str(PROJECT))).resolve()


def accounts_path() -> Path:
    return Path(os.environ.get("IG_ACCOUNTS_FILE", str(data_root() / "accounts.json")))


def env(key, required=True, default=None):
    v = os.environ.get(key, default)
    if required and not v:
        die(f"{key} is not set — add it to {PROJECT / '.env'}")
    return v


def die(msg, code=1):
    print(f"error: {msg}", file=sys.stderr)
    raise SystemExit(code)


def log(msg):
    print(msg, flush=True)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> datetime:
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return datetime.fromisoformat(s)


def read_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def atomic_write_json(path, obj, mode=0o644):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def dirs() -> dict:
    root = data_root()
    return {
        "root": root,
        "inbox": root / "inbox",
        "drafts": root / "drafts",
        "queue": root / "queue",
        "done": root / "done",
        "failed": root / "failed",
        "media": root / "media",
        "logs": root / "logs",
        "reports": root / "reports",
        "reels": root / "reels",
    }


def ensure_dirs():
    for k, p in dirs().items():
        if k != "root":
            p.mkdir(parents=True, exist_ok=True)


def load_accounts() -> dict:
    path = accounts_path()
    data = read_json(path, None)
    if data is None:
        die(f"No accounts file at {path}. See starthere.md setup runbook.")
    if isinstance(data, list):
        return {r["name"]: r for r in data if r.get("name")}
    if isinstance(data, dict) and "accounts" in data:
        inner = data["accounts"]
        if isinstance(inner, list):
            return {r["name"]: r for r in inner if r.get("name")}
        return inner
    return data


def save_accounts(accounts: dict):
    atomic_write_json(accounts_path(), accounts, mode=0o600)


def get_account(name: str) -> dict:
    accts = load_accounts()
    if name not in accts:
        die(f"Unknown account '{name}'. Known: {', '.join(sorted(accts)) or '(none)'}")
    return accts[name]


def resolve_publish_at(date_str, time_str, tz) -> datetime:
    """Resolve a wall-clock date/time in an IANA zone to a UTC instant.

    With no date, uses today in the zone; if that instant has already passed,
    rolls to tomorrow.
    """
    from zoneinfo import ZoneInfo

    zone = ZoneInfo(tz)
    now_local = datetime.now(zone)
    if date_str:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
    else:
        d = now_local.date()
    t = datetime.strptime(time_str, "%H:%M").time()
    dt_local = datetime(d.year, d.month, d.day, t.hour, t.minute, tzinfo=zone)
    dt_utc = dt_local.astimezone(timezone.utc)
    if not date_str and dt_utc <= now_utc():
        dt_utc = (dt_local + timedelta(days=1)).astimezone(timezone.utc)
    return dt_utc
