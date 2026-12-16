#!/usr/bin/env python3
"""A fake Meta Graph API for offline tests. No network, no spend, no real post.

  mock_meta.py --port 8099

Supports the subset the bot uses: container create (image and resumable video),
rupload, container status, publish, quota, debug_token, /me/accounts, media list.
"""
import argparse
import os
import threading
from datetime import datetime, timezone

from flask import Flask, jsonify, request

app = Flask(__name__)

STATE = {
    "containers": {},
    "media": [],
    "publish_calls": 0,
    "next_container": 1,
    "next_media": 1,
    "lose_publish_once": os.environ.get("MOCK_LOSE_PUBLISH_ONCE", "0") == "1",
    "error_next": False,
    "fail_next_publish": False,
    "quota_usage": int(os.environ.get("MOCK_QUOTA", "0")),
}
LOCK = threading.Lock()
USERS = {"u1": {"username": "mockaccount"}, "u2": {"username": "secondaccount"}}
PAGES = {"p1": {"name": "Mock Page", "instagram_business_account": {"id": "u1"}},
         "p2": {"name": "Second Page", "instagram_business_account": {"id": "u2"}}}
MEDIA = {}


def _err(message, code=100, subcode=None, status=400):
    body = {"error": {"message": message, "code": code}}
    if subcode is not None:
        body["error"]["error_subcode"] = subcode
    return jsonify(body), status


@app.post("/<ver>/<ig_user>/media")
def create_media(ver, ig_user):
    body = request.get_json(silent=True) or request.form.to_dict()
    with LOCK:
        cid = f"c{STATE['next_container']}"
        STATE["next_container"] += 1
        upload_type = body.get("upload_type")
        if STATE["error_next"]:
            STATE["error_next"] = False
            status = "ERROR"
        elif upload_type == "resumable":
            status = "IN_PROGRESS"
        else:
            status = "FINISHED"
        STATE["containers"][cid] = {
            "status_code": status,
            "status": "Publishing status",
            "media_type": body.get("media_type") or "IMAGE",
            "caption": body.get("caption"),
            "published_id": None,
        }
        out = {"id": cid}
        if status == "IN_PROGRESS":
            out["uri"] = f"{request.host_url.rstrip('/')}/ig-api-upload/{ver}/{cid}"
    return jsonify(out)


@app.post("/ig-api-upload/<ver>/<cid>")
def upload(ver, cid):
    _ = request.get_data()
    with LOCK:
        c = STATE["containers"].get(cid)
        if not c:
            return _err("no such container", status=404)
        if c["status_code"] == "IN_PROGRESS":
            c["status_code"] = "FINISHED"
    return jsonify({"success": True, "message": "Upload successful."})


@app.post("/<ver>/<ig_user>/media_publish")
def publish(ver, ig_user):
    cid = request.values.get("creation_id") or (request.get_json(silent=True) or {}).get("creation_id")
    with LOCK:
        c = STATE["containers"].get(cid) if cid else None
        if not c:
            return _err("no such container", status=400)
        STATE["publish_calls"] += 1
        if STATE["fail_next_publish"]:
            STATE["fail_next_publish"] = False
            return _err("simulated transient publish failure", status=500)
        if c["status_code"] == "PUBLISHED":
            return _err("Media has already been published", code=24,
                        subcode=2207006, status=400)
        if c["status_code"] != "FINISHED":
            return _err(f"container is {c['status_code']}", code=9007, status=400)
        mid = f"m{STATE['next_media']}"
        STATE["next_media"] += 1
        c["status_code"] = "PUBLISHED"
        c["published_id"] = mid
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")
        STATE["media"].append({
            "id": mid, "timestamp": ts,
            "permalink": f"https://instagram.com/p/{mid}",
            "media_type": c.get("media_type"),
        })
        MEDIA[mid] = {"id": mid, "permalink": f"https://instagram.com/p/{mid}"}
        if STATE["lose_publish_once"]:
            STATE["lose_publish_once"] = False
            return _err("simulated dropped publish reply", status=500)
    return jsonify({"id": mid})


@app.get("/<ver>/<ident>")
def get_ident(ver, ident):
    with LOCK:
        if ident in STATE["containers"]:
            c = STATE["containers"][ident]
            return jsonify({"id": ident, "status_code": c["status_code"],
                            "status": c["status"]})
    if ident in USERS:
        return jsonify({"id": ident, "username": USERS[ident]["username"]})
    if ident in PAGES:
        p = PAGES[ident]
        return jsonify({"id": ident,
                        "instagram_business_account": p["instagram_business_account"]})
    if ident in MEDIA:
        return jsonify(MEDIA[ident])
    return _err("unknown id", status=404)


@app.get("/<ver>/<ig_user>/media")
def list_media(ver, ig_user):
    with LOCK:
        items = list(STATE["media"])
    return jsonify({"data": items})


@app.get("/<ver>/<ig_user>/content_publishing_limit")
def quota(ver, ig_user):
    return jsonify({"data": [{"quota_usage": STATE["quota_usage"], "config": {}}]})


@app.get("/<ver>/debug_token")
def debug(ver):
    return jsonify({"data": {
        "is_valid": True,
        "expires_at": 0,
        "scopes": ["instagram_basic", "instagram_content_publish",
                   "pages_show_list", "pages_read_engagement"],
    }})


@app.get("/<ver>/oauth/access_token")
def oauth(ver):
    return jsonify({"access_token": "mock-long-user-token"})


@app.get("/<ver>/me/accounts")
def me_accounts(ver):
    return jsonify({"data": [{
        "id": "p1", "name": "Mock Page",
        "access_token": "mock-page-token",
        "tasks": ["CREATE_CONTENT"],
    }]})


@app.get("/__stats")
def stats():
    with LOCK:
        return jsonify({
            "publish_calls": STATE["publish_calls"],
            "published": len(STATE["media"]),
            "containers": len(STATE["containers"]),
            "quota_usage": STATE["quota_usage"],
        })


@app.post("/__lose_once")
def lose_once():
    with LOCK:
        STATE["lose_publish_once"] = True
    return jsonify({"ok": True})


@app.post("/__fail_next_publish")
def fail_next_publish():
    with LOCK:
        STATE["fail_next_publish"] = True
    return jsonify({"ok": True})


@app.post("/__error_next")
def error_next():
    with LOCK:
        STATE["error_next"] = True
    return jsonify({"ok": True})


@app.post("/__set_quota/<int:n>")
def set_quota(n):
    with LOCK:
        STATE["quota_usage"] = n
    return jsonify({"ok": True})


@app.post("/__reset")
def reset():
    with LOCK:
        STATE["containers"].clear()
        STATE["media"].clear()
        STATE["publish_calls"] = 0
        STATE["next_container"] = 1
        STATE["next_media"] = 1
        STATE["lose_publish_once"] = os.environ.get("MOCK_LOSE_PUBLISH_ONCE", "0") == "1"
        STATE["error_next"] = False
        STATE["fail_next_publish"] = False
    return jsonify({"ok": True})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8099)
    args = p.parse_args()
    app.run(host="127.0.0.1", port=args.port, threaded=True)
