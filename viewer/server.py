#!/usr/bin/env python3
"""RingLocal viewer: browse/play recorded Ring clips and edit recorder settings.

Standard library only. Endpoints:
  GET  /                    the web app
  GET  /api/clips           list of clips + cameras + "recording now" state
  GET  /api/settings        current settings and storage stats
  POST /api/settings        save settings  {retention_days, clip_seconds, cameras:{id:name}}
  POST /api/delete          delete a clip  {path}
  GET  /media/<path>        stream an mp4 (supports Range for seeking / Safari)
  GET  /thumb/<path>        jpg thumbnail (generated on first request with ffmpeg)
"""
import json
import os
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

REC = Path(os.environ.get("RECORDINGS", "/recordings")).resolve()
CFG = Path(os.environ.get("CONFIG", "/config"))
STATIC = Path(__file__).resolve().parent / "static"
PORT = int(os.environ.get("PORT", "8090"))

SETTINGS_FILE = CFG / "settings.env"
CAMERAS_FILE = CFG / "cameras.json"
DEFAULTS = {"RETENTION_DAYS": 30, "CLIP_SECONDS": 60}
LIMITS = {"RETENTION_DAYS": (0, 3650), "CLIP_SECONDS": (10, 600)}
CLIP_RE = re.compile(r"^(\d{2})-(\d{2})-(\d{2})_([A-Za-z]+)\.mp4$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CAM_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

thumb_slots = threading.Semaphore(2)
thumb_lock = threading.Lock()
thumb_busy = set()


# ---------- settings ----------
def read_settings():
    s = dict(DEFAULTS)
    try:
        for line in SETTINGS_FILE.read_text().splitlines():
            m = re.match(r"^([A-Z_]+)=(\d+)\s*$", line)
            if m and m.group(1) in s:
                s[m.group(1)] = int(m.group(2))
    except FileNotFoundError:
        pass
    return s


def write_settings(s):
    CFG.mkdir(parents=True, exist_ok=True)
    text = "# Managed by the RingLocal viewer (Settings page)\n" + "".join(
        f"{k}={s[k]}\n" for k in DEFAULTS
    )
    with open(SETTINGS_FILE, "w") as f:
        f.write(text)


def read_cameras():
    try:
        data = json.loads(CAMERAS_FILE.read_text())
        return {k: str(v) for k, v in data.items() if CAM_RE.match(k)}
    except (FileNotFoundError, ValueError):
        return {}


def write_cameras(cams):
    CFG.mkdir(parents=True, exist_ok=True)
    with open(CAMERAS_FILE, "w") as f:
        json.dump(cams, f, indent=2)


# ---------- clips ----------
def scan():
    clips, recording, cam_ids = [], set(), set()
    if not REC.exists():
        return clips, recording, cam_ids
    for cam in REC.iterdir():
        if not cam.is_dir() or not CAM_RE.match(cam.name):
            continue
        cam_ids.add(cam.name)
        for day in cam.iterdir():
            if not day.is_dir() or not DATE_RE.match(day.name):
                continue
            for f in day.iterdir():
                if f.name.endswith(".mp4.part"):
                    if time.time() - f.stat().st_mtime < 30:
                        recording.add(cam.name)
                    continue
                m = CLIP_RE.match(f.name)
                if not m:
                    continue
                st = f.stat()
                rel = f.relative_to(REC).as_posix()
                clips.append({
                    "path": rel,
                    "camera": cam.name,
                    "date": day.name,
                    "time": f"{m.group(1)}:{m.group(2)}:{m.group(3)}",
                    "kind": m.group(4).lower(),
                    "size": st.st_size,
                    "mtime": st.st_mtime,
                })
    clips.sort(key=lambda c: (c["date"], c["time"]), reverse=True)
    return clips, recording, cam_ids


def safe_path(rel, suffix):
    rel = unquote(rel).lstrip("/")
    p = (REC / rel).resolve()
    if REC not in p.parents or p.suffix != suffix:
        return None
    return p


def make_thumb(mp4):
    jpg = mp4.with_suffix(".jpg")
    if jpg.exists():
        return jpg
    with thumb_lock:
        if mp4 in thumb_busy:
            return None
        thumb_busy.add(mp4)
    try:
        with thumb_slots:
            tmp = jpg.with_suffix(".tmp.jpg")
            for ss in ("2", "0"):
                r = subprocess.run(
                    ["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", ss, "-i", str(mp4),
                     "-frames:v", "1", "-vf", "scale=480:-2", "-y", str(tmp)],
                    capture_output=True, timeout=30,
                )
                if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0:
                    tmp.replace(jpg)
                    return jpg
            tmp.unlink(missing_ok=True)
            return None
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        with thumb_lock:
            thumb_busy.discard(mp4)


# ---------- HTTP ----------
class Handler(BaseHTTPRequestHandler):
    server_version = "RingLocal/1.0"

    def log_message(self, fmt, *args):
        pass

    def send_json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status, msg):
        self.send_json({"error": msg}, status)

    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            raise ValueError("body too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def send_file(self, path, ctype, download_name=None, cache=False):
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(int(m.group(2)), size - 1)
                else:
                    start = max(0, size - int(m.group(2)))
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                status = 206
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download_name:
            self.send_header("Content-Disposition",
                             f"attachment; filename*=UTF-8''{quote(download_name)}")
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(256 * 1024, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlparse(self.path)
        p = url.path
        if p in ("/", "/index.html"):
            return self.send_file(STATIC / "index.html", "text/html; charset=utf-8")
        if p == "/api/clips":
            clips, recording, cam_ids = scan()
            names = read_cameras()
            cams = {c: names.get(c, "") for c in sorted(cam_ids | set(names))}
            return self.send_json({"clips": clips, "recording": sorted(recording), "cameras": cams})
        if p == "/api/settings":
            s = read_settings()
            clips, _, cam_ids = scan()
            names = read_cameras()
            return self.send_json({
                "retention_days": s["RETENTION_DAYS"],
                "clip_seconds": s["CLIP_SECONDS"],
                "cameras": {c: names.get(c, "") for c in sorted(cam_ids | set(names))},
                "storage_bytes": sum(c["size"] for c in clips),
                "clip_count": len(clips),
                "oldest": min((c["mtime"] for c in clips), default=None),
            })
        if p.startswith("/media/"):
            f = safe_path(p[len("/media/"):], ".mp4")
            if not f or not f.is_file():
                return self.send_error_json(404, "clip not found")
            dl = None
            if "download=1" in (url.query or ""):
                names = read_cameras()
                cam = f.parent.parent.name
                dl = f"{names.get(cam) or cam} {f.parent.name} {f.stem}.mp4"
            return self.send_file(f, "video/mp4", download_name=dl)
        if p.startswith("/thumb/"):
            f = safe_path(p[len("/thumb/"):], ".mp4")
            if not f or not f.is_file():
                return self.send_error_json(404, "clip not found")
            jpg = make_thumb(f)
            if not jpg:
                return self.send_error_json(404, "no thumbnail")
            return self.send_file(jpg, "image/jpeg", cache=True)
        self.send_error_json(404, "not found")

    def do_POST(self):
        p = urlparse(self.path).path
        try:
            body = self.read_json()
        except ValueError:
            return self.send_error_json(400, "invalid JSON")
        if p == "/api/settings":
            s = read_settings()
            for key, field in (("RETENTION_DAYS", "retention_days"), ("CLIP_SECONDS", "clip_seconds")):
                if field in body:
                    try:
                        v = int(body[field])
                    except (TypeError, ValueError):
                        return self.send_error_json(400, f"{field} must be a whole number")
                    lo, hi = LIMITS[key]
                    if not lo <= v <= hi:
                        return self.send_error_json(400, f"{field} must be between {lo} and {hi}")
                    s[key] = v
            write_settings(s)
            if isinstance(body.get("cameras"), dict):
                cams = read_cameras()
                for cid, name in body["cameras"].items():
                    if CAM_RE.match(str(cid)):
                        name = str(name).strip()[:40]
                        if name:
                            cams[cid] = name
                        else:
                            cams.pop(cid, None)
                write_cameras(cams)
            return self.send_json({"ok": True})
        if p == "/api/delete":
            f = safe_path(str(body.get("path", "")), ".mp4")
            if not f or not f.is_file():
                return self.send_error_json(404, "clip not found")
            f.unlink()
            f.with_suffix(".jpg").unlink(missing_ok=True)
            day = f.parent
            try:
                (day / ".DS_Store").unlink(missing_ok=True)
                day.rmdir()
            except OSError:
                pass
            return self.send_json({"ok": True})
        self.send_error_json(404, "not found")


if __name__ == "__main__":
    if not SETTINGS_FILE.exists():
        write_settings(read_settings())
    print(f"RingLocal viewer on http://localhost:{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
