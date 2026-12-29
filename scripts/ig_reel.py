#!/usr/bin/env python3
"""Prompt-to-Reel planner, selective scene editor/redo, and Remotion renderer.

Workflow:
  1. ./ig create-reel "detailed prompt" [--brand constructief] [--bg image.png] [--render]
  2. ./ig redo-scene REEL_ID SCENE_INDEX "change instruction" [--no-render]
  3. ./ig redo-caption REEL_ID "change instruction"
  4. ./ig render-reel REEL_ID [--safe-zones]
  5. ./ig undo-reel REEL_ID
  6. ./ig approve-reel REEL_ID [--draft | --now | --at HH:MM] [--account NAME]
  7. ./ig reels
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import requests

from ig_common import (
    PROJECT, atomic_write_json, die, dirs, ensure_dirs, env, iso, log, now_utc, read_json,
)
import ig_media

STUDIO_DIR = PROJECT / "studio"
BRANDS_DIR = PROJECT / "brands"
PUBLIC_ASSETS = STUDIO_DIR / "public" / "assets"

SCENE_TYPES = (
    "hero_hook",
    "stat_showcase",
    "icon_list",
    "step_timeline",
    "comparison",
    "bento_grid",
    "cta_outro",
)

BACKGROUND_MODES = ("blueprint", "photo", "video", "beams")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm")
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac", ".ogg")

AVAILABLE_ICONS = [
    "alert-triangle", "arrow-right", "award", "badge-check", "banknote", "bar-chart",
    "briefcase", "building", "calendar-check", "check", "check-circle", "chevron-right",
    "clipboard-check", "clock", "compass", "euro", "file-check", "file-text", "gauge",
    "globe", "hammer", "handshake", "hard-hat", "layers", "lock", "map-pin",
    "message-square", "phone-call", "ruler", "scale", "search-check", "shield",
    "shield-check", "sparkles", "target", "thumbs-up", "timer", "trending-up",
    "truck", "user-check", "users", "wallet", "wrench", "x", "x-circle", "zap",
]
_ICON_SET = set(AVAILABLE_ICONS)


def reels_root() -> Path:
    return dirs()["reels"]


def reel_dir(reel_id: str) -> Path:
    if not re.match(r"^[a-zA-Z0-9_-]{3,64}$", reel_id):
        raise ValueError(f"invalid reel_id: {reel_id}")
    return reels_root() / reel_id


def spec_path(reel_id: str) -> Path:
    return reel_dir(reel_id) / "spec.json"


def output_mp4(reel_id: str) -> Path:
    return reel_dir(reel_id) / "reel.mp4"


def safezone_mp4(reel_id: str) -> Path:
    return reel_dir(reel_id) / "reel-safezones.mp4"


def contact_sheet_path(reel_id: str) -> Path:
    return reel_dir(reel_id) / "contact-sheet.jpg"


def history_dir(reel_id: str) -> Path:
    return reel_dir(reel_id) / "history"


def load_brand(brand_id: str = "constructief") -> dict:
    p = BRANDS_DIR / f"{brand_id}.json"
    if not p.exists():
        available = [f.stem for f in sorted(BRANDS_DIR.glob("*.json"))] if BRANDS_DIR.exists() else []
        raise FileNotFoundError(f"brand '{brand_id}' not found. Available: {available}")
    return read_json(p)


def list_brands() -> list[str]:
    if not BRANDS_DIR.exists():
        return []
    return [f.stem for f in sorted(BRANDS_DIR.glob("*.json"))]


def load_spec(reel_id: str) -> dict:
    p = spec_path(reel_id)
    if not p.exists():
        raise FileNotFoundError(f"reel '{reel_id}' not found at {p}")
    return read_json(p)


def _snapshot_history(reel_id: str, spec: dict, note: str = "") -> str:
    hd = history_dir(reel_id)
    hd.mkdir(parents=True, exist_ok=True)
    existing = sorted(hd.glob("v*.json"))
    next_num = len(existing) + 1
    fname = f"v{next_num:03d}.json"
    payload = {"version": next_num, "saved_at": iso(now_utc()), "note": note, "spec": spec}
    atomic_write_json(hd / fname, payload)
    return fname


def list_history(reel_id: str) -> list[dict]:
    hd = history_dir(reel_id)
    if not hd.exists():
        return []
    out = []
    for p in sorted(hd.glob("v*.json"), reverse=True):
        data = read_json(p)
        if data:
            out.append({
                "file": p.name,
                "version": data.get("version"),
                "saved_at": data.get("saved_at"),
                "note": data.get("note", ""),
            })
    return out


def save_spec(reel_id: str, spec: dict, snapshot_note: str | None = None) -> dict:
    rd = reel_dir(reel_id)
    rd.mkdir(parents=True, exist_ok=True)
    p = spec_path(reel_id)
    if snapshot_note is not None and p.exists():
        prev = read_json(p)
        if prev:
            _snapshot_history(reel_id, prev, note=snapshot_note)
    spec["updated_at"] = iso(now_utc())
    atomic_write_json(p, spec)
    return spec


def undo_spec(reel_id: str) -> dict:
    hd = history_dir(reel_id)
    snaps = sorted(hd.glob("v*.json")) if hd.exists() else []
    if not snaps:
        raise ValueError("no previous versions to undo")
    latest = snaps[-1]
    data = read_json(latest)
    prev_spec = data["spec"]
    latest.unlink()
    prev_spec["updated_at"] = iso(now_utc())
    atomic_write_json(spec_path(reel_id), prev_spec)
    return prev_spec


def revert_to_version(reel_id: str, filename: str) -> dict:
    p = history_dir(reel_id) / filename
    if not p.exists():
        raise FileNotFoundError(f"history version '{filename}' not found")
    data = read_json(p)
    current = load_spec(reel_id)
    _snapshot_history(reel_id, current, note=f"before revert to {filename}")
    target = data["spec"]
    target["updated_at"] = iso(now_utc())
    atomic_write_json(spec_path(reel_id), target)
    return target


def list_reels() -> list[dict]:
    root = reels_root()
    if not root.exists():
        return []
    items = []
    for d in sorted(root.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        sp = d / "spec.json"
        if not sp.exists():
            continue
        spec = read_json(sp)
        if not spec:
            continue
        mp4 = d / "reel.mp4"
        items.append({
            "id": spec.get("id", d.name),
            "title": spec.get("title", d.name),
            "brand": (spec.get("brand") or {}).get("id", ""),
            "scene_count": len(spec.get("scenes", [])),
            "duration_sec": round(sum(float(s.get("durationSec", 3.5)) for s in spec.get("scenes", [])), 1),
            "rendered": mp4.exists(),
            "mp4_bytes": mp4.stat().st_size if mp4.exists() else 0,
            "has_contact_sheet": (d / "contact-sheet.jpg").exists(),
            "updated_at": spec.get("updated_at", ""),
            "caption": spec.get("caption", ""),
        })
    return items


def _stage_asset(reel_id: str, src_path: str | Path, subdir: str = "bg") -> str:
    """Copy a local image/video/audio file into studio/public/assets/<reel_id>/ and return relative path."""
    src = Path(src_path).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(f"asset not found: {src}")
    ext = src.suffix.lower()
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", src.stem)[:40] + ext
    dest_dir = PUBLIC_ASSETS / reel_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{subdir}_{safe_name}"
    if dest.exists() and dest.stat().st_size == src.stat().st_size:
        return f"assets/{reel_id}/{dest.name}"
    shutil.copy2(src, dest)
    return f"assets/{reel_id}/{dest.name}"


def asset_kind(path_or_name: str) -> str:
    ext = Path(str(path_or_name)).suffix.lower()
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    return "image"


def _clean_icon(name: Any, fallback: str = "sparkles") -> str:
    if not isinstance(name, str):
        return fallback
    k = name.strip().lower().replace("_", "-")
    return k if k in _ICON_SET else fallback


def normalize_scene(scene: dict, idx: int, default_bg: str | None = None) -> dict:
    stype = str(scene.get("type", "icon_list")).strip().lower()
    if stype not in SCENE_TYPES:
        stype = "icon_list"
    dur = float(scene.get("durationSec") or 3.8)
    dur = max(2.0, min(8.0, round(dur, 1)))
    bg = str(scene.get("background") or default_bg or ("beams" if stype in ("hero_hook", "comparison") else "blueprint")).lower()
    if bg not in BACKGROUND_MODES:
        bg = "photo" if default_bg == "photo" else "blueprint"

    out: dict[str, Any] = {
        "id": str(scene.get("id") or f"s{idx + 1}"),
        "type": stype,
        "durationSec": dur,
        "background": bg,
        "eyebrow": (scene.get("eyebrow") or "").strip(),
        "headline": (scene.get("headline") or f"Punt {idx + 1}").strip(),
    }
    if scene.get("subheadline"):
        out["subheadline"] = str(scene["subheadline"]).strip()
    if scene.get("icon"):
        out["icon"] = _clean_icon(scene["icon"])
    if scene.get("backgroundAsset"):
        out["backgroundAsset"] = str(scene["backgroundAsset"])
    if isinstance(scene.get("style"), dict):
        cleaned_st = _clean_style_dict(scene["style"])
        if cleaned_st:
            out["style"] = cleaned_st

    if stype == "stat_showcase":
        if isinstance(scene.get("statTarget"), (int, float)):
            out["statTarget"] = scene["statTarget"]
        if scene.get("statValue") is not None:
            out["statValue"] = str(scene["statValue"])
        out["statPrefix"] = str(scene.get("statPrefix") or "")
        out["statSuffix"] = str(scene.get("statSuffix") or "")
        out["statLabel"] = str(scene.get("statLabel") or "")
        out["statProgress"] = max(10, min(100, int(scene.get("statProgress") or 80)))
        if isinstance(scene.get("items"), list):
            out["items"] = [
                {
                    "icon": _clean_icon(it.get("icon"), "check-circle"),
                    "title": str(it.get("title") or "").strip(),
                    "subtitle": str(it.get("subtitle") or "").strip(),
                }
                for it in scene["items"][:2]
                if isinstance(it, dict)
            ]

    elif stype in ("icon_list", "bento_grid"):
        raw_items = scene.get("items") if isinstance(scene.get("items"), list) else []
        cleaned = []
        for it in raw_items[:4]:
            if not isinstance(it, dict):
                continue
            tone = str(it.get("tone") or "accent").lower()
            if tone not in ("accent", "accent2", "neutral", "danger"):
                tone = "accent"
            entry: dict[str, Any] = {
                "icon": _clean_icon(it.get("icon"), "check-circle"),
                "title": str(it.get("title") or "").strip(),
                "tone": tone,
            }
            if it.get("subtitle"):
                entry["subtitle"] = str(it["subtitle"]).strip()
            if it.get("value"):
                entry["value"] = str(it["value"]).strip()
            cleaned.append(entry)
        out["items"] = cleaned

    elif stype == "step_timeline":
        raw_steps = scene.get("steps") if isinstance(scene.get("steps"), list) else []
        out["steps"] = [
            {
                "icon": _clean_icon(st.get("icon"), "check-circle"),
                "step": str(st.get("step") or f"Stap {i + 1}").strip(),
                "title": str(st.get("title") or "").strip(),
                "detail": str(st.get("detail") or "").strip(),
            }
            for i, st in enumerate(raw_steps[:4])
            if isinstance(st, dict)
        ]

    elif stype == "comparison":
        for side, default_icon, default_label in (
            ("left", "alert-triangle", "Zonder aanpak"),
            ("right", "badge-check", "Met ons"),
        ):
            sdata = scene.get(side) if isinstance(scene.get(side), dict) else {}
            pts = sdata.get("points") if isinstance(sdata.get("points"), list) else []
            out[side] = {
                "label": str(sdata.get("label") or default_label).strip(),
                "icon": _clean_icon(sdata.get("icon"), default_icon),
                "points": [str(pt).strip() for pt in pts[:3] if str(pt).strip()],
            }

    elif stype == "cta_outro":
        out["ctaLabel"] = str(scene.get("ctaLabel") or "Meer info").strip()
        if scene.get("ctaSubtext"):
            out["ctaSubtext"] = str(scene["ctaSubtext"]).strip()
        out["icon"] = _clean_icon(scene.get("icon"), "handshake")

    return out


# ---- LLM calls -----------------------------------------------------------

def _openai_json(system_prompt: str, user_prompt: str) -> dict:
    api_key = env("OPENAI_API_KEY")
    model = os.environ.get("OPENAI_MODEL") or "gpt-4.1"
    url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "response_format": {"type": "json_object"},
    }
    resp = requests.post(url, headers=headers, json=body, timeout=120)
    if resp.status_code >= 400:
        raise RuntimeError(f"OpenAI API error HTTP {resp.status_code}: {resp.text[:500]}")
    data = resp.json()
    content = data["choices"][0]["message"]["content"]
    return json.loads(content)


def _schema_instructions(brand: dict, has_photo: bool, has_video: bool = False) -> str:
    modes = ['"blueprint"', '"beams"']
    if has_photo:
        modes.append('"photo"')
    if has_video:
        modes.append('"video"')
    bg_hint = ", ".join(modes) + (
        " (use photo/video on hero, CTA, or scenes where real visuals reinforce the point; keep blueprint/beams for crisp icon/data scenes)"
        if (has_photo or has_video)
        else ""
    )
    return f"""You are a senior motion-graphics director creating crisp, high-converting Instagram Reels with clean iconographic scenes.

