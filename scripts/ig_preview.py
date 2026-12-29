#!/usr/bin/env python3
"""Local Web GUI backend for IG Reel Studio.

Full end-to-end workflow:
  1. Write a detailed prompt + upload photos/videos/audio (for 1 or N Reels)
  2. Answer smart clarifying questions if anything is unclear
  3. Preview rendered 9:16 Reel(s) with IG safe-zone overlay + ask for changes
     conversationally or edit individual scenes (with version history & undo)
  4. Approve and schedule 1 or many videos (drafts, auto-spaced series, custom dates, or now)

Usage:
  ./ig gui [--port 8765]
  ./ig preview [REEL_ID] [--port 8765]
"""
import argparse
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_file
from werkzeug.utils import secure_filename

import ig_reel
from ig_common import (
    PROJECT, atomic_write_json, dirs, iso, load_accounts, now_utc, read_json, log,
)
from ig_store import list_jobs, load_job

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 250 * 1024 * 1024  # 250 MB upload cap

UI_PATH = Path(__file__).resolve().parent / "studio_ui.html"
ALLOWED_EXTS = {
    ".jpg", ".jpeg", ".png", ".webp",
    ".mp4", ".mov", ".m4v", ".webm",
    ".mp3", ".wav", ".m4a", ".aac",
}

# Serialized render queue so batch renders never thrash RAM/CPU
_RENDER_QUEUE: "queue.Queue[tuple[str, bool]]" = queue.Queue()
_RENDER_STATE: dict[str, dict] = {}
_STATE_LOCK = threading.Lock()
_WORKER_STARTED = False


def _set_render_state(reel_id: str, status: str, message: str = ""):
    with _STATE_LOCK:
        _RENDER_STATE[reel_id] = {
            "status": status,
            "message": message,
            "ts": time.time(),
        }


def _get_render_state(reel_id: str) -> dict:
    with _STATE_LOCK:
        return _RENDER_STATE.get(reel_id, {"status": "idle", "message": ""})


def _render_worker():
    while True:
        reel_id, safe_zones = _RENDER_QUEUE.get()
        try:
            _set_render_state(reel_id, "rendering", "Rendering MP4 & contact sheet...")
            res = ig_reel.render_reel(reel_id, show_safe_zones=safe_zones)
            mb = res["stats"]["bytes"] / 1e6
            dur = res["stats"]["duration"]
            _set_render_state(reel_id, "done", f"Ready ({mb:.1f} MB · {dur:.1f}s)")
        except Exception as e:
            _set_render_state(reel_id, "error", str(e))
        finally:
            _RENDER_QUEUE.task_done()


def _enqueue_render(reel_id: str, safe_zones: bool = False):
    global _WORKER_STARTED
    with _STATE_LOCK:
        if not _WORKER_STARTED:
            threading.Thread(target=_render_worker, daemon=True).start()
            _WORKER_STARTED = True
        cur = _RENDER_STATE.get(reel_id, {})
        if cur.get("status") in ("queued", "rendering"):
            return False
        _RENDER_STATE[reel_id] = {
            "status": "queued",
            "message": "Queued for rendering...",
            "ts": time.time(),
        }
    _RENDER_QUEUE.put((reel_id, safe_zones))
    return True


# ---- Uploaded Asset Library ----------------------------------------------

def _uploads_dir() -> Path:
    d = ig_reel.reels_root() / "_uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _manifest_path() -> Path:
    return _uploads_dir() / "manifest.json"


def _load_assets() -> list[dict]:
    data = read_json(_manifest_path(), [])
    if not isinstance(data, list):
        return []
    return [a for a in data if a.get("path") and Path(a["path"]).exists()]


def _save_assets(assets: list[dict]):
    atomic_write_json(_manifest_path(), assets)


