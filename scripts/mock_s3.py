#!/usr/bin/env python3
"""Tiny S3-compatible server (path-style) for offline tests. Memory only."""
import argparse
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

STORE = {}
LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _bucket_key(self):
        path = unquote(self.path.split("?", 1)[0]).lstrip("/")
        if path.startswith("__"):
            return None, None
        if "/" in path:
            bucket, key = path.split("/", 1)
            return bucket, key
        return path, ""

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_PUT(self):
        bucket, key = self._bucket_key()
        if bucket is None:
            return self._json(404, {})
        if self.headers.get("Expect", "").lower() == "100-continue":
            self.send_response_only(100)
            self.end_headers()
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b""
        ctype = self.headers.get("Content-Type", "application/octet-stream")
        with LOCK:
            STORE[(bucket, key)] = (body, ctype)
        etag = '"%s"' % hashlib.md5(body).hexdigest()
        self.send_response(200)
        self.send_header("ETag", etag)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/__stats"):
            with LOCK:
                objects = [
                    {"bucket": b, "key": k, "size": len(v[0]), "content_type": v[1]}
                    for (b, k), v in STORE.items()
                ]
            return self._json(200, {"objects": objects})
        bucket, key = self._bucket_key()
        with LOCK:
            obj = STORE.get((bucket, key))
        if not obj:
            return self._json(404, {"error": "not found"})
        body, ctype = obj
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_DELETE(self):
        bucket, key = self._bucket_key()
        with LOCK:
            existed = STORE.pop((bucket, key), None)
        self.send_response(204 if existed else 404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        if self.path.startswith("/__reset"):
            with LOCK:
                STORE.clear()
            return self._json(200, {"ok": True})
        return self._json(404, {})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8100)
    args = p.parse_args()
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
