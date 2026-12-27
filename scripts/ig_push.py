#!/usr/bin/env python3
"""Push a media file + caption to the server's inbox over SSH.

  ig push FILE --caption "..." [--account NAME]
  ig push FILE --caption "..." --story
  ig push FILE --caption "..." --format feed_image
  ig push FILE --caption "..." --dry-run

Needs two values in .env:
  IG_REMOTE=user@host         (or an ssh config alias)
  IG_REMOTE_DIR=/opt/ig-agent
Optional: IG_SSH_KEY, IG_SSH_PORT.

The file lands in IG_REMOTE_INBOX with a same-name .txt caption. The server's
worker keeps watching that folder and schedules it on the next free slot.
"""
import argparse
import os
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ig_common import die, log  # noqa: E402
import ig_media  # noqa: E402

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")
VIDEO_EXT = (".mp4", ".mov", ".m4v")


def _kind(path):
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in VIDEO_EXT:
        return "video"
    return None


def _ssh(host, key, port, remote_cmd, stdin=None, data=None, dry=False):
    cmd = ["ssh", "-o", "BatchMode=yes"]
    if key:
        cmd += ["-i", key]
    if port:
        cmd += ["-p", str(port)]
    cmd += [host, remote_cmd]
    if dry:
        print("would run:", " ".join(shlex.quote(c) for c in cmd))
        return 0
    if data is not None:
        return subprocess.run(cmd, input=data).returncode
    return subprocess.run(cmd, stdin=stdin).returncode


def main(argv=None):
    p = argparse.ArgumentParser(description="Push a media file + caption to the server")
    p.add_argument("file")
    p.add_argument("--caption", default="")
    p.add_argument("--account", help="account name on the server (optional)")
    p.add_argument("--format", dest="fmt", help="reel | feed_image | story_photo | story_video")
    p.add_argument("--story", action="store_true", help="push as a Story (no caption)")
    p.add_argument("--host", help="override IG_REMOTE")
    p.add_argument("--inbox", help="override IG_REMOTE_INBOX")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)

    src = Path(args.file)
    if not src.exists():
        die(f"file not found: {src}")
    kind = _kind(src)
    if kind is None:
        die(f"unsupported file type: {src.suffix}")

    if args.fmt and args.story:
        die("pass either --story or --format, not both")
    if args.fmt:
        fmt = args.fmt.upper()
        if fmt not in ig_media.ALL_FORMATS:
            die(f"format must be one of: {', '.join(ig_media.ALL_FORMATS)}")
    elif args.story:
        fmt = "STORY_VIDEO" if kind == "video" else "STORY_PHOTO"
    else:
        fmt = None

    caption = args.caption or ""
    if fmt and fmt.startswith("STORY") and caption.strip():
        die("Stories have no caption; remove --caption")

    host = args.host or os.environ.get("IG_REMOTE")
    inbox = args.inbox or os.environ.get("IG_REMOTE_INBOX")
    if not inbox:
        legacy_dir = os.environ.get("IG_REMOTE_DIR")
        if legacy_dir:
            inbox = legacy_dir.rstrip("/") + "/inbox"
    if not host:
        die("IG_REMOTE is not set — add it to .env, e.g. IG_REMOTE=albert@your-server")
    if not inbox:
        die("IG_REMOTE_INBOX is not set — add it to .env, "
            "e.g. IG_REMOTE_INBOX=/opt/ig-agent/data/inbox")
    key = os.environ.get("IG_SSH_KEY")
    if key:
        key = os.path.expanduser(key)
    port = os.environ.get("IG_SSH_PORT")

    lines = []
    if args.account:
        lines.append(f"account: {args.account}")
    if fmt:
        lines.append(f"format: {fmt.lower()}")
    if caption:
        lines.append(caption)
    sidecar = "\n".join(lines) + ("\n" if lines else "")
    sidecar_name = src.name + ".txt"
    tmp_media = f"{inbox}/.{src.name}.part"
    tmp_sidecar = f"{inbox}/.{sidecar_name}.part"
    final_media = f"{inbox}/{src.name}"
    final_sidecar = f"{inbox}/{sidecar_name}"

    log(f"pushing {src.name} ({kind}) to {host}:{inbox}")
    _ssh(host, key, port, f"mkdir -p {shlex.quote(inbox)}", dry=args.dry_run)

    with src.open("rb") as fh:
        rc = _ssh(host, key, port,
                  f"cat > {shlex.quote(tmp_media)} && mv {shlex.quote(tmp_media)} {shlex.quote(final_media)}",
                  stdin=fh, dry=args.dry_run)
    if rc != 0:
        die(f"upload failed (ssh exit {rc})")

    rc = _ssh(host, key, port,
              f"cat > {shlex.quote(tmp_sidecar)} && mv {shlex.quote(tmp_sidecar)} {shlex.quote(final_sidecar)}",
              data=sidecar.encode("utf-8"), dry=args.dry_run)
    if rc != 0:
        die(f"caption upload failed (ssh exit {rc})")

    if args.dry_run:
        log("dry-run: nothing sent")
        return
    log("pushed; the server worker will pick it up from the inbox")


if __name__ == "__main__":
    main()