def _register_asset(src_path: Path, display_name: str | None = None) -> dict:
    ext = src_path.suffix.lower()
    aid = f"a-{uuid.uuid4().hex[:8]}"
    safe = secure_filename(display_name or src_path.name) or f"asset{ext}"
    if Path(safe).suffix.lower() != ext:
        safe = Path(safe).stem + ext
    dest = _uploads_dir() / f"{aid}_{safe}"
    if src_path.resolve() != dest.resolve():
        shutil.copy2(src_path, dest)
    kind = ig_reel.asset_kind(str(dest))
    item = {
        "id": aid,
        "name": display_name or src_path.name,
        "kind": kind,
        "size": dest.stat().st_size,
        "path": str(dest),
        "created_at": iso(now_utc()),
    }
    assets = _load_assets()
    assets.insert(0, item)
    _save_assets(assets)
    return item


def _public_asset(a: dict) -> dict:
    return {
        "id": a["id"],
        "name": a["name"],
        "kind": a["kind"],
        "size": a.get("size", 0),
        "created_at": a.get("created_at", ""),
        "url": f"/api/assets/{a['id']}/file",
    }


def _select_assets_by_ids(ids: list[str] | None) -> list[dict]:
    all_assets = _load_assets()
    if not ids:
        return []
    id_set = set(str(x) for x in ids)
    return [a for a in all_assets if str(a["id"]) in id_set]


# ---- Routes: UI & Metadata -----------------------------------------------

@app.get("/")
def index():
    initial = request.args.get("reel") or app.config.get("INITIAL_REEL") or ""
    if not UI_PATH.exists():
        return Response("studio_ui.html missing", status=500)
    html = UI_PATH.read_text(encoding="utf-8")
    html = html.replace("__INITIAL_REEL__", json.dumps(initial))
    return Response(html, mimetype="text/html")


@app.get("/api/meta")
def api_meta():
    try:
        accts_raw = load_accounts()
        accounts = [
            {"name": k, "timezone": v.get("timezone", "Europe/Brussels")}
            for k, v in sorted(accts_raw.items())
        ]
    except SystemExit:
        accounts = []
    return jsonify({
        "brands": ig_reel.list_brands(),
        "accounts": accounts,
        "icons": ig_reel.AVAILABLE_ICONS,
        "scene_types": list(ig_reel.SCENE_TYPES),
        "has_openai_key": bool(os.environ.get("OPENAI_API_KEY")),
        "openai_model": os.environ.get("OPENAI_MODEL", ""),
    })


# ---- Routes: Uploads & Assets --------------------------------------------

@app.get("/api/assets")
def api_list_assets():
    inbox_files = []
    inbox = dirs()["inbox"]
    if inbox.exists():
        for p in sorted(inbox.iterdir()):
            if p.is_file() and p.suffix.lower() in ALLOWED_EXTS:
                inbox_files.append({
                    "name": p.name,
                    "kind": ig_reel.asset_kind(p.name),
                    "size": p.stat().st_size,
                })
    return jsonify({
        "assets": [_public_asset(a) for a in _load_assets()],
        "inbox_files": inbox_files,
    })


@app.post("/api/assets/upload")
def api_upload_assets():
    files = request.files.getlist("files") or request.files.getlist("file")
    if not files:
        return jsonify({"error": "No files uploaded"}), 400
    created = []
    errors = []
    for fh in files:
        fname = fh.filename or ""
        ext = Path(fname).suffix.lower()
        if ext not in ALLOWED_EXTS:
            errors.append(f"{fname}: unsupported file type ({ext})")
            continue
        aid = f"a-{uuid.uuid4().hex[:8]}"
        safe = secure_filename(fname) or f"upload{ext}"
        dest = _uploads_dir() / f"{aid}_{safe}"
        fh.save(str(dest))
        item = {
            "id": aid,
            "name": fname,
            "kind": ig_reel.asset_kind(str(dest)),
            "size": dest.stat().st_size,
            "path": str(dest),
            "created_at": iso(now_utc()),
        }
        assets = _load_assets()
        assets.insert(0, item)
        _save_assets(assets)
        created.append(_public_asset(item))
    return jsonify({"uploaded": created, "errors": errors})


