#!/usr/bin/env python3
"""Validate and normalize media for Instagram.

Images: Pillow (auto-orient, crop to a legal ratio, resize, save JPEG).
Videos: ffprobe to read real properties, ffmpeg to transcode to a legal frame.
"""
import subprocess
from pathlib import Path

IMAGE_FORMATS = ("FEED_IMAGE", "STORY_PHOTO")
VIDEO_FORMATS = ("REEL", "STORY_VIDEO")
ALL_FORMATS = IMAGE_FORMATS + VIDEO_FORMATS


def _run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(cmd)}\n{p.stderr[-800:]}")
    return p.stdout


def probe(path):
    import json

    out = _run(["ffprobe", "-v", "error", "-print_format", "json",
                "-show_format", "-show_streams", str(path)])
    return json.loads(out)


def _first(info, kind):
    for s in info.get("streams", []):
        if s.get("codec_type") == kind:
            return s
    return None


def _fps(stream):
    try:
        n, d = stream.get("avg_frame_rate", "0/1").split("/")
        return float(n) / float(d) if float(d) else 0.0
    except Exception:
        return 0.0


def validate(path, fmt):
    """Return measured properties; raise ValueError with a readable reason."""
    if fmt not in ALL_FORMATS:
        raise ValueError(f"unknown format {fmt}")
    p = Path(path)
    if not p.exists():
        raise ValueError(f"file not found: {p}")
    size = p.stat().st_size
    info = probe(p)
    fmtinfo = info.get("format", {})

    if fmt in IMAGE_FORMATS:
        vs = _first(info, "video")
        if not vs:
            raise ValueError("no image stream found")
        w, h = int(vs["width"]), int(vs["height"])
        codec = vs.get("codec_name")
        if codec not in ("mjpeg", "png", "webp"):
            raise ValueError(f"unsupported image codec {codec}")
        if size > 8 * 1024 * 1024:
            raise ValueError(f"image is {size / 1e6:.1f} MB, over 8 MB")
        ratio = w / h
        if fmt == "FEED_IMAGE":
            if not (0.8 - 0.01 <= ratio <= 1.91 + 0.01):
                raise ValueError(f"feed image ratio {ratio:.2f} outside 4:5..1.91:1")
            if not (320 <= w <= 1440):
                raise ValueError(f"feed image width {w}px outside 320..1440")
        else:
            if abs(ratio - 9 / 16) > 0.02:
                raise ValueError(f"story photo ratio {ratio:.2f} is not 9:16")
        return {"width": w, "height": h, "bytes": size, "codec": codec}

    vs = _first(info, "video")
    if not vs:
        raise ValueError("no video stream found")
    w, h = int(vs["width"]), int(vs["height"])
    codec = vs.get("codec_name")
    if codec not in ("h264", "hevc"):
        raise ValueError(f"video codec {codec}; need h264 or hevc")
    dur = float(fmtinfo.get("duration") or vs.get("duration") or 0)
    if fmt == "REEL":
        if not (3 <= dur <= 900):
            raise ValueError(f"reel duration {dur:.1f}s outside 3s..15min")
        if size > 300 * 1024 * 1024:
            raise ValueError(f"reel is {size / 1e6:.0f} MB, over 300 MB")
    else:
        if not (3 <= dur <= 60):
            raise ValueError(f"story video duration {dur:.1f}s outside 3..60s")
        if size > 100 * 1024 * 1024:
            raise ValueError(f"story video is {size / 1e6:.0f} MB, over 100 MB")
    if w > 1920:
        raise ValueError(f"video width {w}px over 1920")
    fps = _fps(vs)
    if not (23 <= fps <= 60):
        raise ValueError(f"video fps {fps:.1f} outside 23..60")
    br = int(fmtinfo.get("bit_rate") or 0)
    if br > 25_000_000:
        raise ValueError("video bitrate over 25 Mbps")
    return {"width": w, "height": h, "duration": dur, "fps": fps,
            "bytes": size, "codec": codec}


def normalize_image(src, dst, fmt):
    from PIL import Image, ImageOps

    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    img = Image.open(src)
    img = ImageOps.exif_transpose(img)

    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    else:
        img = img.convert("RGB")

    if fmt == "STORY_PHOTO":
        img = ImageOps.fit(img, (1080, 1920), method=Image.LANCZOS)
    else:
        w, h = img.size
        ratio = w / h
        if ratio > 1.91:
            img = ImageOps.fit(img, (int(h * 1.91), h))
        elif ratio < 0.8:
            img = ImageOps.fit(img, (w, int(w / 0.8)))
        w, h = img.size
        longest = max(w, h)
        if longest > 1440:
            s = 1440 / longest
            img = img.resize((max(1, int(w * s)), max(1, int(h * s))), Image.LANCZOS)
        if img.size[0] < 320:
            s = 320 / img.size[0]
            img = img.resize((320, max(1, int(img.size[1] * s))), Image.LANCZOS)

    img.save(dst, "JPEG", quality=90)


def normalize_video(src, dst, fmt):
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    info = probe(src)
    dur = float(info.get("format", {}).get("duration") or 0)
    if dur < 3:
        raise ValueError(f"video is {dur:.1f}s, shorter than 3s")
    if fmt == "REEL" and dur > 900:
        raise ValueError(f"video is {dur:.0f}s, longer than 15min")
    if fmt == "STORY_VIDEO" and dur > 60:
        raise ValueError(f"video is {dur:.0f}s, longer than 60s")
    has_audio = _first(info, "audio") is not None

    # 9:16 cover-crop at 1080x1920, 30 fps, H.264 + AAC (or silent), faststart.
    vf = ("scale=1080:1920:force_original_aspect_ratio=increase,"
          "crop=1080:1920,fps=30")
    cmd = ["ffmpeg", "-y", "-i", str(src)]
    if not has_audio:
        # Meta's Reel spec lists an AAC audio track; give silent videos one.
        cmd += ["-f", "lavfi", "-i",
                "anullsrc=channel_layout=stereo:sample_rate=48000"]
    cmd += ["-map", "0:v:0"]
    if has_audio:
        cmd += ["-map", "0:a:0"]
    else:
        cmd += ["-map", "1:a:0"]
    cmd += [
        "-vf", vf,
        "-c:v", "libx264", "-preset", "medium", "-profile:v", "high",
        "-pix_fmt", "yuv420p",
        "-b:v", "8M", "-maxrate", "25M", "-bufsize", "50M",
        "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
        "-movflags", "+faststart", "-r", "30", "-shortest", str(dst),
    ]
    _run(cmd)


def normalize(src, dst, fmt):
    if fmt in IMAGE_FORMATS:
        normalize_image(src, dst, fmt)
    else:
        normalize_video(src, dst, fmt)
    return validate(dst, fmt)