Brand: {brand['name']} ({brand.get('handle', '')})
Language: {brand.get('language', 'nl')}
Tone: {brand.get('tone', '')}
Audience: {brand.get('audience', '')}
CTA footer: {brand.get('cta_footer', '')}
Default CTA label: {brand.get('default_cta_label', 'Meer info')}

Allowed scene types and fields:
1. "hero_hook": {{ id, type, durationSec (3.0-4.0), background, icon, eyebrow, headline (max 5 words), subheadline (max 12 words) }}
2. "stat_showcase": {{ id, type, durationSec (3.5-4.5), background, icon, eyebrow, headline (max 6 words), statTarget (number), statPrefix, statSuffix (e.g. "d", "%", "u"), statLabel (max 5 words), statProgress (10-100), items (0-2 mini cards: icon, title, subtitle) }}
3. "icon_list": {{ id, type, durationSec (4.0-5.2), background, eyebrow, headline (max 5 words), items (3-4 items: icon, title max 4 words, subtitle max 7 words, tone "accent"|"accent2") }}
4. "step_timeline": {{ id, type, durationSec (4.2-5.5), background, eyebrow, headline (max 5 words), steps (3-4 steps: icon, step "Stap 1", title max 4 words, detail max 7 words) }}
5. "comparison": {{ id, type, durationSec (3.8-4.8), background, eyebrow, headline (max 5 words), left: {{ label, icon, points (2-3 short strings) }}, right: {{ label, icon, points (2-3 short strings) }} }}
6. "bento_grid": {{ id, type, durationSec (3.8-4.8), background, eyebrow, headline (max 5 words), items (4 items: icon, value short, title max 3 words, subtitle max 5 words) }}
7. "cta_outro": {{ id, type, durationSec (3.0-4.0), background, icon, headline (max 6 words), subheadline (max 11 words), ctaLabel, ctaSubtext }}