@app.post("/api/assets/import-inbox")
def api_import_inbox():
    body = request.get_json(force=True) or {}
    names = body.get("names") or []
    inbox = dirs()["inbox"]
    imported = []
    for name in names:
        safe = Path(str(name)).name
        p = inbox / safe
        if p.exists() and p.is_file() and p.suffix.lower() in ALLOWED_EXTS:
            item = _register_asset(p, display_name=safe)
            imported.append(_public_asset(item))
    return jsonify({"imported": imported})


@app.delete("/api/assets/<aid>")
def api_delete_asset(aid):
    assets = _load_assets()
    kept = []
    removed = False
    for a in assets:
        if a["id"] == aid:
            removed = True
            try:
                Path(a["path"]).unlink(missing_ok=True)
            except OSError:
                pass
        else:
            kept.append(a)
    if removed:
        _save_assets(kept)
    return jsonify({"ok": removed})


@app.get("/api/assets/<aid>/file")
def api_asset_file(aid):
    for a in _load_assets():
        if a["id"] == aid:
            return send_file(a["path"], conditional=True)
    return jsonify({"error": "asset not found"}), 404


# ---- Routes: Studio Q&A & Batch Generation -------------------------------

@app.post("/api/studio/plan")
def api_studio_plan():
    body = request.get_json(force=True) or {}
    prompt = (body.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "Please enter a prompt describing your Reel(s)."}), 400
    selected = _select_assets_by_ids(body.get("asset_ids"))
    try:
        plan = ig_reel.plan_questions(
            prompt=prompt,
            brand_id=body.get("brand") or "constructief",
            assets=selected,
            video_count=int(body.get("video_count") or 1),
            target_scenes=int(body.get("scenes") or 5),
            prior_answers=body.get("prior_answers") or None,
        )
        return jsonify(plan)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.post("/api/studio/generate")