Allowed background values: {bg_hint}.
Allowed icon names (pick ONLY from this exact list):
{", ".join(AVAILABLE_ICONS)}

Rules:
- Keep EVERY text string razor-short so it reads effortlessly at phone size with generous whitespace.
- NO emojis in on-screen scene text. Minimal or zero emojis in caption.
- Vary scene types across the Reel (never repeat the same scene type back-to-back).
- Always open with "hero_hook" and close with "cta_outro".
- Always return valid JSON only."""


def generate_spec_from_prompt(
    prompt: str,
    brand_id: str = "constructief",
    bg_image: str | None = None,
    audio_file: str | None = None,
    reel_id: str | None = None,
    target_scenes: int = 5,
) -> dict:
    ensure_dirs()
    brand = load_brand(brand_id)
    rid = reel_id or f"reel-{uuid.uuid4().hex[:8]}"
    staged_bg = _stage_asset(rid, bg_image, "bg") if bg_image else None
    staged_audio = _stage_asset(rid, audio_file, "audio") if audio_file else None

    sys_prompt = _schema_instructions(brand, has_photo=bool(staged_bg))
    user_prompt = f"""Create a {target_scenes}-scene Instagram Reel plan (total ~18-24 seconds) for this request:

{prompt}

Return a JSON object with this exact top-level structure:
{{
  "title": "short internal title",
  "caption": "Instagram caption in {brand.get('language', 'nl')} (2-4 crisp sentences + CTA pointing to link in bio)",
  "hashtags": ["#tag1", "#tag2", "#tag3", "#tag4", "#tag5"],
  "scenes": [ ... {target_scenes} scene objects ... ]
}}"""

    raw = _openai_json(sys_prompt, user_prompt)
    raw_scenes = raw.get("scenes") or []
    if not raw_scenes:
        raise RuntimeError("LLM returned no scenes")

    default_bg = "photo" if staged_bg else None
    scenes = [normalize_scene(s, i, default_bg=default_bg) for i, s in enumerate(raw_scenes[:7])]
    if staged_bg:
        # Ensure hero and cta showcase the photography while keeping subtle variety
        for i, s in enumerate(scenes):
            if s["background"] not in ("photo", "blueprint", "beams"):
                s["background"] = "photo"
            if i == 0 or i == len(scenes) - 1:
                s["background"] = "photo"

    hashtags = [h if str(h).startswith("#") else f"#{h}" for h in (raw.get("hashtags") or brand.get("default_hashtags", []))]
    caption = (raw.get("caption") or "").strip()
    if hashtags and not any(tag in caption for tag in hashtags[:2]):
        caption = f"{caption}\n\n{' '.join(hashtags[:8])}".strip()

    spec: dict[str, Any] = {
        "id": rid,
        "title": str(raw.get("title") or prompt[:50]).strip(),
        "prompt": prompt,
        "fps": 30,
        "width": 1080,
        "height": 1920,
        "brand": {
            "id": brand["id"],
            "name": brand["name"],
            "handle": brand.get("handle", ""),
            "website": brand.get("website", ""),
            "cta_footer": brand.get("cta_footer", ""),
            "language": brand.get("language", "nl"),
            "palette": brand["palette"],
            "default_cta_label": brand.get("default_cta_label", "Meer info"),
        },
        "caption": caption,
        "hashtags": hashtags[:12],
        "showSafeZones": False,
        "scenes": scenes,
        "created_at": iso(now_utc()),
        "updated_at": iso(now_utc()),
    }
    if staged_bg:
        spec["backgroundAsset"] = staged_bg
    if staged_audio:
        spec["audioAsset"] = staged_audio
        spec["audioVolume"] = 0.9

    save_spec(rid, spec)
    return spec


def redo_scene(reel_id: str, scene_index: int, instruction: str) -> dict:
    spec = load_spec(reel_id)
    scenes = spec.get("scenes", [])
    if not (0 <= scene_index < len(scenes)):
        raise IndexError(f"scene index {scene_index} out of range (0..{len(scenes) - 1})")
    brand = load_brand(spec["brand"]["id"])
    has_photo = bool(spec.get("backgroundAsset"))
    sys_prompt = _schema_instructions(brand, has_photo=has_photo)

    user_prompt = f"""You are revising ONE scene inside an existing Instagram Reel. Keep the rest of the Reel's tone and story coherent.

Original reel prompt: {spec.get('prompt', '')}
Full current scenes (for context):
{json.dumps(scenes, indent=2, ensure_ascii=False)}