def api_studio_generate():
    body = request.get_json(force=True) or {}
    prompt = (body.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "Prompt is required."}), 400
    selected = _select_assets_by_ids(body.get("asset_ids"))
    audio_path = None
    for a in selected:
        if a.get("kind") == "audio":
            audio_path = a["path"]
            break
    visual_assets = [a for a in selected if a.get("kind") in ("image", "video")]
    try:
        specs = ig_reel.generate_batch_from_brief(
            prompt=prompt,
            brand_id=body.get("brand") or "constructief",
            assets=visual_assets,
            answers=body.get("answers") or {},
            video_count=int(body.get("video_count") or 1),
            target_scenes=int(body.get("scenes") or 5),
            audio_file=audio_path,
        )
        for sp in specs:
            _enqueue_render(sp["id"])
        return jsonify({
            "reels": [{"id": s["id"], "title": s["title"], "spec": s} for s in specs],
            "ids": [s["id"] for s in specs],
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ---- Routes: Individual Reels, Chat Redo & History -----------------------

@app.get("/api/reels")
def api_reels():
    items = ig_reel.list_reels()
    for it in items:
        it["render_state"] = _get_render_state(it["id"])
    return jsonify({"reels": items})


@app.get("/api/reels/<reel_id>")
def api_get_reel(reel_id):
    try:
        spec = ig_reel.load_spec(reel_id)
        return jsonify({
            "spec": spec,
            "rendered": ig_reel.output_mp4(reel_id).exists(),
            "has_contact_sheet": ig_reel.contact_sheet_path(reel_id).exists(),
            "history": ig_reel.list_history(reel_id),
            "render_state": _get_render_state(reel_id),
        })
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404


@app.get("/api/reels/<reel_id>/status")
def api_status(reel_id):
    st = _get_render_state(reel_id)
    return jsonify({
        **st,
        "rendered": ig_reel.output_mp4(reel_id).exists(),
        "has_contact_sheet": ig_reel.contact_sheet_path(reel_id).exists(),
    })


@app.get("/api/reels/<reel_id>/video")
def api_video(reel_id):
    mp4 = ig_reel.output_mp4(reel_id)
    if not mp4.exists():
        return jsonify({"error": "not rendered yet"}), 404
    as_dl = request.args.get("download") == "1"
    return send_file(mp4, mimetype="video/mp4", as_attachment=as_dl,
                     download_name=f"{reel_id}.mp4", conditional=True)


@app.get("/api/reels/<reel_id>/contact-sheet")
def api_contact_sheet(reel_id):
    jpg = ig_reel.contact_sheet_path(reel_id)
    if not jpg.exists():
        return jsonify({"error": "contact sheet not found"}), 404
    return send_file(jpg, mimetype="image/jpeg")


@app.post("/api/reels/<reel_id>/chat")
def api_chat_edit(reel_id):
    body = request.get_json(force=True) or {}
    instr = (body.get("instruction") or "").strip()
    if not instr:
        return jsonify({"error": "Type what you'd like changed."}), 400
    try:
        visual_assets = [a for a in _load_assets() if a.get("kind") in ("image", "video")]
        res = ig_reel.apply_change_request(reel_id, instr, available_assets=visual_assets)
        needs_render = bool(res["changed"] and (res["changed_scenes"] or "background" in instr.lower() or "video" in instr.lower() or "photo" in instr.lower()))
        if res["changed"] and body.get("render", True):
            # Re-render if visuals changed (always safe if only caption didn't change)
            if res["changed_scenes"] or not res["changed_caption"] or needs_render:
                _enqueue_render(reel_id)
        return jsonify({
            "summary": res["summary"],
            "changed": res["changed"],
            "changed_scenes": res["changed_scenes"],
            "changed_caption": res["changed_caption"],
            "rendering": bool(res["changed"] and body.get("render", True) and (res["changed_scenes"] or not res["changed_caption"])),
            "spec": res["spec"],
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.put("/api/reels/<reel_id>/style")
def api_update_style(reel_id):
    body = request.get_json(force=True) or {}
    try:
        spec = ig_reel.update_style(
            reel_id,
            palette_patch=body.get("palette"),
            global_style=body.get("global_style"),
            scene_styles=body.get("scene_styles"),
        )
        if body.get("render", True):
            _enqueue_render(reel_id)
        return jsonify({"spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.post("/api/reels/<reel_id>/style/chat")
def api_style_chat(reel_id):
    body = request.get_json(force=True) or {}
    instr = (body.get("instruction") or "").strip()
    if not instr:
        return jsonify({"error": "Describe the visual style change you want."}), 400
    try:
        res = ig_reel.apply_style_request(reel_id, instr)
        if res["changed"] and body.get("render", True):
            _enqueue_render(reel_id)
        return jsonify({
            "summary": res["summary"],
            "changed": res["changed"],
            "rendering": bool(res["changed"] and body.get("render", True)),
            "spec": res["spec"],
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.post("/api/reels/<reel_id>/style/reset")
def api_style_reset(reel_id):
    body = request.get_json(silent=True) or {}
    try:
        spec = ig_reel.reset_style_to_brand(reel_id)
        if body.get("render", True):
            _enqueue_render(reel_id)
        return jsonify({"spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.put("/api/reels/<reel_id>/scene/<int:idx>")
def api_update_scene(reel_id, idx):
    body = request.get_json(force=True) or {}
    try:
        spec = ig_reel.update_scene_direct(reel_id, idx, body.get("patch") or {})
        if body.get("render", True):
            _enqueue_render(reel_id)
        return jsonify({"spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.post("/api/reels/<reel_id>/scene/<int:idx>/redo")
def api_redo_scene(reel_id, idx):
    body = request.get_json(force=True) or {}
    instr = (body.get("instruction") or "").strip()
    if not instr:
        return jsonify({"error": "instruction required"}), 400
    try:
        spec = ig_reel.redo_scene(reel_id, idx, instr)
        if body.get("render", True):
            _enqueue_render(reel_id)
        return jsonify({"spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.post("/api/reels/<reel_id>/asset")
def api_assign_asset(reel_id):
    body = request.get_json(force=True) or {}
    aid = body.get("asset_id")
    scene_idx = body.get("scene_index")
    matches = _select_assets_by_ids([aid] if aid else [])
    if not matches:
        return jsonify({"error": "asset not found"}), 404
    a = matches[0]
    try:
        if scene_idx is None:
            spec = ig_reel.set_background_asset(reel_id, a["path"], apply_all=bool(body.get("apply_all")))
        else:
            rel = ig_reel._stage_asset(reel_id, a["path"], f"u_{a['id'][:8]}")
            mode = "video" if a["kind"] == "video" else "photo"
            spec = ig_reel.update_scene_direct(
                reel_id, int(scene_idx), {"background": mode, "backgroundAsset": rel}
            )
        if body.get("render", True):
            _enqueue_render(reel_id)
        return jsonify({"spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.put("/api/reels/<reel_id>/caption")
def api_save_caption(reel_id):
    body = request.get_json(force=True) or {}
    try:
        spec = ig_reel.load_spec(reel_id)
        spec["caption"] = (body.get("caption") or "").strip()
        ig_reel.save_spec(reel_id, spec, snapshot_note="before manual caption edit")
        return jsonify({"caption": spec["caption"]})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.post("/api/reels/<reel_id>/caption/redo")
def api_redo_caption(reel_id):
    body = request.get_json(force=True) or {}
    try:
        spec = ig_reel.redo_caption(reel_id, body.get("instruction") or "")
        return jsonify({"caption": spec["caption"], "hashtags": spec.get("hashtags", [])})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.post("/api/reels/<reel_id>/render")
def api_render(reel_id):
    started = _enqueue_render(reel_id)
    return jsonify({"started": started, "status": _get_render_state(reel_id)})


@app.post("/api/reels/<reel_id>/undo")
def api_undo(reel_id):
    try:
        spec = ig_reel.undo_spec(reel_id)
        _enqueue_render(reel_id)
        return jsonify({"spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.post("/api/reels/<reel_id>/revert")
def api_revert(reel_id):
    body = request.get_json(force=True) or {}
    try:
        spec = ig_reel.revert_to_version(reel_id, body["file"])
        _enqueue_render(reel_id)
        return jsonify({"spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


# Publish runner state (for immediate "Publish Now" & "Run Due Jobs Now")
_PUBLISH_LOCK = threading.Lock()
_PUBLISH_STATE: dict = {"status": "idle", "message": "", "job_ids": [], "jobs": [], "output": ""}


def _set_publish_state(**kw):
    with _PUBLISH_LOCK:
        _PUBLISH_STATE.update(kw)
        _PUBLISH_STATE["ts"] = time.time()


def _snapshot_job_outcomes(job_ids: list[str]) -> list[dict]:
    out = []
    for jid in job_ids:
        j = load_job(jid)
        if not j:
            continue
        out.append({
            "job_id": jid,
            "status": j.get("status"),
            "permalink": j.get("permalink"),
            "media_id": j.get("media_id"),
            "error": j.get("error"),
        })
    return out


def _start_publish_pass(job_ids: list[str] | None = None) -> bool:
    with _PUBLISH_LOCK:
        if _PUBLISH_STATE.get("status") == "running":
            return False
        targets = list(job_ids or [j["job_id"] for j in list_jobs("queue")])
        _PUBLISH_STATE.update({
            "status": "running",
            "message": "Uploading & publishing to Instagram...",
            "job_ids": targets,
            "jobs": [],
            "output": "",
            "ts": time.time(),
        })

    def _run():
        try:
            p = subprocess.run(
                [sys.executable, str(PROJECT / "scripts" / "ig_worker.py"), "--once"],
                capture_output=True, text=True, timeout=660,
            )
            combined = ((p.stdout or "") + "\n" + (p.stderr or "")).strip()
            outcomes = _snapshot_job_outcomes(targets)
            if p.returncode != 0:
                _set_publish_state(
                    status="error",
                    message=combined[-400:] or f"worker exited with code {p.returncode}",
                    jobs=outcomes,
                    output=combined[-1500:],
                )
                return
            pub_count = sum(1 for o in outcomes if o["status"] == "published")
            fail_count = sum(1 for o in outcomes if o["status"] in ("failed", "missed"))
            if fail_count:
                msg = f"Finished: {pub_count} published, {fail_count} failed/missed."
                st = "error" if pub_count == 0 else "done"
            elif pub_count:
                msg = f"Published {pub_count} Reel(s) to Instagram!"
                st = "done"
            else:
                msg = combined.splitlines()[-1] if combined else "Worker pass complete (no due jobs published)."
                st = "done"
            _set_publish_state(status=st, message=msg, jobs=outcomes, output=combined[-1500:])
        except Exception as e:
            _set_publish_state(
                status="error",
                message=str(e),
                jobs=_snapshot_job_outcomes(targets),
            )

    threading.Thread(target=_run, daemon=True).start()
    return True


def _tag_job_source(job_id: str, reel_id: str, where_hint: str | None = None):
    if not job_id:
        return
    for folder in ([where_hint] if where_hint else []) + ["queue", "drafts"]:
        p = dirs()[folder] / f"{job_id}.json"
        if p.exists():
            data = read_json(p)
            if data is not None:
                data["source_reel_id"] = reel_id
                atomic_write_json(p, data)
            return


def _queued_matches_for_reel(reel_id: str) -> list[dict]:
    """Return active queued jobs that match this Reel (by source_reel_id or exact caption)."""
    try:
        spec = ig_reel.load_spec(reel_id)
    except FileNotFoundError:
        return []
    cap = (spec.get("caption") or "").strip()
    matches = []
    for j in list_jobs("queue"):
        if j.get("status") in ("cancelled", "failed", "missed", "published"):
            continue
        same_id = j.get("source_reel_id") == reel_id
        same_cap = bool(cap and (j.get("caption") or "").strip() == cap)
        if same_id or same_cap:
            matches.append({
                "job_id": j.get("job_id"),
                "status": j.get("status"),
                "publish_at": j.get("publish_at"),
                "account": j.get("account"),
            })
    return matches


def _extract_job_id(output: str) -> str | None:
    m = re.search(r"\b(?:queued|drafted)\s+([0-9a-f]{12,24})\b", output)
    return m.group(1) if m else None


# ---- Routes: Batch Approve & Schedule + Live Queue -----------------------

@app.post("/api/schedule/preview")
def api_schedule_preview():
    body = request.get_json(force=True) or {}
    reel_ids = body.get("reel_ids") or []
    if not reel_ids:
        return jsonify({"error": "Select at least one Reel."}), 400
    account = body.get("account") or None
    mode = body.get("mode") or "series"
    start_date = body.get("start_date") or None
    time_hhmm = body.get("at") or "19:05"
    every_days = int(body.get("every_days") or 2)

    if mode == "series":
        slots = ig_reel.compute_batch_slots(
            count=len(reel_ids),
            account=account,
            start_date=start_date,
            time_hhmm=time_hhmm,
            every_days=every_days,
        )
        items = [{"reel_id": rid, **slots[i]} for i, rid in enumerate(reel_ids)]
    elif mode == "now":
        items = [{"reel_id": rid, "display": "Publish immediately (starts worker now)"} for rid in reel_ids]
    else:
        items = [{"reel_id": rid, "display": "Saved in drafts/ (unscheduled)"} for rid in reel_ids]

    for it in items:
        it["already_queued"] = _queued_matches_for_reel(it["reel_id"])
    return jsonify({"items": items})


@app.post("/api/schedule/confirm")
def api_schedule_confirm():
    body = request.get_json(force=True) or {}
    items = body.get("items") or []
    account = body.get("account") or None
    run_now = bool(body.get("run_now", True))
    if not items:
        return jsonify({"error": "No videos selected."}), 400

    results = []
    now_job_ids: list[str] = []
    for it in items:
        rid = it.get("reel_id")
        mode = it.get("mode") or "draft"
        try:
            out = ig_reel.approve_reel(
                rid,
                account=account,
                mode=mode,
                date_str=it.get("date") or None,
                at=it.get("at") or None,
            )
            jid = _extract_job_id(out)
            if jid:
                _tag_job_source(jid, rid, "drafts" if mode == "draft" else "queue")
                if mode == "now":
                    now_job_ids.append(jid)
            results.append({"reel_id": rid, "job_id": jid, "ok": True, "output": out})
        except Exception as e:
            results.append({"reel_id": rid, "ok": False, "error": str(e)})

    publishing = False
    if now_job_ids and run_now:
        publishing = _start_publish_pass(now_job_ids)
    ok_count = sum(1 for r in results if r["ok"])
    return jsonify({
        "ok_count": ok_count,
        "total": len(results),
        "results": results,
        "publishing": publishing,
        "publish_job_ids": now_job_ids,
    })


@app.get("/api/publish/status")
def api_publish_status():
    with _PUBLISH_LOCK:
        snap = dict(_PUBLISH_STATE)
    if snap.get("job_ids") and snap.get("status") in ("done", "error", "running"):
        snap["jobs"] = _snapshot_job_outcomes(snap["job_ids"])
    return jsonify(snap)


@app.post("/api/queue/run-now")
def api_queue_run_now():
    started = _start_publish_pass()
    with _PUBLISH_LOCK:
        snap = dict(_PUBLISH_STATE)
    return jsonify({"started": started, "state": snap})


@app.post("/api/queue/<job_id>/cancel")
def api_queue_cancel(job_id):
    if not re.match(r"^[0-9a-zA-Z_-]{4,64}$", job_id):
        return jsonify({"error": "invalid job_id"}), 400
    p = subprocess.run(
        [sys.executable, str(PROJECT / "scripts" / "ig_jobs.py"), "cancel", job_id],
        capture_output=True, text=True, timeout=30,
    )
    out = ((p.stdout or "") + " " + (p.stderr or "")).strip()
    if p.returncode != 0:
        return jsonify({"error": out or f"cancel failed (exit {p.returncode})"}), 400
    return jsonify({"ok": True, "output": out})


@app.get("/api/queue")
def api_queue():
    def _clean(j):
        return {
            "job_id": j.get("job_id"),
            "source_reel_id": j.get("source_reel_id"),
            "status": j.get("status"),
            "format": j.get("format"),
            "account": j.get("account"),
            "publish_at": j.get("publish_at"),
            "publish_at_local": j.get("publish_at_local"),
            "timezone": j.get("timezone"),
            "caption": (j.get("caption") or "")[:120],
            "permalink": j.get("permalink"),
            "error": j.get("error"),
        }

    return jsonify({
        "queue": [_clean(j) for j in sorted(list_jobs("queue"), key=lambda x: x.get("publish_at") or "")],
        "drafts": [_clean(j) for j in list_jobs("drafts")],
        "done": [_clean(j) for j in sorted(list_jobs("done"), key=lambda x: x.get("updated_at") or "", reverse=True)[:20]],
        "failed": [_clean(j) for j in sorted(list_jobs("failed"), key=lambda x: x.get("updated_at") or "", reverse=True)[:20]],
    })


def main(argv=None):
    p = argparse.ArgumentParser(description="IG Reel Studio Web GUI")
    p.add_argument("reel_id", nargs="?", default="")
    p.add_argument("--port", type=int, default=int(os.environ.get("IG_PREVIEW_PORT", "8765")))
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args(argv)

    app.config["INITIAL_REEL"] = args.reel_id
    url = f"http://127.0.0.1:{args.port}/" + (f"?reel={args.reel_id}" if args.reel_id else "")
    log(f"IG Reel Studio Web GUI running at {url}")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=args.port, threaded=True)


if __name__ == "__main__":
    main()