TARGET SCENE TO REDO: index {scene_index} (scene #{scene_index + 1}, id="{scenes[scene_index].get('id')}")
USER INSTRUCTION: {instruction}

Return ONLY the replacement JSON object for this single scene (keeping id="{scenes[scene_index].get('id')}")."""

    raw_scene = _openai_json(sys_prompt, user_prompt)
    if "scene" in raw_scene and isinstance(raw_scene["scene"], dict):
        raw_scene = raw_scene["scene"]
    raw_scene["id"] = scenes[scene_index].get("id") or f"s{scene_index + 1}"
    default_bg = "photo" if has_photo else None
    new_scene = normalize_scene(raw_scene, scene_index, default_bg=default_bg)
    scenes[scene_index] = new_scene
    spec["scenes"] = scenes
    save_spec(reel_id, spec, snapshot_note=f"before redo scene {scene_index + 1}: {instruction[:60]}")
    return spec


def update_scene_direct(reel_id: str, scene_index: int, patch: dict) -> dict:
    spec = load_spec(reel_id)
    scenes = spec.get("scenes", [])
    if not (0 <= scene_index < len(scenes)):
        raise IndexError(f"scene index {scene_index} out of range (0..{len(scenes) - 1})")
    merged = dict(scenes[scene_index])
    merged.update(patch)
    merged["id"] = scenes[scene_index].get("id") or f"s{scene_index + 1}"
    default_bg = "photo" if spec.get("backgroundAsset") else None
    scenes[scene_index] = normalize_scene(merged, scene_index, default_bg=default_bg)
    spec["scenes"] = scenes
    save_spec(reel_id, spec, snapshot_note=f"before manual edit scene {scene_index + 1}")
    return spec


def redo_caption(reel_id: str, instruction: str = "") -> dict:
    spec = load_spec(reel_id)
    brand = load_brand(spec["brand"]["id"])
    sys_prompt = f"""You write crisp Instagram Reel captions in {brand.get('language', 'nl')}.
Tone: {brand.get('tone', '')}
No clickable URLs (use "link in bio"). Return JSON: {{"caption": "...", "hashtags": ["#..."]}}."""
    user_prompt = f"""Reel title: {spec.get('title')}
Scenes summary: {json.dumps([{ 'type': s['type'], 'headline': s.get('headline'), 'subheadline': s.get('subheadline', '') } for s in spec['scenes']], ensure_ascii=False)}
Current caption: {spec.get('caption', '')}
Instruction: {instruction or 'Write a stronger hook and clear call to action.'}"""
    raw = _openai_json(sys_prompt, user_prompt)
    tags = [t if str(t).startswith("#") else f"#{t}" for t in (raw.get("hashtags") or spec.get("hashtags") or [])]
    cap = (raw.get("caption") or "").strip()
    if tags and not any(t in cap for t in tags[:2]):
        cap = f"{cap}\n\n{' '.join(tags[:8])}".strip()
    spec["caption"] = cap
    spec["hashtags"] = tags[:12]
    save_spec(reel_id, spec, snapshot_note="before caption redo")
    return spec


def set_background_asset(reel_id: str, image_path: str, apply_all: bool = False) -> dict:
    spec = load_spec(reel_id)
    kind = asset_kind(image_path)
    rel = _stage_asset(reel_id, image_path, "bg")
    spec["backgroundAsset"] = rel
    mode = "video" if kind == "video" else "photo"
    if apply_all:
        for s in spec.get("scenes", []):
            s["background"] = mode
            s["backgroundAsset"] = rel
    save_spec(reel_id, spec, snapshot_note=f"before background update ({Path(image_path).name})")
    return spec


# ---- Studio Q&A, batch generation & conversational edits -----------------

def _summarize_assets(assets: list[dict] | None) -> str:
    if not assets:
        return "None uploaded (will use crisp animated blueprint & beam iconographics)."
    lines = []
    for i, a in enumerate(assets, 1):
        lines.append(
            f"- [{a.get('id', f'a{i}')}] {a.get('name', 'asset')} "
            f"(type: {a.get('kind', asset_kind(a.get('name', '')))})"
        )
    return "\n".join(lines)


def _format_answers(answers: dict | None) -> str:
    if not answers:
        return "No extra answers provided."
    lines = []
    for k, v in answers.items():
        if isinstance(v, list):
            val = ", ".join(str(x) for x in v if str(x).strip())
        else:
            val = str(v).strip()
        if val:
            lines.append(f"- {k}: {val}")
    return "\n".join(lines) or "No extra answers provided."


def plan_questions(
    prompt: str,
    brand_id: str = "constructief",
    assets: list[dict] | None = None,
    video_count: int = 1,
    target_scenes: int = 5,
    prior_answers: dict | None = None,
) -> dict:
    """Analyze a brief + uploaded assets and ask concise clarifying questions if needed."""
    brand = load_brand(brand_id)
    sys_prompt = f"""You are a sharp creative director planning Instagram Reels for {brand['name']} ({brand.get('handle', '')}).
Audience: {brand.get('audience', '')}
Language for questions: match the user's prompt language (default English if prompt is English, Dutch if prompt is Dutch).

Decide if anything important is unclear before generating {video_count} Reel(s) ({target_scenes} scenes each).
Good clarifying questions cover ONLY genuinely useful gaps, e.g.:
- Target angle / specific pain point to lead with
- Exact numbers, guarantees, or proof points to highlight (never invent claims)
- Visual treatment (use uploaded photos/videos heavily vs. mostly clean dark blueprint infographics)
- For multiple videos (video_count > 1): how to split topics across the series
- Call to action / destination (link in bio, DM keyword, website, etc.)

Ask AT MOST 4 concise, high-impact questions with clickable options. If the brief is already detailed and clear, return "ready": true with an empty "questions" array.

Return strict JSON:
{{
  "ready": true | false,
  "summary": "1-2 sentence summary of how you understand the brief",
  "questions": [
    {{
      "id": "snake_case_id",
      "question": "Short clear question",
      "why": "Brief 5-8 word reason why this helps",
      "type": "single" | "multi" | "text",
      "options": ["Option 1", "Option 2", "Option 3"]
    }}
  ]
}}"""
    user_prompt = f"""Brief:
{prompt}

Requested videos: {video_count}
Target scenes per video: {target_scenes}

Uploaded assets:
{_summarize_assets(assets)}

Previous answers (if any):
{_format_answers(prior_answers)}"""
    raw = _openai_json(sys_prompt, user_prompt)
    qs = raw.get("questions") if isinstance(raw.get("questions"), list) else []
    cleaned_qs = []
    for i, q in enumerate(qs[:4]):
        if not isinstance(q, dict) or not q.get("question"):
            continue
        qtype = str(q.get("type") or "single").lower()
        if qtype not in ("single", "multi", "text"):
            qtype = "single"
        opts = [str(o).strip() for o in (q.get("options") or []) if str(o).strip()][:5]
        if qtype in ("single", "multi") and not opts:
            qtype = "text"
        cleaned_qs.append({
            "id": re.sub(r"[^a-zA-Z0-9_]", "_", str(q.get("id") or f"q{i + 1}")),
            "question": str(q["question"]).strip(),
            "why": str(q.get("why") or "").strip(),
            "type": qtype,
            "options": opts,
        })
    return {
        "ready": bool(raw.get("ready")) or len(cleaned_qs) == 0,
        "summary": str(raw.get("summary") or "").strip(),
        "questions": cleaned_qs,
    }


def _resolve_asset_choice(choice: str | None, asset_map: dict[str, dict]) -> dict | None:
    if not choice:
        return None
    if choice in asset_map:
        return asset_map[choice]
    low = str(choice).lower().strip()
    for a in asset_map.values():
        if a.get("name", "").lower() == low:
            return a
    return None


def generate_batch_from_brief(
    prompt: str,
    brand_id: str = "constructief",
    assets: list[dict] | None = None,
    answers: dict | None = None,
    video_count: int = 1,
    target_scenes: int = 5,
    audio_file: str | None = None,
) -> list[dict]:
    """Generate 1 or N distinct, cohesive Reel specs from a brief, uploaded assets, and Q&A answers."""
    ensure_dirs()
    brand = load_brand(brand_id)
    assets = assets or []
    asset_map = {str(a["id"]): a for a in assets if a.get("id") and a.get("path")}
    has_photo = any(a.get("kind", asset_kind(a.get("name", ""))) == "image" for a in assets)
    has_video = any(a.get("kind", asset_kind(a.get("name", ""))) == "video" for a in assets)
    video_count = max(1, min(6, int(video_count or 1)))
    target_scenes = max(3, min(7, int(target_scenes or 5)))

    asset_ids = [a["id"] for a in assets if a.get("id")]
    sys_prompt = _schema_instructions(brand, has_photo=has_photo, has_video=has_video)
    user_prompt = f"""Create {video_count} distinct, high-impact Instagram Reel(s) ({target_scenes} scenes each, ~18-24 seconds each) for this brief:

{prompt}

Clarifying answers from user:
{_format_answers(answers)}

Available uploaded assets (reference them by their exact "asset_id" field on any scene with background "photo" or "video", or on the reel's "background_asset_id"):
{_summarize_assets(assets)}

Return STRICT JSON with this exact shape:
{{
  "reels": [
    {{
      "title": "short distinct title",
      "caption": "Instagram caption in {brand.get('language', 'nl')} (2-4 crisp sentences + CTA pointing to link in bio)",
      "hashtags": ["#tag1", "#tag2", "#tag3", "#tag4", "#tag5"],
      "background_asset_id": {json.dumps(asset_ids[0]) if asset_ids else "null"},
      "scenes": [ ... {target_scenes} scene objects (optional "background_asset_id" per scene) ... ]
    }}
  ]
}}
If generating multiple reels, make every reel cover a genuinely DIFFERENT angle/topic/hook while staying on-brand."""

    raw = _openai_json(sys_prompt, user_prompt)
    raw_reels = raw.get("reels")
    if not raw_reels and raw.get("scenes"):
        raw_reels = [raw]
    if not raw_reels:
        raise RuntimeError("LLM returned no reels")

    created_specs: list[dict] = []
    batch_tag = uuid.uuid4().hex[:6]
    for r_idx, raw_r in enumerate(raw_reels[:video_count]):
        rid = f"reel-{batch_tag}-{r_idx + 1}" if video_count > 1 else f"reel-{uuid.uuid4().hex[:8]}"
        staged_by_id: dict[str, str] = {}

        def _stage_id(aid: str | None) -> tuple[str | None, str | None]:
            a = _resolve_asset_choice(aid, asset_map)
            if not a:
                return None, None
            key = str(a["id"])
            if key not in staged_by_id:
                staged_by_id[key] = _stage_asset(rid, a["path"], f"u_{key[:8]}")
            return staged_by_id[key], a.get("kind", asset_kind(a.get("path", "")))

        reel_bg_rel, reel_bg_kind = _stage_id(raw_r.get("background_asset_id"))
        if not reel_bg_rel and asset_ids:
            # Pick a rotating uploaded visual as default backdrop if user uploaded assets
            reel_bg_rel, reel_bg_kind = _stage_id(asset_ids[r_idx % len(asset_ids)])

        scenes = []
        for s_idx, s_raw in enumerate((raw_r.get("scenes") or [])[:7]):
            s_bg_rel, s_bg_kind = _stage_id(s_raw.get("background_asset_id"))
            default_mode = ("video" if reel_bg_kind == "video" else "photo") if reel_bg_rel else None
            sc = normalize_scene(s_raw, s_idx, default_bg=default_mode)
            if s_bg_rel:
                sc["backgroundAsset"] = s_bg_rel
                sc["background"] = "video" if s_bg_kind == "video" else "photo"
            elif sc["background"] in ("photo", "video"):
                if reel_bg_rel:
                    sc["backgroundAsset"] = reel_bg_rel
                    sc["background"] = "video" if reel_bg_kind == "video" else "photo"
                else:
                    sc["background"] = "blueprint"
            scenes.append(sc)

        hashtags = [
            h if str(h).startswith("#") else f"#{h}"
            for h in (raw_r.get("hashtags") or brand.get("default_hashtags", []))
        ]
        caption = (raw_r.get("caption") or "").strip()
        if hashtags and not any(tag in caption for tag in hashtags[:2]):
            caption = f"{caption}\n\n{' '.join(hashtags[:8])}".strip()

        spec: dict[str, Any] = {
            "id": rid,
            "title": str(raw_r.get("title") or f"Reel {r_idx + 1}").strip(),
            "prompt": prompt,
            "answers": answers or {},
            "batch_id": batch_tag if video_count > 1 else None,
            "fps": 30,
            "width": 1080,
            "height": 1920,
            "brand": {
                "id": brand["id"],
                "name": brand["name"],
                "handle": brand.get("handle", ""),
                "website": brand.get("website", ""),
                "cta_footer": brand.get("cta_footer", ""),
                "language": brand.get("language", "nl"),
                "palette": brand["palette"],
                "default_cta_label": brand.get("default_cta_label", "Meer info"),
            },
            "caption": caption,
            "hashtags": hashtags[:12],
            "showSafeZones": False,
            "scenes": scenes,
            "created_at": iso(now_utc()),
            "updated_at": iso(now_utc()),
        }
        if reel_bg_rel:
            spec["backgroundAsset"] = reel_bg_rel
        if audio_file:
            spec["audioAsset"] = _stage_asset(rid, audio_file, "audio")
            spec["audioVolume"] = 0.9

        save_spec(rid, spec)
        created_specs.append(spec)

    return created_specs


_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_RGBA_RE = re.compile(r"^rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}(?:\s*,\s*(?:0|1|0?\.\d+))?\s*\)$")
_EDITABLE_PALETTE_KEYS = (
    "bg", "bgElevated", "bgCardGlass", "text", "textMuted",
    "accent", "accentSoft", "accent2", "accent2Soft",
    "danger", "dangerSoft", "border", "gridLine",
)


def _clean_color(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    s = val.strip()
    if _HEX_RE.match(s) or _RGBA_RE.match(s):
        return s
    return None


def _hex_to_rgba(hex_color: str, alpha: float) -> str | None:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return None
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def _clean_style_dict(raw: dict) -> dict:
    out: dict[str, Any] = {}
    for ck in ("headlineColor", "subheadlineColor", "accentColor"):
        c = _clean_color(raw.get(ck))
        if c:
            out[ck] = c
    if raw.get("headlineScale") is not None:
        try:
            out["headlineScale"] = round(max(0.7, min(1.4, float(raw["headlineScale"]))), 2)
        except (TypeError, ValueError):
            pass
    if raw.get("bodyScale") is not None:
        try:
            out["bodyScale"] = round(max(0.75, min(1.35, float(raw["bodyScale"]))), 2)
        except (TypeError, ValueError):
            pass
    if raw.get("scrimOpacity") is not None:
        try:
            out["scrimOpacity"] = round(max(0.2, min(0.96, float(raw["scrimOpacity"]))), 2)
        except (TypeError, ValueError):
            pass
    if raw.get("cardRadius") is not None:
        try:
            out["cardRadius"] = int(max(8, min(48, round(float(raw["cardRadius"])))))
        except (TypeError, ValueError):
            pass
    return out


def update_style(
    reel_id: str,
    palette_patch: dict | None = None,
    global_style: dict | None = None,
    scene_styles: dict[str, dict | None] | None = None,
    note: str = "before visual style edit",
) -> dict:
    spec = load_spec(reel_id)
    save_needed = False

    if isinstance(palette_patch, dict) and palette_patch:
        pal = dict((spec.get("brand") or {}).get("palette") or {})
        for k, v in palette_patch.items():
            if k in _EDITABLE_PALETTE_KEYS:
                c = _clean_color(v)
                if c:
                    pal[k] = c
                    save_needed = True
                    # Auto-derive soft tints when user picks a solid hex accent/danger
                    if k == "accent" and _HEX_RE.match(c) and "accentSoft" not in palette_patch:
                        soft = _hex_to_rgba(c, 0.16)
                        if soft:
                            pal["accentSoft"] = soft
                    elif k == "accent2" and _HEX_RE.match(c) and "accent2Soft" not in palette_patch:
                        soft = _hex_to_rgba(c, 0.16)
                        if soft:
                            pal["accent2Soft"] = soft
                    elif k == "danger" and _HEX_RE.match(c) and "dangerSoft" not in palette_patch:
                        soft = _hex_to_rgba(c, 0.14)
                        if soft:
                            pal["dangerSoft"] = soft
        spec.setdefault("brand", {})["palette"] = pal

    if isinstance(global_style, dict):
        cur_st = dict(spec.get("style") or {})
        for k in ("headlineColor", "subheadlineColor", "accentColor", "headlineScale", "bodyScale", "scrimOpacity", "cardRadius"):
            if k in global_style:
                if global_style[k] in (None, ""):
                    cur_st.pop(k, None)
                    save_needed = True
                else:
                    cleaned = _clean_style_dict({k: global_style[k]})
                    if k in cleaned:
                        cur_st[k] = cleaned[k]
                        save_needed = True
        if cur_st:
            spec["style"] = cur_st
        else:
            spec.pop("style", None)

    if isinstance(scene_styles, dict):
        scenes = list(spec.get("scenes") or [])
        for idx_str, patch in scene_styles.items():
            try:
                idx = int(idx_str)
            except ValueError:
                continue
            if not (0 <= idx < len(scenes)):
                continue
            if patch is None or patch == {}:
                if scenes[idx].pop("style", None) is not None:
                    save_needed = True
            elif isinstance(patch, dict):
                cur_sc = dict(scenes[idx].get("style") or {})
                for k in ("headlineColor", "subheadlineColor", "accentColor", "headlineScale", "scrimOpacity"):
                    if k in patch:
                        if patch[k] in (None, ""):
                            cur_sc.pop(k, None)
                            save_needed = True
                        else:
                            cleaned = _clean_style_dict({k: patch[k]})
                            if k in cleaned:
                                cur_sc[k] = cleaned[k]
                                save_needed = True
                if cur_sc:
                    scenes[idx]["style"] = cur_sc
                else:
                    scenes[idx].pop("style", None)
        spec["scenes"] = scenes

    if save_needed:
        save_spec(reel_id, spec, snapshot_note=note)
    return spec


def reset_style_to_brand(reel_id: str) -> dict:
    spec = load_spec(reel_id)
    brand_id = (spec.get("brand") or {}).get("id") or "constructief"
    brand = load_brand(brand_id)
    _snapshot_history(reel_id, spec, note="before style reset to brand")
    spec.setdefault("brand", {})["palette"] = dict(brand["palette"])
    spec.pop("style", None)
    for sc in spec.get("scenes") or []:
        sc.pop("style", None)
    save_spec(reel_id, spec)
    return spec


def apply_style_request(reel_id: str, instruction: str) -> dict:
    """Dedicated AI Visual Style editor: edits ONLY colors, scales, scrim opacity,
    and card radius (never touches copy, scenes, or captions)."""
    spec = load_spec(reel_id)
    cur_palette = (spec.get("brand") or {}).get("palette") or {}
    cur_global = spec.get("style") or {}
    scene_summaries = [
        {
            "index": i,
            "type": s.get("type"),
            "headline": s.get("headline"),
            "background": s.get("background"),
            "style": s.get("style") or {},
        }
        for i, s in enumerate(spec.get("scenes") or [])
    ]

    sys_prompt = """You are a senior visual designer editing ONLY the visual style (colors, typography scale, overlay darkness, card corner radius) of an existing Instagram Reel.
Do NOT change any copy, headlines, icons, scene order, or captions.
Reply in the same language as the user's request.

Editable fields:
1. "palette_updates": optional object with hex colors (#RRGGBB) for:
   - "bg" (main dark background)
   - "bgElevated" (elevated card surface)
   - "text" (default body/headline color)
   - "textMuted" (secondary muted text color)
   - "accent" (primary accent color for icons, borders, CTA pill, progress bar)
   - "accent2" (secondary accent color)
   - "danger" (comparison problem color)
2. "global_style": optional object affecting ALL scenes:
   - "headlineColor": "#RRGGBB" or null to clear override
   - "subheadlineColor": "#RRGGBB" or null to clear override
   - "accentColor": "#RRGGBB" or null to clear override
   - "headlineScale": number 0.7..1.4 (e.g. 1.15 = 15% larger)
   - "bodyScale": number 0.75..1.35
   - "scrimOpacity": number 0.2..0.96 (photo/video dark overlay opacity)
   - "cardRadius": integer 8..48 (px)
3. "scene_styles": optional object mapping 0-based scene index string (e.g. "0", "2") to an override object (same keys: headlineColor, subheadlineColor, accentColor, headlineScale, scrimOpacity), or null to clear that scene's override.
4. "reset_to_brand": boolean (true ONLY if the user explicitly asks to reset styles back to brand defaults).

Tip: if the user says "change H1s / headlines to orange", set global_style.headlineColor to a tasteful crisp orange like "#F97316" or "#FF7A1A".

Return STRICT JSON:
{
  "summary": "1-sentence explanation of the visual changes applied",
  "reset_to_brand": false,
  "palette_updates": {},
  "global_style": {},
  "scene_styles": {}
}"""

    user_prompt = f"""Current palette:
{json.dumps(cur_palette, indent=2)}

Current global style overrides:
{json.dumps(cur_global, indent=2)}

Scenes:
{json.dumps(scene_summaries, indent=2, ensure_ascii=False)}

USER VISUAL STYLE REQUEST:
{instruction}"""

    raw = _openai_json(sys_prompt, user_prompt)
    if raw.get("reset_to_brand"):
        new_spec = reset_style_to_brand(reel_id)
        return {
            "spec": new_spec,
            "changed": True,
            "summary": str(raw.get("summary") or "Reset visual style back to brand defaults."),
        }

    pal = raw.get("palette_updates") if isinstance(raw.get("palette_updates"), dict) else None
    g_st = raw.get("global_style") if isinstance(raw.get("global_style"), dict) else None
    sc_st = raw.get("scene_styles") if isinstance(raw.get("scene_styles"), dict) else None
    changed = bool(pal or g_st or sc_st)
    new_spec = update_style(
        reel_id,
        palette_patch=pal,
        global_style=g_st,
        scene_styles=sc_st,
        note=f"before style chat: {instruction[:55]}",
    ) if changed else spec
    return {
        "spec": new_spec,
        "changed": changed,
        "summary": str(raw.get("summary") or ("Updated visual style." if changed else "No visual changes requested.")),
    }


def apply_change_request(
    reel_id: str,
    instruction: str,
    available_assets: list[dict] | None = None,
) -> dict:
    """Conversational CONTENT editor: edits ONLY content, structure, icons, timing,
    caption, or uploaded backgrounds (visual styling lives in the Visual Style tab)."""
    spec = load_spec(reel_id)
    brand = load_brand(spec["brand"]["id"])
    available_assets = available_assets or []
    asset_map = {str(a["id"]): a for a in available_assets if a.get("id") and a.get("path")}
    has_photo = bool(spec.get("backgroundAsset")) or any(a.get("kind") == "image" for a in available_assets)
    has_video = any(a.get("kind") == "video" for a in available_assets)

    sys_prompt = _schema_instructions(brand, has_photo=has_photo, has_video=has_video) + f"""

You are now acting as a conversational CONTENT editor revising an EXISTING Reel.
Only change content, copy, icons, timing, scene layout, caption, or background photo/video assignment.
Do NOT change colors, font sizes, or visual styling here — those live in the separate "Visual Style" tab.
If the user ONLY asks for color/font/style edits, leave everything empty and kindly direct them to the Visual Style tab (in the user's language).

Return STRICT JSON:
{{
  "summary": "Friendly 1-sentence explanation of exactly what you changed",
  "scene_updates": [
    {{ "index": 0, "scene": {{ ...full replacement scene object... }} }}
  ],
  "replace_all_scenes": false,
  "new_scenes": null,
  "caption": null,
  "hashtags": null,
  "global_background_asset_id": null
}}
For scene backgrounds using an uploaded asset, include "background_asset_id": "<id>" inside that scene object.
Only set "caption" / "hashtags" if the user asked to change the caption."""

    user_prompt = f"""Current Reel title: {spec.get('title')}
Current caption: {spec.get('caption', '')}
Current scenes (0-indexed):
{json.dumps(spec.get('scenes', []), indent=2, ensure_ascii=False)}

Available uploaded assets:
{_summarize_assets(available_assets)}

USER CHANGE REQUEST:
{instruction}"""

    raw = _openai_json(sys_prompt, user_prompt)
    changed = False
    changed_scenes: list[int] = []
    scenes = list(spec.get("scenes", []))
    snapshot_taken = False

    def _ensure_snapshot():
        nonlocal snapshot_taken
        if not snapshot_taken:
            _snapshot_history(reel_id, load_spec(reel_id), note=f"before chat edit: {instruction[:55]}")
            snapshot_taken = True

    def _apply_asset_to_scene(s_raw: dict, sc: dict):
        aid = s_raw.get("background_asset_id")
        a = _resolve_asset_choice(aid, asset_map)
        if a:
            rel = _stage_asset(reel_id, a["path"], f"u_{str(a['id'])[:8]}")
            sc["backgroundAsset"] = rel
            sc["background"] = "video" if a.get("kind", asset_kind(a["path"])) == "video" else "photo"

    if raw.get("global_background_asset_id"):
        a = _resolve_asset_choice(raw["global_background_asset_id"], asset_map)
        if a:
            _ensure_snapshot()
            rel = _stage_asset(reel_id, a["path"], f"u_{str(a['id'])[:8]}")
            spec["backgroundAsset"] = rel
            mode = "video" if a.get("kind", asset_kind(a["path"])) == "video" else "photo"
            for sc in scenes:
                sc["backgroundAsset"] = rel
                sc["background"] = mode
            changed = True

    if raw.get("replace_all_scenes") and isinstance(raw.get("new_scenes"), list) and raw["new_scenes"]:
        _ensure_snapshot()
        default_bg = "video" if (spec.get("backgroundAsset") and asset_kind(spec["backgroundAsset"]) == "video") else ("photo" if spec.get("backgroundAsset") else None)
        new_list = []
        for idx, s_raw in enumerate(raw["new_scenes"][:7]):
            sc = normalize_scene(s_raw, idx, default_bg=default_bg)
            _apply_asset_to_scene(s_raw, sc)
            new_list.append(sc)
        scenes = new_list
        changed_scenes = list(range(len(scenes)))
        changed = True
    elif isinstance(raw.get("scene_updates"), list) and raw["scene_updates"]:
        default_bg = "video" if (spec.get("backgroundAsset") and asset_kind(spec["backgroundAsset"]) == "video") else ("photo" if spec.get("backgroundAsset") else None)
        for upd in raw["scene_updates"]:
            if not isinstance(upd, dict) or not isinstance(upd.get("scene"), dict):
                continue
            idx = int(upd.get("index", -1))
            if not (0 <= idx < len(scenes)):
                continue
            _ensure_snapshot()
            s_raw = dict(upd["scene"])
            s_raw["id"] = scenes[idx].get("id") or f"s{idx + 1}"
            sc = normalize_scene(s_raw, idx, default_bg=default_bg)
            # Keep previous per-scene asset if none specified and background is photo/video
            if "backgroundAsset" not in sc and scenes[idx].get("backgroundAsset") and sc["background"] in ("photo", "video"):
                sc["backgroundAsset"] = scenes[idx]["backgroundAsset"]
            _apply_asset_to_scene(s_raw, sc)
            scenes[idx] = sc
            changed_scenes.append(idx)
            changed = True

    changed_caption = False
    if isinstance(raw.get("caption"), str) and raw["caption"].strip():
        _ensure_snapshot()
        spec["caption"] = raw["caption"].strip()
        changed_caption = True
        changed = True
    if isinstance(raw.get("hashtags"), list) and raw["hashtags"]:
        _ensure_snapshot()
        spec["hashtags"] = [h if str(h).startswith("#") else f"#{h}" for h in raw["hashtags"][:12]]
        changed_caption = True
        changed = True

    spec["scenes"] = scenes
    if changed:
        save_spec(reel_id, spec)

    return {
        "spec": spec,
        "changed": changed,
        "changed_scenes": changed_scenes,
        "changed_caption": changed_caption,
        "summary": str(raw.get("summary") or ("Updated your Reel." if changed else "No changes needed.")),
    }


def compute_batch_slots(
    count: int,
    account: str | None = None,
    start_date: str | None = None,
    time_hhmm: str = "19:05",
    every_days: int = 2,
) -> list[dict]:
    """Compute previewable schedule slots for 1 or N videos in the account timezone."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from ig_common import load_accounts, resolve_publish_at

    tz = "Europe/Brussels"
    if account:
        accts = load_accounts()
        if account in accts and accts[account].get("timezone"):
            tz = accts[account]["timezone"]
    else:
        try:
            accts = load_accounts()
            if accts:
                first = next(iter(accts.values()))
                tz = first.get("timezone") or tz
        except SystemExit:
            pass

    zone = ZoneInfo(tz)
    if start_date:
        base_day = datetime.strptime(start_date, "%Y-%m-%d").date()
    else:
        base_day = datetime.now(zone).date() + timedelta(days=1)

    step = max(1, int(every_days or 2))
    slots = []
    for i in range(max(1, count)):
        d = base_day + timedelta(days=i * step)
        utc_dt = resolve_publish_at(d.strftime("%Y-%m-%d"), time_hhmm, tz)
        local_dt = utc_dt.astimezone(zone)
        slots.append({
            "index": i,
            "date": local_dt.strftime("%Y-%m-%d"),
            "at": local_dt.strftime("%H:%M"),
            "timezone": tz,
            "display": local_dt.strftime("%a %d %b %Y · %H:%M ") + tz,
            "utc": iso(utc_dt),
        })
    return slots


# ---- Rendering & QA contact sheet ---------------------------------------

def _ensure_studio_ready():
    if not (STUDIO_DIR / "node_modules").exists():
        raise RuntimeError(
            "studio/node_modules is missing. Run: npm --prefix studio install"
        )


def _generate_contact_sheet(mp4: Path, spec: dict, out_jpg: Path):
    """Extract one representative frame per scene (at ~65% into each scene) into a clean grid."""
    import math
    from PIL import Image, ImageDraw, ImageFont

    scenes = spec.get("scenes", [])
    if not scenes:
        return
    tmp_dir = out_jpg.parent / ".frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    thumbs = []
    t = 0.0
    for i, s in enumerate(scenes):
        dur = float(s.get("durationSec", 3.5))
        sample_t = t + dur * 0.65
        t += dur
        f_png = tmp_dir / f"scene_{i + 1}.jpg"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{sample_t:.2f}", "-i", str(mp4),
             "-frames:v", "1", "-q:v", "3", str(f_png)],
            capture_output=True, check=False,
        )
        if f_png.exists():
            thumbs.append((i + 1, s.get("type", ""), s.get("headline", ""), sample_t, f_png))

    if not thumbs:
        return
    tw, th = 360, 640
    cols = min(len(thumbs), 3)
    rows = math.ceil(len(thumbs) / cols)
    pad = 20
    header_h = 46
    canvas = Image.new(
        "RGB",
        (cols * tw + (cols + 1) * pad, rows * (th + header_h) + (rows + 1) * pad),
        (12, 16, 22),
    )
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 18)
    except Exception:
        font = ImageFont.load_default()

    for idx, (num, stype, head, ts, path) in enumerate(thumbs):
        r = idx // cols
        c = idx % cols
        x = pad + c * (tw + pad)
        y = pad + r * (th + header_h + pad)
        label = f"#{num} {stype} ({ts:.1f}s)"
        draw.text((x + 6, y + 10), label, fill=(229, 165, 75), font=font)
        im = Image.open(path).convert("RGB").resize((tw, th), Image.LANCZOS)
        canvas.paste(im, (x, y + header_h))
    canvas.save(out_jpg, "JPEG", quality=88)
    shutil.rmtree(tmp_dir, ignore_errors=True)


def _mux_silent_audio_and_faststart(src_mp4: Path, dst_mp4: Path):
    """Ensure every rendered Reel has IG-compliant AAC 48kHz stereo, closed GOP, bt709, faststart."""
    info = ig_media.probe(src_mp4)
    has_audio = ig_media._first(info, "audio") is not None
    dur = float(info.get("format", {}).get("duration") or 0)

    cmd = ["ffmpeg", "-y", "-i", str(src_mp4)]
    if not has_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
    cmd += ["-map", "0:v:0"]
    if has_audio:
        cmd += ["-map", "0:a:0", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,apad"]
    else:
        cmd += ["-map", "1:a:0"]
    cmd += [
        "-t", f"{dur:.3f}",
        "-c:v", "libx264", "-preset", "medium", "-profile:v", "high", "-level", "4.1",
        "-pix_fmt", "yuv420p",
        "-g", "60", "-keyint_min", "60", "-sc_threshold", "0",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-crf", "19", "-maxrate", "14M", "-bufsize", "28M",
        "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", "-r", "30",
        str(dst_mp4),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg finalize failed:\n{p.stderr[-800:]}")


def render_reel(reel_id: str, show_safe_zones: bool = False) -> dict:
    _ensure_studio_ready()
    spec = load_spec(reel_id)
    render_spec = dict(spec)
    render_spec["showSafeZones"] = show_safe_zones

    rd = reel_dir(reel_id)
    rd.mkdir(parents=True, exist_ok=True)
    props_file = rd / ".render-props.json"
    atomic_write_json(props_file, {"spec": render_spec})

    raw_mp4 = rd / (".raw-safezones.mp4" if show_safe_zones else ".raw-reel.mp4")
    final_mp4 = safezone_mp4(reel_id) if show_safe_zones else output_mp4(reel_id)

    cmd = [
        "npx", "remotion", "render",
        "src/index.ts", "InfographicReel",
        str(raw_mp4),
        f"--props={props_file}",
        "--codec=h264",
        "--pixel-format=yuv420p",
        "--overwrite",
    ]
    log(f"rendering {reel_id} ({len(spec['scenes'])} scenes, safe_zones={show_safe_zones})...")
    p = subprocess.run(cmd, cwd=str(STUDIO_DIR), capture_output=True, text=True)
    props_file.unlink(missing_ok=True)
    if p.returncode != 0:
        raise RuntimeError(f"Remotion render failed:\n{p.stdout[-800:]}\n{p.stderr[-1200:]}")

    _mux_silent_audio_and_faststart(raw_mp4, final_mp4)
    raw_mp4.unlink(missing_ok=True)

    probe_stats = ig_media.validate(final_mp4, "REEL")
    sheet = contact_sheet_path(reel_id)
    if not show_safe_zones:
        _generate_contact_sheet(final_mp4, spec, sheet)

    return {
        "reel_id": reel_id,
        "mp4": str(final_mp4),
        "contact_sheet": str(sheet) if sheet.exists() else None,
        "stats": probe_stats,
    }


def approve_reel(
    reel_id: str,
    account: str | None = None,
    mode: str = "draft",
    date_str: str | None = None,
    at: str | None = None,
) -> str:
    """Send a rendered Reel into the existing ig_jobs draft or scheduled queue."""
    mp4 = output_mp4(reel_id)
    if not mp4.exists():
        raise FileNotFoundError(f"reel '{reel_id}' has not been rendered yet; run render-reel first")
    spec = load_spec(reel_id)
    caption = (spec.get("caption") or "").strip()

    cmd = [
        sys.executable, str(PROJECT / "scripts" / "ig_jobs.py"),
        "submit", str(mp4), "reel", "--caption", caption,
    ]
    if account:
        cmd += ["--account", account]
    if mode == "draft":
        cmd += ["--draft"]
    elif mode == "now":
        cmd += ["--now"]
    elif mode == "at":
        if not at:
            raise ValueError("pass --at HH:MM when scheduling")
        if date_str:
            cmd += ["--date", date_str]
        cmd += ["--at", at]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"submit failed:\n{p.stderr}\n{p.stdout}")
    return (p.stdout + p.stderr).strip()


# ---- CLI -----------------------------------------------------------------

def main(argv=None):
    p = argparse.ArgumentParser(description="Prompt-to-Reel generator and editor")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("create", help="create a Reel from a detailed prompt")
    c.add_argument("prompt")
    c.add_argument("--brand", default="constructief")
    c.add_argument("--bg", help="optional background image path")
    c.add_argument("--audio", help="optional audio/voiceover/music path")
    c.add_argument("--scenes", type=int, default=5)
    c.add_argument("--id", help="custom reel id")
    c.add_argument("--no-render", action="store_true")

    r = sub.add_parser("render", help="render an existing reel spec to MP4")
    r.add_argument("reel_id")
    r.add_argument("--safe-zones", action="store_true")

    rs = sub.add_parser("redo-scene", help="regenerate one scene (1-based index)")
    rs.add_argument("reel_id")
    rs.add_argument("scene_number", type=int, help="1-based scene number")
    rs.add_argument("instruction")
    rs.add_argument("--no-render", action="store_true")

    rc = sub.add_parser("redo-caption", help="regenerate only the caption")
    rc.add_argument("reel_id")
    rc.add_argument("instruction", nargs="?", default="")

    u = sub.add_parser("undo", help="revert last edit/redo")
    u.add_argument("reel_id")
    u.add_argument("--no-render", action="store_true")

    ap = sub.add_parser("approve", help="send rendered Reel to ig_jobs draft/queue")
    ap.add_argument("reel_id")
    ap.add_argument("--account")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--now", action="store_true")
    ap.add_argument("--date")
    ap.add_argument("--at")

    ls = sub.add_parser("list", help="list all generated reels")

    args = p.parse_args(argv)

    if args.cmd == "create":
        spec = generate_spec_from_prompt(
            args.prompt, brand_id=args.brand, bg_image=args.bg,
            audio_file=args.audio, reel_id=args.id, target_scenes=args.scenes,
        )
        log(f"created reel {spec['id']} ({len(spec['scenes'])} scenes): {spec['title']}")
        log(f"spec: {spec_path(spec['id'])}")
        if not args.no_render:
            res = render_reel(spec["id"])
            log(f"rendered: {res['mp4']} ({res['stats']['bytes'] / 1e6:.2f} MB, {res['stats']['duration']:.1f}s)")
            if res["contact_sheet"]:
                log(f"contact sheet: {res['contact_sheet']}")
        log(f"preview in browser: ./ig preview {spec['id']}")

    elif args.cmd == "render":
        res = render_reel(args.reel_id, show_safe_zones=args.safe_zones)
        log(f"rendered: {res['mp4']} ({res['stats']['bytes'] / 1e6:.2f} MB, {res['stats']['duration']:.1f}s)")
        if res["contact_sheet"]:
            log(f"contact sheet: {res['contact_sheet']}")

    elif args.cmd == "redo-scene":
        idx = args.scene_number - 1
        spec = redo_scene(args.reel_id, idx, args.instruction)
        log(f"updated scene {args.scene_number} in {args.reel_id}")
        if not args.no_render:
            res = render_reel(args.reel_id)
            log(f"re-rendered: {res['mp4']}")

    elif args.cmd == "redo-caption":
        spec = redo_caption(args.reel_id, args.instruction)
        log("updated caption:\n" + spec["caption"])

    elif args.cmd == "undo":
        undo_spec(args.reel_id)
        log(f"reverted {args.reel_id} to previous version")
        if not args.no_render:
            res = render_reel(args.reel_id)
            log(f"re-rendered: {res['mp4']}")

    elif args.cmd == "approve":
        mode = "now" if args.now else ("at" if args.at else "draft")
        out = approve_reel(args.reel_id, account=args.account, mode=mode,
                           date_str=args.date, at=args.at)
        log(out)

    elif args.cmd == "list":
        items = list_reels()
        if not items:
            print("no reels yet — run: ./ig create-reel \"your prompt\"")
            return
        print(f"{'id':18} {'scenes':6} {'dur':6} {'mp4':5} title")
        for it in items:
            mark = "yes" if it["rendered"] else "no"
            print(f"{it['id']:18} {it['scene_count']:<6} {it['duration_sec']:<6} {mark:5} {it['title']}")


if __name__ == "__main__":
    main()
