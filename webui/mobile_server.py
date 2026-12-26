"""Mobile Studio gateway for H3-tela Studio.

The integrated desktop service binds only to detected private IPv4 interface
addresses (never a wildcard address), keeps the original H3-tela server on
127.0.0.1, and requires a bearer token. It exposes allowlisted status reads,
history-ID video playback, bounded uploads, and constrained T2V, I2V, and
reference-video job submission.
"""
from __future__ import annotations

import argparse
import http.client
import hmac
import hashlib
import http.cookies
import re
import ipaddress
import json
import math
import ntpath
import os
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PureWindowsPath
from urllib.parse import quote, urlencode, unquote, urlsplit

HERE = Path(__file__).resolve().parent
STATIC = HERE / "mobile"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/mobile/": ("index.html", "text/html; charset=utf-8"),
    "/mobile/index.html": ("index.html", "text/html; charset=utf-8"),
    "/mobile/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/mobile/ux-refine.js": ("ux-refine.js", "text/javascript; charset=utf-8"),
    "/mobile/style.css": ("style.css", "text/css; charset=utf-8"),
    "/mobile/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json; charset=utf-8"),
    "/mobile/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
    "/mobile/icon.svg": ("icon.svg", "image/svg+xml"),
}
MAX_UPLOAD_BYTES = 256 * 1024 * 1024
MOBILE_SIZES = {"640x1152", "1152x640", "640x640", "832x480", "480x832"}
def valid_mobile_size(value):
    if not isinstance(value, str):
        return False
    match = re.fullmatch(r"(\d{3,4})x(\d{3,4})", value)
    if not match:
        return False
    width, height = map(int, match.groups())
    return all(256 <= dimension <= 4096 and dimension % 32 == 0
               for dimension in (width, height))


UPLOAD_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".bmp",
    ".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v",
    ".wav", ".mp3", ".flac", ".m4a", ".ogg", ".aac",
}


def valid_upload_signature(ext, head):
    if ext == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in {".jpg", ".jpeg"}:
        return head.startswith(b"\xff\xd8\xff")
    if ext == ".webp":
        return len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if ext == ".bmp":
        return head.startswith(b"BM")
    if ext in {".mp4", ".mov", ".m4v", ".m4a"}:
        return len(head) >= 12 and head[4:8] == b"ftyp"
    if ext in {".webm", ".mkv"}:
        return head.startswith(b"\x1a\x45\xdf\xa3")
    if ext == ".avi":
        return len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"AVI "
    if ext == ".wav":
        return len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE"
    if ext == ".mp3":
        return head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xff and head[1] & 0xe0 == 0xe0)
    if ext == ".flac":
        return head.startswith(b"fLaC")
    if ext == ".ogg":
        return head.startswith(b"OggS")
    if ext == ".aac":
        return len(head) >= 2 and head[0] == 0xff and head[1] & 0xf6 == 0xf0
    return False


UPSTREAM_PATHS = {
    "status": "/api/status",
    "config": "/api/config",
    "inputs": "/api/inputs",
    "history": "/api/history",
    "trash": "/api/inputs/trash",
    "refmods": "/api/refmods",
}


def mobile_checkpoint_id(model):
    """Stable opaque ID for one exact checkpoint path; relative names can collide across model roots."""
    path = str(model.get("path") or "") if isinstance(model, dict) else ""
    if not path:
        return ""
    canonical = os.path.normcase(os.path.normpath(path)).casefold()
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


def mobile_source_label(source):
    path = PureWindowsPath(str(source or ""))
    return " · ".join(part for part in (path.drive, path.name) if part)


def mobile_checkpoint_source_label(model):
    source = model.get("source") if isinstance(model, dict) else ""
    return mobile_source_label(source)


def mobile_checkpoint_matches_mode(mode, model, remake=False):
    """Mirror the desktop tab's checkpoint-family restrictions."""
    if not isinstance(model, dict):
        return False
    # Config display names may differ from the actual checkpoint filename.
    # Check every server-derived identifier, never a client-supplied path.
    identity = " ".join(str(model.get(key) or "") for key in ("name", "rel", "path"))
    if mode in ("t2v", "fl"):
        return bool(re.search(r"fl2va_pruned_int8", identity, re.I))
    if mode == "ref":
        return bool(re.search(r"ref2va_pruned_int8", identity, re.I)
                    or (remake and re.search(r"viggle.*remake|remake", identity, re.I)))
    return False

def mobile_job_is_active(status, job_id):
    current = status.get("current") or {}
    queued = status.get("queue") or []
    return (isinstance(current, dict) and current.get("id") == job_id) or any(
        isinstance(item, dict) and item.get("id") == job_id for item in queued
    )


def resolve_image_asset(inputs, asset_id):
    if not isinstance(asset_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", asset_id):
        return None
    matches = [
        item.get("path") for item in (inputs.get("items") or [])
        if isinstance(item, dict) and item.get("kind") == "image"
        and ntpath.basename(str(item.get("path") or "")) == asset_id
        and item.get("path") and Path(item["path"]).is_file()
    ]
    return matches[0] if len(matches) == 1 else None


def resolve_video_asset(inputs, asset_id):
    if not isinstance(asset_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", asset_id):
        return None
    matches = [
        item.get("path") for item in (inputs.get("items") or [])
        if isinstance(item, dict) and item.get("kind") == "video"
        and ntpath.basename(str(item.get("path") or "")) == asset_id
        and item.get("path") and Path(item["path"]).is_file()
    ]
    return matches[0] if len(matches) == 1 else None


def resolve_audio_asset(inputs, asset_id):
    if not isinstance(asset_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", asset_id):
        return None
    matches = [
        item.get("path") for item in (inputs.get("items") or [])
        if isinstance(item, dict) and item.get("kind") == "audio"
        and ntpath.basename(str(item.get("path") or "")) == asset_id
        and item.get("path") and Path(item["path"]).is_file()
    ]
    return matches[0] if len(matches) == 1 else None


def resolve_mask_asset(inputs, asset_id):
    if not isinstance(asset_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", asset_id):
        return None
    matches = [
        item.get("path") for item in (inputs.get("items") or [])
        if isinstance(item, dict) and item.get("kind") in ("image", "video")
        and ntpath.basename(str(item.get("path") or "")) == asset_id
        and item.get("path") and Path(item["path"]).is_file()
    ]
    return matches[0] if len(matches) == 1 else None


def resolve_asset_ids(inputs, asset_ids, resolver, maximum, label):
    if not isinstance(asset_ids, list) or len(asset_ids) > maximum:
        raise ValueError(f"{label}最多选择 {maximum} 个")
    if any(not isinstance(item, str) for item in asset_ids) or len(set(asset_ids)) != len(asset_ids):
        raise ValueError(f"{label}编号无效或重复")
    resolved = []
    for asset_id in asset_ids:
        path = resolver(inputs, asset_id)
        if not path:
            raise ValueError(f"{label}素材不存在或编号不唯一，请刷新素材列表")
        resolved.append(path)
    return resolved


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def primitive_map(value):
    if not isinstance(value, dict):
        return {}
    return {str(k): v for k, v in value.items()
            if isinstance(v, (str, int, float, bool)) or v is None}


def mobile_error_summary(value):
    """Return a short failure hint without leaking local filesystem paths."""
    if not isinstance(value, str):
        return ""
    summary = " ".join(value.replace("\r", " ").replace("\n", " ").split())
    summary = re.sub(r"(?i)(?:[A-Z]:\\|\\\\)[^\s\"']+", "[本机路径]", summary)
    summary = re.sub(r"(?<![:\w])/(?:[^/\s\"']+/)*[^/\s\"']+", "[本机路径]", summary)
    return summary[:240]

def upstream_headers(server, headers=None):
    """Pass the desktop UI's local auth cookie to the loopback-only upstream API."""
    result = dict(headers or {})
    token = str(getattr(server, "upstream_auth", "") or "")
    if token:
        result["Cookie"] = "h3tela_auth=" + token
    return result


class MobileHandler(BaseHTTPRequestHandler):
    server_version = "H3TelaMobile/0.1"

    def log_message(self, _fmt, *_args):
        # Do not log headers or request data; keep the mobile token out of logs.
        return

    def send_bytes(self, data, content_type, status=200, extra_headers=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
                         "style-src 'self'; script-src 'self'; object-src 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'")
        for name, value in extra_headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, value, status=200, extra_headers=()):
        self.send_bytes(json_bytes(value), "application/json; charset=utf-8",
                        status, extra_headers)

    def authorized(self):
        expected = self.server.mobile_token
        supplied = self.headers.get("Authorization", "")
        if supplied.startswith("Bearer ") and hmac.compare_digest(
                supplied[7:].encode("utf-8"), expected.encode("utf-8")):
            return True
        cookie = http.cookies.SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
            morsel = cookie.get("MOBILE_STUDIO_SESSION")
            return bool(morsel and hmac.compare_digest(
                morsel.value.encode("utf-8"), expected.encode("utf-8")))
        except (http.cookies.CookieError, AttributeError):
            return False

    def stream_history_video(self, history_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", history_id):
            return self.send_json({"ok": False, "error": "历史记录编号无效"}, 400)
        history = self.upstream_json("history")
        item = next((x for x in (history.get("items") or [])
                     if isinstance(x, dict) and str(x.get("id", "")) == history_id), None)
        if not item or item.get("status") != "done":
            return self.send_json({"ok": False, "error": "找不到已完成的视频"}, 404)
        output = str(item.get("out") or "")
        suffix = Path(output).suffix.lower()
        if suffix not in {".mp4", ".webm", ".mov", ".mkv"}:
            return self.send_json({"ok": False, "error": "该历史记录没有可预览的视频"}, 404)

        # The only path accepted here comes from a matching history record.
        # The original server's /file endpoint independently applies safe_file()
        # and only serves files below its INPUTS / OUTPUTS / CACHE directories.
        query = urlencode({"path": output})
        url = self.server.upstream + "/file?" + query
        headers = {"Accept": "video/*,application/octet-stream"}
        byte_range = self.headers.get("Range")
        if byte_range and re.fullmatch(r"bytes=\d*-\d*", byte_range):
            headers["Range"] = byte_range
        request = urllib.request.Request(url, headers=upstream_headers(self.server, headers))
        try:
            response = urllib.request.urlopen(request, timeout=20)
        except urllib.error.HTTPError as exc:
            return self.send_json({"ok": False, "error": "视频文件不可读取"}, 404 if exc.code == 404 else 502)
        except (OSError, urllib.error.URLError, TimeoutError):
            return self.send_json({"ok": False, "error": "视频预览暂时不可用"}, 502)

        with response:
            code = response.getcode()
            self.send_response(code)
            self.send_header("Content-Type", response.headers.get("Content-Type", "video/mp4"))
            for header in ("Content-Length", "Content-Range", "Accept-Ranges"):
                value = response.headers.get(header)
                if value:
                    self.send_header(header, value)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            try:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                pass

    def stream_asset_media(self, asset_id):
        """Stream one exact indexed image/video/audio input, forwarding byte ranges for browser media controls."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", asset_id):
            return self.send_json({"ok": False, "error": "素材编号无效"}, 400)
        inputs = self.upstream_json("inputs")
        matches = [item for item in (inputs.get("items") or [])
                   if isinstance(item, dict) and item.get("kind") in ("image", "video", "audio")
                   and ntpath.basename(str(item.get("path") or "")) == asset_id
                   and item.get("path") and Path(item["path"]).is_file()]
        if len(matches) != 1:
            return self.send_json({"ok": False, "error": "素材不存在或编号不唯一"}, 404)
        path = str(matches[0]["path"])
        request = urllib.request.Request(self.server.upstream + "/file?" + urlencode({"path": path}),
                                         headers=upstream_headers(self.server, {"Accept": "image/*,video/*,audio/*,application/octet-stream"}))
        byte_range = self.headers.get("Range")
        if byte_range and re.fullmatch(r"bytes=\d*-\d*", byte_range):
            request.add_header("Range", byte_range)
        try:
            response = urllib.request.urlopen(request, timeout=25)
        except urllib.error.HTTPError as exc:
            return self.send_json({"ok": False, "error": "素材文件不可读取"}, 404 if exc.code == 404 else 502)
        except (OSError, urllib.error.URLError, TimeoutError):
            return self.send_json({"ok": False, "error": "素材预览暂时不可用"}, 502)
        with response:
            code = response.getcode()
            self.send_response(code)
            self.send_header("Content-Type", response.headers.get("Content-Type", "application/octet-stream"))
            for header in ("Content-Length", "Content-Range", "Accept-Ranges"):
                value = response.headers.get(header)
                if value:
                    self.send_header(header, value)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            try:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                pass

    def mobile_trash_action(self, action):
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            return self.send_json({"ok": False, "error": "请求必须使用 application/json"}, 415)
        try:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0 or length > 4096:
                return self.send_json({"ok": False, "error": "请求体大小无效"}, 400)
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeError, json.JSONDecodeError):
            return self.send_json({"ok": False, "error": "请求 JSON 格式无效"}, 400)
        asset_id = body.get("asset_id") if isinstance(body, dict) else None
        if not isinstance(asset_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", asset_id):
            return self.send_json({"ok": False, "error": "素材编号无效"}, 400)
        try:
            trash = self.upstream_json("trash")
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
            return self.send_json({"ok": False, "error": "无法读取回收站"}, 502)
        matches = [item for item in (trash.get("items") or []) if isinstance(item, dict)
                   and ntpath.basename(str(item.get("path") or "")) == asset_id
                   and item.get("path") and Path(item["path"]).is_file()]
        if len(matches) != 1:
            return self.send_json({"ok": False, "error": "回收站素材不存在或编号不唯一"}, 404)
        upstream = urlsplit(self.server.upstream)
        endpoint = "/api/inputs/restore" if action == "restore" else "/api/inputs/purge"
        connection = http.client.HTTPConnection("127.0.0.1", upstream.port, timeout=20)
        try:
            payload = json.dumps({"paths": [asset_id]}).encode("utf-8")
            connection.request("POST", endpoint, body=payload,
                               headers=upstream_headers(self.server, {"Content-Type": "application/json", "Content-Length": str(len(payload))}))
            response = connection.getresponse()
            raw = response.read(64 * 1024 + 1)
            if len(raw) > 64 * 1024:
                return self.send_json({"ok": False, "error": "小肥猴响应过大"}, 502)
            result = json.loads(raw.decode("utf-8"))
            expected = "restored" if action == "restore" else "deleted"
            if response.status >= 400 or not isinstance(result, dict) or int(result.get(expected, 0)) != 1:
                return self.send_json({"ok": False, "error": "恢复素材失败" if action == "restore" else "永久删除失败"}, 502)
            return self.send_json({"ok": True, expected: 1})
        except (OSError, http.client.HTTPException, ValueError, json.JSONDecodeError):
            return self.send_json({"ok": False, "error": "回收站操作失败，请检查小肥猴后台"}, 502)
        finally:
            connection.close()

    def mobile_trash_empty(self):
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            return self.send_json({"ok": False, "error": "请求必须使用 application/json"}, 415)
        try:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0 or length > 4096:
                return self.send_json({"ok": False, "error": "请求体大小无效"}, 400)
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeError, json.JSONDecodeError):
            return self.send_json({"ok": False, "error": "请求 JSON 格式无效"}, 400)
        if not isinstance(body, dict) or body:
            return self.send_json({"ok": False, "error": "请求参数无效"}, 400)
        try:
            trash = self.upstream_json("trash")
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
            return self.send_json({"ok": False, "error": "无法读取回收站"}, 502)
        asset_ids = []
        for item in (trash.get("items") or []):
            if not isinstance(item, dict):
                continue
            path = item.get("path")
            asset_id = ntpath.basename(str(path or ""))
            if (path and re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", asset_id)
                    and Path(path).is_file()):
                asset_ids.append(asset_id)
        if not asset_ids:
            return self.send_json({"ok": True, "deleted": 0})
        upstream = urlsplit(self.server.upstream)
        connection = http.client.HTTPConnection("127.0.0.1", upstream.port, timeout=30)
        deleted = 0
        try:
            for offset in range(0, len(asset_ids), 50):
                batch = asset_ids[offset:offset + 50]
                payload = json.dumps({"paths": batch}).encode("utf-8")
                connection.request("POST", "/api/inputs/purge", body=payload,
                                   headers=upstream_headers(self.server, {"Content-Type": "application/json", "Content-Length": str(len(payload))}))
                response = connection.getresponse()
                raw = response.read(64 * 1024 + 1)
                if len(raw) > 64 * 1024:
                    return self.send_json({"ok": False, "deleted": deleted, "error": "小肥猴响应过大"}, 502)
                result = json.loads(raw.decode("utf-8"))
                batch_deleted = int(result.get("deleted", 0)) if isinstance(result, dict) else 0
                if response.status >= 400 or batch_deleted != len(batch):
                    return self.send_json({"ok": False, "deleted": deleted + batch_deleted,
                                           "error": "部分素材未能永久删除，请刷新回收站后重试"}, 502)
                deleted += batch_deleted
            return self.send_json({"ok": True, "deleted": deleted})
        except (OSError, http.client.HTTPException, ValueError, json.JSONDecodeError):
            return self.send_json({"ok": False, "deleted": deleted, "error": "清空回收站失败，请检查小肥猴后台"}, 502)
        finally:
            connection.close()

    def stream_asset_poster(self, asset_id):
        """Serve only the cached poster belonging to one exact indexed image/video asset."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", asset_id):
            return self.send_json({"ok": False, "error": "素材编号无效"}, 400)
        inputs = self.upstream_json("inputs")
        matches = [
            item for item in (inputs.get("items") or [])
            if isinstance(item, dict) and item.get("kind") in ("image", "video")
            and ntpath.basename(str(item.get("path") or "")) == asset_id
            and item.get("path") and Path(item["path"]).is_file()
        ]
        if len(matches) != 1:
            return self.send_json({"ok": False, "error": "素材不存在或编号不唯一"}, 404)
        item = matches[0]
        poster = str(item.get("poster") or "")
        if not poster and item.get("kind") == "image":
            poster = str(item.get("path") or "")
        if not poster or not Path(poster).is_file() or Path(poster).suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            return self.send_json({"ok": False, "error": "该素材没有可用预览图"}, 404)
        # The upstream /file handler re-validates that this exact indexed poster
        # resides in an allowed INPUTS / OUTPUTS / CACHE directory.
        request = urllib.request.Request(
            self.server.upstream + "/file?" + urlencode({"path": poster}),
            headers=upstream_headers(self.server, {"Accept": "image/jpeg,image/png,image/webp"}))
        try:
            response = urllib.request.urlopen(request, timeout=20)
        except (OSError, urllib.error.URLError, TimeoutError):
            return self.send_json({"ok": False, "error": "素材预览暂时不可用"}, 502)
        with response:
            if response.getcode() != 200:
                return self.send_json({"ok": False, "error": "素材预览暂时不可用"}, 502)
            self.send_response(200)
            content_type = response.headers.get("Content-Type", "image/jpeg")
            if not content_type.startswith("image/"):
                content_type = "image/jpeg"
            self.send_header("Content-Type", content_type)
            length = response.headers.get("Content-Length")
            if length and length.isdigit():
                self.send_header("Content-Length", length)
            self.send_header("Cache-Control", "private, max-age=300")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            try:
                while True:
                    chunk = response.read(256 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                pass

    def upstream_json(self, key):
        url = self.server.upstream + UPSTREAM_PATHS[key]
        request = urllib.request.Request(url, headers=upstream_headers(self.server, {"Accept": "application/json"}))
        with urllib.request.urlopen(request, timeout=8) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            raise RuntimeError("小肥猴接口返回内容过大")
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict) or not data.get("ok", True):
            raise RuntimeError("小肥猴接口返回异常")
        return data

    def overview(self):
        status = self.upstream_json("status")
        config = self.upstream_json("config")
        inputs = self.upstream_json("inputs")
        history = self.upstream_json("history")

        tela = status.get("tela") or {}
        current = status.get("current") or {}
        queue = status.get("queue") or []
        checkpoints = config.get("checkpoints") or []
        loras = (config.get("loras") or []) + (config.get("loras_more") or [])

        try:
            refmod_data = self.upstream_json("refmods")
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
            refmod_data = {"refmods": []}
        model_refmods = [{"name": item.get("name"), "kb": item.get("kb")} for item in (refmod_data.get("refmods") or []) if isinstance(item, dict) and item.get("name")]

        return {
            "ok": True,
            "tela": {k: tela.get(k) for k in
                     ("state", "error", "health", "checkpoint", "uptime", "caps")},
            "gpu": primitive_map(status.get("gpu")),
            "system": primitive_map(status.get("sys")),
            "current": {k: current.get(k) for k in
                        ("id", "status", "stage", "elapsed", "render_elapsed",
                         "steps", "windowed", "prompt", "size", "frames")},
            "queue": [
                {k: item.get(k) for k in
                 ("id", "status", "stage", "elapsed", "steps", "size", "frames", "prompt")}
                for item in queue if isinstance(item, dict)
            ],
            "models": {
                "checkpoints": [
                    {**{k: item.get(k) for k in ("name", "rel", "gb", "bad")}, "source_label": mobile_checkpoint_source_label(item)}
                    for item in checkpoints if isinstance(item, dict)
                ],
                "loras": [
                    {**{k: item.get(k) for k in ("name", "file", "mb")}, "file_label": Path(str(item.get("file") or "")).name, "source_label": mobile_source_label(item.get("source"))}
                    for item in (config.get("loras") or []) if isinstance(item, dict)
                ],
                "loras_more": [
                    {**{k: item.get(k) for k in ("name", "file", "mb")}, "file_label": Path(str(item.get("file") or "")).name, "source_label": mobile_source_label(item.get("source"))}
                    for item in (config.get("loras_more") or []) if isinstance(item, dict)
                ],
                "controlnets": [{**{k: item.get(k) for k in ("name", "file", "mb")}, "file_label": Path(str(item.get("file") or "")).name, "source_label": mobile_source_label(item.get("source"))} for item in (config.get("controlnets") or []) if isinstance(item, dict)],
                "latent_upscalers": [{**{k: item.get(k) for k in ("name", "file", "mb")}, "file_label": Path(str(item.get("file") or "")).name, "source_label": mobile_source_label(item.get("source"))} for item in (config.get("latent_upscalers") or []) if isinstance(item, dict)],
                "dials": [{**{k: item.get(k) for k in ("name", "file", "mb")}, "file_label": Path(str(item.get("file") or "")).name, "source_label": mobile_source_label(item.get("source"))} for item in (config.get("dials") or []) if isinstance(item, dict)],
                "upscalers": config.get("upscalers") or {},
                "refmods": model_refmods,
            },
            "inputs": [
                {**{k: item.get(k) for k in ("name", "kind", "created")},
                 "asset_id": ntpath.basename(str(item.get("path") or "")),
                 "duration": (item.get("meta") or {}).get("duration"),
                 "size": (item.get("meta") or {}).get("size")}
                for item in (inputs.get("items") or [])
                if isinstance(item, dict) and item.get("path")
                and re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", ntpath.basename(str(item.get("path") or "")))
            ],
            "history": [
                {**{k: item.get(k) for k in
                    ("id", "tab", "status", "created_at", "finished_at", "star")},
                 "output_name": ntpath.basename(str(item.get("out") or "")),
                 "error": mobile_error_summary(item.get("error")),
                 "has_video": PureWindowsPath(str(item.get("out") or "")).suffix.lower()
                             in {".mp4", ".webm", ".mov", ".mkv"}}
                for item in (history.get("items") or []) if isinstance(item, dict)
            ],
        }

    def submit_text_video(self):
        if self.headers.get("Transfer-Encoding"):
            return self.send_json({"ok": False, "error": "不支持分块请求"}, 411)
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0 or length > 64 * 1024:
            return self.send_json({"ok": False, "error": "请求体大小无效"}, 413 if length > 64 * 1024 else 400)
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            return self.send_json({"ok": False, "error": "请求必须使用 application/json"}, 415)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeError, ValueError):
            return self.send_json({"ok": False, "error": "请求 JSON 格式无效"}, 400)
        if not isinstance(body, dict) or set(body) - {"prompt", "model_id", "seconds", "size", "steps", "seed", "mode", "first_frame_id", "last_frame_id", "lora_id", "lora_strength", "loras", "reference_video_id", "clip_start", "clip_end", "person_image_id", "person_image_ids", "additional_video_ids", "video_options", "audio_reference_ids", "audio_mode", "audio_window", "expand_prompt", "inpaint", "controlnet", "latent", "ups", "dials", "refmods", "sampler", "cfg", "prompt_neg", "window_frames", "reference_image_size", "person_prompt_only_ids", "looks", "autofix", "blur", "shift_video", "shift_audio", "preset"}:
            return self.send_json({"ok": False, "error": "请求包含不支持的字段"}, 400)

        prompt = body.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8000:
            return self.send_json({"ok": False, "error": "提示词不能为空，且不能超过 8000 个字符"}, 400)
        mode = body.get("mode", "t2v")
        if mode not in ("t2v", "fl", "ref"):
            return self.send_json({"ok": False, "error": "不支持的生成模式"}, 400)
        preset = body.get("preset", "default")
        if preset not in ("default", "remake") or (preset == "remake" and mode != "ref"):
            return self.send_json({"ok": False, "error": "生成预设无效；Viggle Remake 只适用于参考视频模式"}, 400)
        remake_preset = preset == "remake"
        expand_prompt = body.get("expand_prompt", True)
        if not isinstance(expand_prompt, bool):
            return self.send_json({"ok": False, "error": "自动扩写开关必须是布尔值"}, 400)
        if mode != "ref" and "expand_prompt" in body:
            return self.send_json({"ok": False, "error": "自动扩写只适用于参考视频模式"}, 400)
        inpaint_spec = body.get("inpaint")
        controlnet_spec = body.get("controlnet")
        autofix = body.get("autofix", False)
        blur = body.get("blur")
        if not isinstance(autofix, bool):
            return self.send_json({"ok": False, "error": "自动修脸开关必须是布尔值"}, 400)
        if blur is not None and blur not in ("auto", "1", "2", "3", "4", "5"):
            return self.send_json({"ok": False, "error": "人脸模糊等级无效"}, 400)
        if (autofix or blur is not None) and mode != "ref":
            return self.send_json({"ok": False, "error": "自动修脸和人脸模糊只适用于参考视频模式"}, 400)
        if (autofix or blur is not None) and inpaint_spec is not None:
            return self.send_json({"ok": False, "error": "自动修脸和人脸模糊不能与局部重绘同时使用"}, 400)
        latent_spec = body.get("latent")
        ups_spec = body.get("ups")
        dial_specs = body.get("dials")
        refmod_specs = body.get("refmods")
        audio_window_spec = body.get("audio_window")
        if inpaint_spec is not None and mode != "ref":
            return self.send_json({"ok": False, "error": "移动端局部重绘目前只支持参考视频模式"}, 400)
        if inpaint_spec is not None and not isinstance(inpaint_spec, dict):
            return self.send_json({"ok": False, "error": "局部重绘参数格式无效"}, 400)
        if controlnet_spec is not None and not isinstance(controlnet_spec, dict):
            return self.send_json({"ok": False, "error": "ControlNet 参数格式无效"}, 400)
        if latent_spec is not None and not isinstance(latent_spec, dict):
            return self.send_json({"ok": False, "error": "latent 二采参数格式无效"}, 400)
        if ups_spec is not None and not isinstance(ups_spec, dict):
            return self.send_json({"ok": False, "error": "像素超分参数格式无效"}, 400)
        if dial_specs is not None and not isinstance(dial_specs, list):
            return self.send_json({"ok": False, "error": "Dial 列表格式无效"}, 400)
        if refmod_specs is not None and not isinstance(refmod_specs, list):
            return self.send_json({"ok": False, "error": "RefMod 列表格式无效"}, 400)
        if audio_window_spec is not None and not isinstance(audio_window_spec, dict):
            return self.send_json({"ok": False, "error": "原片声音锁定区间格式无效"}, 400)
        model_id = body.get("model_id")
        if not isinstance(model_id, str) or not model_id or len(model_id) > 240:
            return self.send_json({"ok": False, "error": "请选择主模型"}, 400)
        seconds = body.get("seconds")
        max_seconds = 60
        if (isinstance(seconds, bool) or not isinstance(seconds, (int, float))
                or not math.isfinite(seconds) or not 1 <= seconds <= max_seconds):
            return self.send_json({"ok": False, "error": f"时长必须在 1 到 {max_seconds} 秒之间"}, 400)
        size = body.get("size")
        if not valid_mobile_size(size):
            return self.send_json({"ok": False, "error": "分辨率宽高必须为 256 到 4096 之间、且为 32 的倍数"}, 400)
        steps = body.get("steps", 6)
        if isinstance(steps, bool) or not isinstance(steps, int) or not 1 <= steps <= 25:
            return self.send_json({"ok": False, "error": "采样步数必须为 1 到 25 的整数"}, 400)
        seed = body.get("seed", -1)
        if isinstance(seed, bool) or not isinstance(seed, int) or not -1 <= seed <= 2147483647:
            return self.send_json({"ok": False, "error": "种子必须为 -1（随机）或 0 到 2147483647"}, 400)
        lora_id = body.get("lora_id", "")
        if not isinstance(lora_id, str) or len(lora_id) > 240:
            return self.send_json({"ok": False, "error": "LoRA 标识无效"}, 400)
        lora_strength = body.get("lora_strength", 1.0)
        if (isinstance(lora_strength, bool) or not isinstance(lora_strength, (int, float))
                or not math.isfinite(lora_strength) or not 0 <= lora_strength <= 2):
            return self.send_json({"ok": False, "error": "LoRA 强度必须在 0 到 2 之间"}, 400)

        try:
            config = self.upstream_json("config")
            status = self.upstream_json("status")
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
            return self.send_json({"ok": False, "error": "无法读取小肥猴模型或引擎状态"}, 502)
        model = next((x for x in (config.get("checkpoints") or [])
                      if isinstance(x, dict) and mobile_checkpoint_id(x) == model_id), None)
        if not model or model.get("bad") or not model.get("path") or not Path(model["path"]).is_file():
            return self.send_json({"ok": False, "error": "所选主模型不存在或无法读取，请刷新模型列表"}, 400)
        if not mobile_checkpoint_matches_mode(mode, model, remake=remake_preset):
            required = "ref2va_pruned_int8" if mode == "ref" else "fl2va_pruned_int8"
            mode_label = "参考视频" if mode == "ref" else ("首尾帧" if mode == "fl" else "文生视频")
            return self.send_json({"ok": False, "error": f"{mode_label}模式需要 {required} 系列主模型，请在模型列表中选择对应模型"}, 400)
        tela = status.get("tela") or {}
        # Match the desktop queue: a job may be accepted while Tela is stopped.
        # The desktop worker starts Tela and loads the selected profile when it
        # begins processing the queued job.
        if remake_preset and not tela.get("new"):
            return self.send_json({"ok": False, "error": "Viggle Remake 需要新版 Tela 引擎（0.5 及以上）"}, 400)
        if (autofix or blur is not None) and not tela.get("new"):
            return self.send_json({"ok": False, "error": "当前 Tela 引擎版本不支持自动修脸或人脸模糊"}, 400)

        # H3 requires frame counts in the 17k+5 sequence. Match the desktop UI's
        # 24 fps rounding and trim the finished clip back to the requested seconds.
        target = seconds * 24
        frames = next((17 * (k + 1) + 5 for k in range(85)
                       if 17 * (k + 1) + 5 >= target - 0.5), 1450)
        profile_loras = []
        selected_loras = []
        candidates = (config.get("loras") or []) + (config.get("loras_more") or [])
        lora_specs = body.get("loras")
        if lora_specs is not None:
            if lora_id or not isinstance(lora_specs, list) or len(lora_specs) > 8:
                return self.send_json({"ok": False, "error": "LoRA 列表无效，最多可选择 8 个"}, 400)
            seen_loras = set()
            for spec in lora_specs:
                if not isinstance(spec, dict) or set(spec) - {"id", "strength"}:
                    return self.send_json({"ok": False, "error": "LoRA 条目格式无效"}, 400)
                item_id = spec.get("id")
                strength = spec.get("strength", 1.0)
                if (not isinstance(item_id, str) or not item_id or len(item_id) > 240
                        or item_id in seen_loras or isinstance(strength, bool)
                        or not isinstance(strength, (int, float)) or not math.isfinite(strength)
                        or not 0 <= strength <= 2):
                    return self.send_json({"ok": False, "error": "LoRA 编号重复或强度不在 0 到 2 之间"}, 400)
                selected = next((item for item in candidates
                                 if isinstance(item, dict) and item.get("file") == item_id), None)
                if not selected:
                    return self.send_json({"ok": False, "error": "所选 LoRA 不存在，请刷新模型列表"}, 400)
                seen_loras.add(item_id)
                selected_loras.append(selected)
                lora_item = {"file": selected["file"], "strength": round(float(strength), 2)}
                if re.search(r"int4|w4a8|w4a4|nvfp4", str(model.get("name") or ""), re.I):
                    lora_item["mode"] = "branch"
                profile_loras.append(lora_item)
        elif lora_id:
            selected_lora = next((item for item in candidates
                                  if isinstance(item, dict) and item.get("file") == lora_id), None)
            if not selected_lora:
                return self.send_json({"ok": False, "error": "所选 LoRA 不存在，请刷新模型列表"}, 400)
            selected_loras.append(selected_lora)
            lora_item = {"file": selected_lora["file"], "strength": round(float(lora_strength), 2)}
            if re.search(r"int4|w4a8|w4a4|nvfp4", str(model.get("name") or ""), re.I):
                lora_item["mode"] = "branch"
            profile_loras.append(lora_item)

        request_data = {"prompt": prompt.strip(), "size": size,
                        "frames": frames, "seed": seed, "steps": steps}
        shift_video = body.get("shift_video")
        shift_audio = body.get("shift_audio")
        if shift_video is not None or shift_audio is not None:
            tela_info = status.get("tela") or {}
            if not tela_info.get("new"):
                return self.send_json({"ok": False, "error": "当前 Tela 引擎版本不支持 SigmaShift"}, 400)
            for label, value in (("视频", shift_video), ("音频", shift_audio)):
                if value is not None and (
                    isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or not 0.1 <= value <= 100
                ):
                    return self.send_json({"ok": False, "error": f"{label} Sigma 偏移必须在 0.1 到 100 之间"}, 400)
            video_value = 12.0 if shift_video is None else float(shift_video)
            audio_value = 3.0 if shift_audio is None else float(shift_audio)
            request_data["options"] = [f"shift={video_value:g}/{audio_value:g}"]
        sampler = body.get("sampler", "")
        allowed_samplers = {"euler", "lcm", "piflow", "euler_ancestral", "res_2s",
                            "res_multistep", "dpmpp_2m", "dpmpp_2m_sde",
                            "er_sde", "dpmpp_3m_sde"}
        if sampler:
            if not isinstance(sampler, str) or sampler not in allowed_samplers:
                return self.send_json({"ok": False, "error": "采样器不在允许列表中"}, 400)
            request_data["sampler"] = sampler
        cfg = body.get("cfg")
        if cfg is not None:
            if (isinstance(cfg, bool) or not isinstance(cfg, (int, float))
                    or not math.isfinite(cfg) or not 0 <= cfg <= 10):
                return self.send_json({"ok": False, "error": "CFG 必须在 0 到 10 之间"}, 400)
            request_data["cfg"] = round(float(cfg), 3)
        prompt_neg = body.get("prompt_neg", "")
        if not isinstance(prompt_neg, str) or len(prompt_neg) > 4000:
            return self.send_json({"ok": False, "error": "负面提示词不能超过 4000 个字符"}, 400)
        if prompt_neg.strip():
            request_data["prompt_neg"] = prompt_neg.strip()
        window_frames = body.get("window_frames")
        if window_frames is not None:
            if isinstance(window_frames, bool) or not isinstance(window_frames, int) or window_frames not in {141, 243, 362, 481}:
                return self.send_json({"ok": False, "error": "分窗口帧数不在允许列表中"}, 400)
            request_data["window_frames"] = window_frames
            request_data["window_overlap"] = 39
            if (bool((status.get("tela") or {}).get("new"))
                    and sampler in {"res_multistep", "dpmpp_2m", "dpmpp_2m_sde", "er_sde", "dpmpp_3m_sde"}):
                request_data["window_blend"] = "pin"
        payload_trim = None
        payload_cut = round(float(seconds), 3)
        mobile_looks = []
        if mode == "ref":
            video_id = body.get("reference_video_id")
            clip_start = body.get("clip_start")
            clip_end = body.get("clip_end")
            if (not isinstance(video_id, str) or not video_id or len(video_id) > 180
                    or isinstance(clip_start, bool) or not isinstance(clip_start, (int, float))
                    or isinstance(clip_end, bool) or not isinstance(clip_end, (int, float))
                    or not math.isfinite(clip_start) or not math.isfinite(clip_end)
                    or clip_start < 0 or clip_end <= clip_start or clip_end - clip_start < 1 or clip_end - clip_start > 60):
                return self.send_json({"ok": False, "error": "请选择参考视频，并设置有效的截取区间（1 到 60 秒）"}, 400)
            try:
                inputs = self.upstream_json("inputs")
            except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                return self.send_json({"ok": False, "error": "无法读取素材库"}, 502)
            video_path = resolve_video_asset(inputs, video_id)
            if not video_path:
                return self.send_json({"ok": False, "error": "参考视频不存在或编号不唯一，请刷新素材列表"}, 400)
            try:
                duration = float((next(x for x in inputs.get("items", [])
                                       if isinstance(x, dict) and x.get("kind") == "video"
                                       and ntpath.basename(str(x.get("path") or "")) == video_id).get("meta") or {}).get("duration") or 0)
            except (StopIteration, TypeError, ValueError):
                duration = 0
            if duration > 0 and clip_end > duration + 0.001:
                return self.send_json({"ok": False, "error": "截取结束时间超过参考视频长度"}, 400)
            clip_seconds = float(clip_end - clip_start)
            target = clip_seconds * 24
            frames = next((17 * (k + 1) + 5 for k in range(85)
                           if 17 * (k + 1) + 5 >= target - 0.5), 1450)
            request_data["frames"] = frames
            request_data["refs"] = []
            audio_mode = body.get("audio_mode", "generate")
            if audio_mode not in ("generate", "forced", "none"):
                return self.send_json({"ok": False, "error": "参考视频声音模式无效"}, 400)
            tela_caps = status.get("tela") or {}
            person_ids = body.get("person_image_ids")
            legacy_person_id = body.get("person_image_id", "")
            if person_ids is not None and legacy_person_id:
                return self.send_json({"ok": False, "error": "人物参考图不能同时使用单选和多选字段"}, 400)
            if person_ids is None:
                person_ids = [legacy_person_id] if legacy_person_id else []
            try:
                person_paths = resolve_asset_ids(inputs, person_ids, resolve_image_asset, 12, "人物参考图")
            except ValueError as exc:
                return self.send_json({"ok": False, "error": str(exc)}, 400)

            raw_looks = body.get("looks", [])
            if not isinstance(raw_looks, list) or len(raw_looks) not in (0, len(person_ids)) or len(raw_looks) > 12:
                return self.send_json({"ok": False, "error": "每张参考图都必须对应一个外观 / 环境描述项"}, 400)
            look_fields = {"who", "hair", "hairColor", "top", "bottom", "acc", "other",
                           "place", "time", "weather", "light", "mood", "envOther", "scene"}
            mobile_looks = []
            for index, item in enumerate(raw_looks):
                if item is None:
                    mobile_looks.append(None)
                    continue
                if not isinstance(item, dict) or set(item) - look_fields:
                    return self.send_json({"ok": False, "error": "参考图描述包含不支持的字段"}, 400)
                clean = {}
                for key, value in item.items():
                    if key == "scene":
                        if not isinstance(value, bool):
                            return self.send_json({"ok": False, "error": "场景图标记必须为布尔值"}, 400)
                        if index == 0 and value:
                            return self.send_json({"ok": False, "error": "第一张参考图固定作为人物图，不能标记为场景图"}, 400)
                        clean[key] = value
                    else:
                        if not isinstance(value, str) or len(value) > 80:
                            return self.send_json({"ok": False, "error": "参考图描述每项不能超过 80 个字符"}, 400)
                        clean[key] = re.sub(r"[<>\\r\\n（）()]+", " ", value).strip()
                mobile_looks.append(clean or None)

            additional_video_ids = body.get("additional_video_ids", [])
            if not isinstance(additional_video_ids, list) or len(additional_video_ids) > 3:
                return self.send_json({"ok": False, "error": "附加参考视频最多选择 3 段"}, 400)
            if additional_video_ids and not tela_caps.get("new"):
                return self.send_json({"ok": False, "error": "当前 Tela 引擎版本不支持附加参考视频，请升级引擎"}, 400)
            try:
                additional_video_paths = resolve_asset_ids(
                    inputs, additional_video_ids, resolve_video_asset, 3, "附加参考视频")
            except ValueError as exc:
                return self.send_json({"ok": False, "error": str(exc)}, 400)
            if video_path in additional_video_paths:
                return self.send_json({"ok": False, "error": "主参考视频不能重复作为附加参考视频"}, 400)

            video_options = body.get("video_options", [])
            if not isinstance(video_options, list) or len(video_options) > 4:
                return self.send_json({"ok": False, "error": "每个参考视频的独立参数列表无效"}, 400)
            valid_video_ids = {video_id, *additional_video_ids}
            video_suffixes = {}
            seen_video_options = set()
            window_count = math.ceil(frames / window_frames) if window_frames else 0
            for option in video_options:
                if not isinstance(option, dict) or set(option) - {"asset_id", "size", "windows"}:
                    return self.send_json({"ok": False, "error": "参考视频独立参数包含不支持的字段"}, 400)
                asset_id = option.get("asset_id")
                ref_size = option.get("size", "")
                windows = option.get("windows", "")
                if (not isinstance(asset_id, str) or asset_id not in valid_video_ids
                        or asset_id in seen_video_options
                        or ref_size not in ("", "0.5mp", "0.23mp")
                        or not isinstance(windows, str) or len(windows) > 80):
                    return self.send_json({"ok": False, "error": "参考视频参数无效或素材不属于本次任务"}, 400)
                suffix = ":" + ref_size if ref_size else ""
                if windows.strip():
                    if not window_frames or not re.fullmatch(r"\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*", windows.strip()):
                        return self.send_json({"ok": False, "error": "窗口范围格式无效，需先启用分窗口；示例：0、0-2、0,2"}, 400)
                    selected_windows = set()
                    try:
                        for part in windows.split(","):
                            bounds = [int(x) for x in part.split("-", 1)]
                            lo, hi = bounds[0], bounds[-1]
                            if hi < lo or hi >= window_count:
                                raise ValueError
                            selected_windows.update(range(lo, hi + 1))
                    except ValueError:
                        return self.send_json({"ok": False, "error": f"窗口范围超出本次任务的有效范围（0 到 {max(0, window_count - 1)}）"}, 400)
                    suffix += ":w" + windows.strip()
                if suffix:
                    video_suffixes[asset_id] = suffix
                seen_video_options.add(asset_id)

            audio_ids = body.get("audio_reference_ids", [])
            audio_max = 3 if tela_caps.get("multi_audio") else 1
            try:
                audio_paths = resolve_asset_ids(inputs, audio_ids, resolve_audio_asset,
                                                 audio_max, "音频参考")
            except ValueError as exc:
                return self.send_json({"ok": False, "error": str(exc)}, 400)

            image_size = body.get("reference_image_size", "")
            if image_size not in ("", "max"):
                return self.send_json({"ok": False, "error": "参考图片尺寸选项无效"}, 400)
            prompt_only_ids = body.get("person_prompt_only_ids", [])
            if (not isinstance(prompt_only_ids, list) or len(prompt_only_ids) > 12
                    or any(not isinstance(x, str) for x in prompt_only_ids)
                    or len(set(prompt_only_ids)) != len(prompt_only_ids)):
                return self.send_json({"ok": False, "error": "仅提示图片列表无效"}, 400)
            if not set(prompt_only_ids).issubset(set(person_ids)):
                return self.send_json({"ok": False, "error": "仅提示图片必须属于已选择的人物参考图"}, 400)
            if (image_size == "max" or prompt_only_ids) and not (tela_caps.get("caps") or {}).get("refsz"):
                return self.send_json({"ok": False, "error": "当前 Tela 引擎版本不支持参考图片尺寸和仅提示选项"}, 400)

            # Desktop ordering is Picture, Video, Audio normally. Viggle Remake
            # stably moves all videos ahead of pictures: the guide is its canvas.
            person_refs = []
            for asset_id, path in zip(person_ids, person_paths):
                suffix = ":max" if image_size == "max" else ""
                # The desktop composer deliberately omits :prompt for Remake.
                if asset_id in prompt_only_ids and not remake_preset:
                    suffix += ":prompt"
                person_refs.append(path + suffix)
            video_refs = [video_path + video_suffixes.get(video_id, "")]
            video_refs.extend(
                path + video_suffixes.get(asset_id, "")
                for asset_id, path in zip(additional_video_ids, additional_video_paths))
            if remake_preset:
                request_data["refs"].extend(video_refs)
                request_data["refs"].extend(person_refs)
            else:
                request_data["refs"].extend(person_refs)
                request_data["refs"].extend(video_refs)
            request_data["refs"].extend(audio_paths)
            if len(audio_paths) > 1 and audio_mode == "forced":
                audio_mode = "generate"
            if additional_video_paths and not audio_paths and audio_mode == "forced":
                audio_mode = "generate"
            request_data["audio"] = audio_mode
            payload_trim = {"path": video_path, "start": round(float(clip_start), 3),
                            "end": round(min(duration, float(clip_start) + frames / 24 + 0.05)
                                         if duration > 0 else float(clip_end), 3),
                            "need": round(frames / 24, 3)}
            payload_cut = round(clip_seconds, 3) if frames / 24 - clip_seconds > 0.02 else None
        if mode == "fl":
            first_id = body.get("first_frame_id")
            last_id = body.get("last_frame_id")
            if not isinstance(first_id, str) or not first_id or len(first_id) > 180:
                return self.send_json({"ok": False, "error": "首帧图必须从素材库中选择"}, 400)
            try:
                inputs = self.upstream_json("inputs")
            except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                return self.send_json({"ok": False, "error": "无法读取素材库"}, 502)
            first_path = resolve_image_asset(inputs, first_id)
            if not first_path:
                return self.send_json({"ok": False, "error": "首帧素材不存在或编号不唯一，请刷新素材列表"}, 400)
            request_data["first_frame"] = first_path
            if last_id:
                if not isinstance(last_id, str) or len(last_id) > 180:
                    return self.send_json({"ok": False, "error": "尾帧素材编号无效"}, 400)
                last_path = resolve_image_asset(inputs, last_id)
                if not last_path:
                    return self.send_json({"ok": False, "error": "尾帧素材不存在或编号不唯一，请刷新素材列表"}, 400)
                request_data["last_frame"] = last_path
        elif mode == "t2v" and (body.get("first_frame_id") or body.get("last_frame_id")):
            return self.send_json({"ok": False, "error": "文本转视频模式不能携带首尾帧素材"}, 400)

        if mode == "ref" and (body.get("first_frame_id") or body.get("last_frame_id")):
            return self.send_json({"ok": False, "error": "参考视频模式不能携带首尾帧素材"}, 400)
        if mode != "ref" and (body.get("reference_video_id") or body.get("clip_start") is not None or body.get("clip_end") is not None or body.get("person_image_id") or body.get("person_image_ids") or body.get("additional_video_ids") or body.get("audio_reference_ids") or body.get("audio_mode") is not None or "video_options" in body or body.get("reference_image_size") is not None or body.get("person_prompt_only_ids") is not None or body.get("looks") is not None or audio_window_spec is not None or "expand_prompt" in body or "looks" in body or "autofix" in body or "blur" in body):
            return self.send_json({"ok": False, "error": "该模式不能携带参考视频参数"}, 400)

        mobile_refmods = []
        if refmod_specs is not None:
            if mode != "ref":
                return self.send_json({"ok": False, "error": "RefMod 只适用于参考视频模式"}, 400)
            if not (status.get("tela") or {}).get("new"):
                return self.send_json({"ok": False, "error": "当前 Tela 引擎版本不支持 RefMod"}, 400)
            if len(refmod_specs) > 8:
                return self.send_json({"ok": False, "error": "最多选择 8 个 RefMod"}, 400)
            try:
                refmod_data = self.upstream_json("refmods")
            except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                return self.send_json({"ok": False, "error": "无法读取 RefMod 列表"}, 502)
            available_refmods = refmod_data.get("refmods") or []
            seen_refmods = set()
            for spec in refmod_specs:
                if not isinstance(spec, dict) or set(spec) - {"name", "strength", "copies"}:
                    return self.send_json({"ok": False, "error": "RefMod 条目格式无效"}, 400)
                name = spec.get("name")
                strength = spec.get("strength", 1.0)
                copies = spec.get("copies", 1)
                if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name)
                        or name in seen_refmods
                        or not any(isinstance(item, dict) and item.get("name") == name for item in available_refmods)
                        or isinstance(strength, bool) or not isinstance(strength, (int, float))
                        or not math.isfinite(strength) or not 0 <= strength <= 1
                        or isinstance(copies, bool) or not isinstance(copies, int) or not 1 <= copies <= 4):
                    return self.send_json({"ok": False, "error": "RefMod 不存在、重复，或强度 / 重复次数无效（重复次数为 1 到 4）"}, 400)
                seen_refmods.add(name)
                mobile_refmods.append({"name": name, "strength": round(float(strength), 3), "copies": copies})

        if remake_preset:
            if not (person_paths or mobile_refmods):
                return self.send_json({"ok": False, "error": "Viggle Remake 至少需要一张人物参考图或一个 RefMod"}, 400)
            if inpaint_spec is not None or latent_spec is not None:
                return self.send_json({"ok": False, "error": "Viggle Remake 不能与局部重绘或 latent 二采同时使用"}, 400)

        if audio_window_spec is not None:
            caps = (status.get("tela") or {}).get("caps") or {}
            if mode != "ref" or not caps.get("audio_win"):
                return self.send_json({"ok": False, "error": "当前模式或 Tela 引擎不支持原片声音区间锁定"}, 400)
            if set(audio_window_spec) - {"start", "end"}:
                return self.send_json({"ok": False, "error": "声音锁定区间包含不支持的字段"}, 400)
            if request_data.get("audio") != "forced":
                return self.send_json({"ok": False, "error": "只有沿用原片声音模式才能锁定声音区间；当前声音模式已自动切换"}, 400)
            if inpaint_spec is not None or latent_spec is not None:
                return self.send_json({"ok": False, "error": "原片声音区间锁定不能与局部重绘或 latent 二采同时使用"}, 400)
            audio_start = audio_window_spec.get("start", 0)
            audio_end = audio_window_spec.get("end", clip_seconds)
            if (isinstance(audio_start, bool) or not isinstance(audio_start, (int, float))
                    or isinstance(audio_end, bool) or not isinstance(audio_end, (int, float))
                    or not math.isfinite(audio_start) or not math.isfinite(audio_end)
                    or audio_start < 0 or audio_end <= audio_start or audio_end > clip_seconds + 0.001):
                return self.send_json({"ok": False, "error": "原片声音锁定区间必须在截取片段范围内，且结束时间晚于开始时间"}, 400)
            request_data["audio"] = f"forced:{float(audio_start):.2f}s-{min(float(audio_end), clip_seconds):.2f}s"

        mobile_inpaint = None
        mobile_extras = None
        if inpaint_spec is not None:
            tela_caps = (status.get("tela") or {}).get("caps") or {}
            if not tela_caps.get("new"):
                return self.send_json({"ok": False, "error": "当前 Tela 引擎版本不支持局部重绘"}, 400)
            if set(inpaint_spec) - {"mode", "mask_id", "denoise", "grow", "feather", "invert", "facefix"}:
                return self.send_json({"ok": False, "error": "局部重绘包含不支持的字段"}, 400)
            inp_mode = inpaint_spec.get("mode")
            if inp_mode not in ("face", "mask"):
                return self.send_json({"ok": False, "error": "局部重绘模式必须是自动找脸或上传遮罩"}, 400)
            denoise = inpaint_spec.get("denoise", 0.7)
            grow = inpaint_spec.get("grow", 8)
            feather = inpaint_spec.get("feather", 12)
            invert = inpaint_spec.get("invert", False)
            facefix = inpaint_spec.get("facefix", False)
            if (isinstance(denoise, bool) or not isinstance(denoise, (int, float))
                    or not math.isfinite(denoise) or not 0.3 <= denoise <= 1):
                return self.send_json({"ok": False, "error": "重画强度必须在 0.3 到 1 之间"}, 400)
            if (isinstance(grow, bool) or not isinstance(grow, int) or not 0 <= grow <= 256
                    or isinstance(feather, bool) or not isinstance(feather, int) or not 0 <= feather <= 256):
                return self.send_json({"ok": False, "error": "遮罩外扩和羽化必须是 0 到 256 的整数"}, 400)
            if not isinstance(invert, bool) or not isinstance(facefix, bool):
                return self.send_json({"ok": False, "error": "遮罩反转和 FaceFix 必须是布尔值"}, 400)
            mask_path = ""
            if inp_mode == "mask":
                mask_id = inpaint_spec.get("mask_id")
                try:
                    mask_inputs = self.upstream_json("inputs")
                except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                    return self.send_json({"ok": False, "error": "无法读取遮罩素材库"}, 502)
                mask_path = resolve_mask_asset(mask_inputs, mask_id)
                if not mask_path:
                    return self.send_json({"ok": False, "error": "重绘遮罩不存在或编号不唯一，请刷新素材列表"}, 400)
            elif inpaint_spec.get("mask_id"):
                return self.send_json({"ok": False, "error": "自动找脸模式不能携带遮罩文件"}, 400)
            if controlnet_spec is not None:
                return self.send_json({"ok": False, "error": "局部重绘不能与 ControlNet 同时使用"}, 400)
            # The desktop treats the selected reference video as the inpaint canvas,
            # not as a regular video reference. Audio references and person pictures remain.
            request_data["refs"] = person_paths + audio_paths
            mobile_inpaint = {
                "mode": inp_mode, "mask": mask_path, "canvas": video_path,
                "denoise": round(float(denoise), 3), "grow": grow, "feather": feather,
                "invert": invert, "facefix": facefix,
            }

        if controlnet_spec is not None:
            caps = (status.get("tela") or {}).get("caps") or {}
            if not caps.get("cn"):
                return self.send_json({"ok": False, "error": "当前 Tela 引擎不支持 ControlNet，需要支持 ControlNet 的 0.5.20 以上内核"}, 400)
            if set(controlnet_spec) - {"model_id", "media_mode", "media_id", "strength", "start", "end"}:
                return self.send_json({"ok": False, "error": "ControlNet 包含不支持的字段"}, 400)
            if inpaint_spec is not None:
                return self.send_json({"ok": False, "error": "ControlNet 不能与局部重绘同时使用"}, 400)
            control_model_id = controlnet_spec.get("model_id")
            control_model = next((x for x in (config.get("controlnets") or [])
                                  if isinstance(x, dict) and x.get("file") == control_model_id), None)
            if not control_model:
                return self.send_json({"ok": False, "error": "所选 ControlNet 模型不存在，请刷新模型列表"}, 400)
            strength = controlnet_spec.get("strength", 1.0)
            cn_start = controlnet_spec.get("start", 0.0)
            cn_end = controlnet_spec.get("end", 0.75)
            for value, low, high in ((strength, 0, 2), (cn_start, 0, 1), (cn_end, 0, 1)):
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
                    return self.send_json({"ok": False, "error": "ControlNet 强度或采样区间超出范围"}, 400)
            if cn_end <= cn_start:
                return self.send_json({"ok": False, "error": "ControlNet 结束进度必须大于开始进度"}, 400)
            media_mode = controlnet_spec.get("media_mode", "asset")
            if media_mode == "edges":
                if mode != "ref":
                    return self.send_json({"ok": False, "error": "从参考视频提取边缘只适用于参考视频模式"}, 400)
                control_media = "edges"
            elif media_mode == "asset":
                media_id = controlnet_spec.get("media_id")
                try:
                    control_inputs = self.upstream_json("inputs")
                except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                    return self.send_json({"ok": False, "error": "无法读取 ControlNet 控制素材库"}, 502)
                control_media = resolve_mask_asset(control_inputs, media_id)
                if not control_media:
                    return self.send_json({"ok": False, "error": "ControlNet 控制素材不存在或编号不唯一，请刷新素材列表"}, 400)
            else:
                return self.send_json({"ok": False, "error": "ControlNet 控制素材来源无效"}, 400)
            window = request_data.get("window_frames")
            if window and request_data.get("frames", 0) > window:
                return self.send_json({"ok": False, "error": "ControlNet 不能与超过单窗口长度的长视频分段同时使用"}, 400)
            mobile_extras = {"cn": {
                "file": control_model["file"], "strength": round(float(strength), 3),
                "start": round(float(cn_start), 3), "end": round(float(cn_end), 3),
                "media": control_media,
            }}

        if latent_spec is not None:
            caps = (status.get("tela") or {}).get("caps") or {}
            if not caps.get("lup"):
                return self.send_json({"ok": False, "error": "当前 Tela 引擎不支持 latent 二采，需要支持 latent-upscaler 的 0.5.20 以上内核"}, 400)
            if set(latent_spec) - {"model_id", "scale", "mode", "s1", "s2", "split", "denoise"}:
                return self.send_json({"ok": False, "error": "latent 二采包含不支持的字段"}, 400)
            latent_model_id = latent_spec.get("model_id")
            latent_model = next((x for x in (config.get("latent_upscalers") or [])
                                 if isinstance(x, dict) and x.get("file") == latent_model_id), None)
            if not latent_model:
                return self.send_json({"ok": False, "error": "所选 latent 放大模型不存在，请刷新模型列表"}, 400)
            scale = latent_spec.get("scale", 1.5)
            if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not math.isfinite(scale) or not 1 <= scale <= 4:
                return self.send_json({"ok": False, "error": "latent 放大倍数必须在 1 到 4 之间"}, 400)
            latent_mode = latent_spec.get("mode", "split")
            if latent_mode not in ("split", "refine", "up"):
                return self.send_json({"ok": False, "error": "latent 二采方式无效"}, 400)
            lup = {"file": latent_model["file"], "scale": round(float(scale), 3), "mode": latent_mode}
            if latent_mode == "split":
                s1, s2 = latent_spec.get("s1", max(1, steps - 1)), latent_spec.get("s2", 1)
                if (isinstance(s1, bool) or not isinstance(s1, int) or not 1 <= s1 <= 25
                        or isinstance(s2, bool) or not isinstance(s2, int) or not 1 <= s2 <= 25):
                    return self.send_json({"ok": False, "error": "latent 分段续采的一采和二采步数必须分别为 1 到 25"}, 400)
                lup.update(s1=s1, s2=s2)
                split = latent_spec.get("split")
                if split is not None:
                    if isinstance(split, bool) or not isinstance(split, (int, float)) or not math.isfinite(split) or not 0.01 <= split <= 0.99:
                        return self.send_json({"ok": False, "error": "latent 分段位置必须在 0.01 到 0.99 之间"}, 400)
                    lup["split"] = round(float(split), 3)
            elif latent_mode == "refine":
                denoise = latent_spec.get("denoise", 0.55)
                if isinstance(denoise, bool) or not isinstance(denoise, (int, float)) or not math.isfinite(denoise) or not 0.2 <= denoise <= 0.9:
                    return self.send_json({"ok": False, "error": "latent 重采强度必须在 0.2 到 0.9 之间"}, 400)
                lup["denoise"] = round(float(denoise), 3)
            mobile_extras = mobile_extras or {}
            mobile_extras["lup"] = lup

        if ups_spec is not None:
            caps = (status.get("tela") or {}).get("caps") or {}
            if not caps.get("ups"):
                return self.send_json({"ok": False, "error": "当前 Tela 引擎不支持像素超分，需要支持 --upscaler 的 0.5.19 以上内核"}, 400)
            if set(ups_spec) - {"name", "detail", "interval", "cfix", "tile"}:
                return self.send_json({"ok": False, "error": "像素超分包含不支持的字段"}, 400)
            upscale_name = ups_spec.get("name")
            allowed_upscalers = {"relayvsr", "relayvsr-x2", "relayvsr-x4",
                                 "seedvr2", "seedvr2-7b", "seedvr2-7b-sharp"}
            if not isinstance(upscale_name, str) or upscale_name not in allowed_upscalers:
                return self.send_json({"ok": False, "error": "像素超分模型类型无效"}, 400)
            available = config.get("upscalers") or {}
            available_key = "relayvsr-x2" if upscale_name in ("relayvsr", "relayvsr-x2") else upscale_name
            if not available.get(available_key):
                return self.send_json({"ok": False, "error": "模型目录里没有该超分模型或对应 VAE，请先在电脑端检查模型文件"}, 400)
            ups = {"name": upscale_name}
            if upscale_name.startswith("relayvsr"):
                detail = ups_spec.get("detail", 1.0)
                interval = ups_spec.get("interval")
                if (isinstance(detail, bool) or not isinstance(detail, (int, float))
                        or not math.isfinite(detail) or not 0 <= detail <= 1):
                    return self.send_json({"ok": False, "error": "RelayVSR 细节强度必须在 0 到 1 之间"}, 400)
                ups["detail"] = round(float(detail), 3)
                if interval not in (None, ""):
                    if isinstance(interval, bool) or not isinstance(interval, int) or not 1 <= interval <= 120:
                        return self.send_json({"ok": False, "error": "RelayVSR 关键帧间隔必须在 1 到 120 之间"}, 400)
                    ups["interval"] = interval
            else:
                cfix = ups_spec.get("cfix", "lab")
                tile = ups_spec.get("tile", 0)
                if cfix not in ("lab", "wavelet", "adain", "off"):
                    return self.send_json({"ok": False, "error": "SeedVR2 颜色校正选项无效"}, 400)
                if isinstance(tile, bool) or not isinstance(tile, int) or tile not in (0, 512, 768, 1024):
                    return self.send_json({"ok": False, "error": "SeedVR2 分块解码尺寸无效"}, 400)
                ups.update(cfix=cfix, tile=tile)
            mobile_extras = mobile_extras or {}
            if latent_spec is not None:
                # Match the desktop workflow: the worker emits the latent-upscaled
                # video first, then queues pixel upscaling after the first job completes.
                ups["after"] = True
            mobile_extras["ups"] = ups

        if dial_specs is not None:
            caps = (status.get("tela") or {}).get("caps") or {}
            if not caps.get("dial"):
                return self.send_json({"ok": False, "error": "当前 Tela 引擎不支持 Dial，需要支持 --dial 的新内核"}, 400)
            if len(dial_specs) > 8:
                return self.send_json({"ok": False, "error": "最多选择 8 个 Dial"}, 400)
            dial_models = config.get("dials") or []
            seen_dials = set()
            selected_dials = []
            for spec in dial_specs:
                if not isinstance(spec, dict) or set(spec) - {"id", "strength", "hold"}:
                    return self.send_json({"ok": False, "error": "Dial 条目格式无效"}, 400)
                dial_id = spec.get("id")
                strength = spec.get("strength", 1)
                hold = spec.get("hold", False)
                if (not isinstance(dial_id, str) or not dial_id or dial_id in seen_dials
                        or isinstance(strength, bool) or not isinstance(strength, (int, float))
                        or not math.isfinite(strength) or not -2 <= strength <= 2
                        or not isinstance(hold, bool)):
                    return self.send_json({"ok": False, "error": "Dial 编号重复或强度 / 锁定设置无效"}, 400)
                selected = next((x for x in dial_models if isinstance(x, dict) and x.get("file") == dial_id), None)
                if not selected:
                    return self.send_json({"ok": False, "error": "所选 Dial 不存在，请刷新模型列表"}, 400)
                seen_dials.add(dial_id)
                selected_dials.append({"file": selected["file"], "strength": round(float(strength), 3), "hold": hold})
            if selected_dials:
                mobile_extras = mobile_extras or {}
                mobile_extras["dials"] = selected_dials

        # Reference-video mode replaces the initial duration-derived frame count
        # with the selected clip's frame count. Apply the desktop windowed-CFG
        # rule only after that mode-specific frame calculation is complete.
        if request_data.get("window_frames") and request_data.get("frames", 0) > request_data["window_frames"]:
            request_data["cfg"] = 1
        if remake_preset:
            # Match desktop Viggle Remake: Euler, six-step KREMAKE sigma,
            # CFG 1 and the two required Tela options.
            request_data["sampler"] = "euler"
            request_data["steps"] = 6
            request_data["cfg"] = 1
            options = [str(option) for option in request_data.get("options") or []
                       if not str(option).startswith(("knots=", "remake=", "keyframe-until="))]
            options.extend([
                "knots=1.0,0.990476,0.965243,0.923077,0.8,0.631579,0.0",
                "remake=on", "keyframe-until=0.9",
            ])
            request_data["options"] = options

        payload = {
            "tab": "ref" if mode == "ref" else ("fl" if mode == "fl" else "t2v"),
            "request": request_data,
            "profile": {"checkpoint": model["path"], "loras": profile_loras},
            "expand": bool(mode == "ref" and expand_prompt),
            "trim": payload_trim,
            "cut": payload_cut,
            "inpaint": mobile_inpaint,
            "extras": mobile_extras,
            "refmods": mobile_refmods,
            "autofix": bool(autofix),
            "blur": blur,
            "looks": mobile_looks if mode == "ref" else None,
        }
        upstream = urlsplit(self.server.upstream)
        if upstream.hostname != "127.0.0.1" or not upstream.port:
            return self.send_json({"ok": False, "error": "上游地址配置不安全"}, 500)
        connection = http.client.HTTPConnection("127.0.0.1", upstream.port, timeout=15)
        try:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            connection.request("POST", "/api/jobs", body=raw,
                               headers=upstream_headers(self.server, {"Content-Type": "application/json",
                                        "Content-Length": str(len(raw))}))
            response = connection.getresponse()
            result_raw = response.read(256 * 1024 + 1)
            if len(result_raw) > 256 * 1024:
                return self.send_json({"ok": False, "error": "小肥猴返回内容过大"}, 502)
            result = json.loads(result_raw.decode("utf-8"))
            if response.status >= 400 or not isinstance(result, dict) or not result.get("ok"):
                message = result.get("error", "小肥猴拒绝了任务") if isinstance(result, dict) else "小肥猴返回异常"
                return self.send_json({"ok": False, "error": mobile_error_summary(str(message))}, 502)
            return self.send_json({"ok": True, "id": result.get("id"),
                                   "frames": frames, "seconds": seconds,
                                   "mode": mode, "model": model.get("name"),
                                   "lora": ", ".join(item.get("name") or item.get("file", "") for item in selected_loras)})
        except (OSError, http.client.HTTPException, ValueError):
            return self.send_json({"ok": False, "error": "提交任务失败，请检查小肥猴后台连接"}, 502)
        finally:
            connection.close()

    def cancel_mobile_job(self):
        if self.headers.get("Transfer-Encoding"):
            return self.send_json({"ok": False, "error": "不支持分块请求"}, 411)
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0 or length > 2048:
            return self.send_json({"ok": False, "error": "取消请求大小无效"}, 400)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeError, ValueError):
            return self.send_json({"ok": False, "error": "请求 JSON 格式无效"}, 400)
        if not isinstance(body, dict) or set(body) != {"id"}:
            return self.send_json({"ok": False, "error": "只接受任务 ID"}, 400)
        job_id = body.get("id")
        if not isinstance(job_id, str) or not re.fullmatch(r"[a-fA-F0-9]{32}", job_id):
            return self.send_json({"ok": False, "error": "任务编号无效"}, 400)
        try:
            status = self.upstream_json("status")
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
            return self.send_json({"ok": False, "error": "无法读取任务状态"}, 502)
        if not mobile_job_is_active(status, job_id):
            return self.send_json({"ok": False, "error": "该任务已结束或不在当前队列中"}, 404)
        upstream = urlsplit(self.server.upstream)
        if upstream.hostname != "127.0.0.1" or not upstream.port:
            return self.send_json({"ok": False, "error": "上游地址配置不安全"}, 500)
        connection = http.client.HTTPConnection("127.0.0.1", upstream.port, timeout=15)
        try:
            raw = json.dumps({"id": job_id}).encode("utf-8")
            connection.request("POST", "/api/jobs/cancel", body=raw,
                               headers=upstream_headers(self.server, {"Content-Type": "application/json",
                                        "Content-Length": str(len(raw))}))
            response = connection.getresponse()
            result_raw = response.read(64 * 1024 + 1)
            if len(result_raw) > 64 * 1024:
                return self.send_json({"ok": False, "error": "小肥猴返回内容过大"}, 502)
            result = json.loads(result_raw.decode("utf-8"))
            if response.status >= 400 or not isinstance(result, dict) or not result.get("ok"):
                message = result.get("error", "小肥猴未能取消任务") if isinstance(result, dict) else "小肥猴返回异常"
                return self.send_json({"ok": False, "error": mobile_error_summary(str(message))}, 409)
            return self.send_json({"ok": True, "id": job_id})
        except (OSError, http.client.HTTPException, ValueError):
            return self.send_json({"ok": False, "error": "取消任务失败，请检查小肥猴后台连接"}, 502)
        finally:
            connection.close()

    def mobile_history_action(self, action):
        if self.headers.get("Transfer-Encoding"):
            return self.send_json({"ok": False, "error": "不支持分块请求"}, 411)
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0 or length > 2048:
            return self.send_json({"ok": False, "error": "历史操作请求大小无效"}, 400)
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            return self.send_json({"ok": False, "error": "请求必须使用 application/json"}, 415)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeError, ValueError):
            return self.send_json({"ok": False, "error": "请求 JSON 格式无效"}, 400)
        expected_keys = {"id", "star"} if action == "star" else {"id"}
        if not isinstance(body, dict) or set(body) != expected_keys:
            return self.send_json({"ok": False, "error": "历史操作参数无效"}, 400)
        history_id = body.get("id")
        if not isinstance(history_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", history_id):
            return self.send_json({"ok": False, "error": "历史记录编号无效"}, 400)
        if action == "star" and not isinstance(body.get("star"), bool):
            return self.send_json({"ok": False, "error": "收藏状态必须是布尔值"}, 400)
        try:
            history = self.upstream_json("history")
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
            return self.send_json({"ok": False, "error": "无法读取历史记录"}, 502)
        if not any(isinstance(item, dict) and str(item.get("id", "")) == history_id
                   for item in (history.get("items") or [])):
            return self.send_json({"ok": False, "error": "历史记录不存在"}, 404)
        upstream = urlsplit(self.server.upstream)
        if upstream.hostname != "127.0.0.1" or not upstream.port:
            return self.send_json({"ok": False, "error": "上游地址配置不安全"}, 500)
        path = "/api/history/" + action
        payload = {"id": history_id}
        if action == "star":
            payload["star"] = body["star"]
        raw = json.dumps(payload).encode("utf-8")
        connection = http.client.HTTPConnection("127.0.0.1", upstream.port, timeout=15)
        try:
            connection.request("POST", path, body=raw,
                               headers=upstream_headers(self.server, {"Content-Type": "application/json",
                                        "Content-Length": str(len(raw))}))
            response = connection.getresponse()
            result_raw = response.read(64 * 1024 + 1)
            if len(result_raw) > 64 * 1024:
                return self.send_json({"ok": False, "error": "小肥猴返回内容过大"}, 502)
            result = json.loads(result_raw.decode("utf-8"))
            if response.status >= 400 or not isinstance(result, dict) or not result.get("ok"):
                message = result.get("error", "小肥猴未能处理历史记录") if isinstance(result, dict) else "小肥猴返回异常"
                return self.send_json({"ok": False, "error": mobile_error_summary(str(message))}, 409)
            return self.send_json({"ok": True, "id": history_id, "action": action})
        except (OSError, http.client.HTTPException, ValueError):
            return self.send_json({"ok": False, "error": "历史记录操作失败，请检查小肥猴后台连接"}, 502)
        finally:
            connection.close()

    def build_mobile_refmod(self):
        if self.headers.get("Transfer-Encoding"):
            return self.send_json({"ok": False, "error": "不支持分块请求"}, 411)
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0 or length > 64 * 1024:
            return self.send_json({"ok": False, "error": "请求体大小无效"}, 413 if length > 64 * 1024 else 400)
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            return self.send_json({"ok": False, "error": "请求必须使用 application/json"}, 415)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeError, ValueError):
            return self.send_json({"ok": False, "error": "请求 JSON 格式无效"}, 400)
        if not isinstance(body, dict) or set(body) - {"name", "image_ids", "concept", "description"}:
            return self.send_json({"ok": False, "error": "请求包含不支持的字段"}, 400)
        name = body.get("name")
        image_ids = body.get("image_ids")
        concept = body.get("concept", "character")
        description = body.get("description", "")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name):
            return self.send_json({"ok": False, "error": "名字只能使用英文字母、数字、下划线和短横线，最长 48 位"}, 400)
        if not isinstance(image_ids, list) or not 1 <= len(image_ids) <= 8:
            return self.send_json({"ok": False, "error": "请选择 1 到 8 张人物参考图片"}, 400)
        if any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", x)
               for x in image_ids) or len(set(image_ids)) != len(image_ids):
            return self.send_json({"ok": False, "error": "参考图片不能重复，且必须使用素材 ID"}, 400)
        if concept not in ("character", "object", "style", "scene"):
            return self.send_json({"ok": False, "error": "RefMod 类型无效"}, 400)
        if not isinstance(description, str) or len(description) > 300:
            return self.send_json({"ok": False, "error": "描述不能超过 300 个字符"}, 400)
        try:
            status = self.upstream_json("status")
            inputs = self.upstream_json("inputs")
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
            return self.send_json({"ok": False, "error": "无法读取小肥猴状态或素材库"}, 502)
        if not (status.get("tela") or {}).get("new"):
            return self.send_json({"ok": False, "error": "当前 Tela 引擎版本不支持 RefMod"}, 400)
        try:
            refmods_data = self.upstream_json("refmods")
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
            return self.send_json({"ok": False, "error": "无法读取现有 RefMod 列表"}, 502)
        existing = {str(x.get("name") or "") for x in (refmods_data.get("refmods") or [])
                    if isinstance(x, dict)}
        if name in existing:
            return self.send_json({"ok": False, "error": "同名 RefMod 已存在，请换一个名字"}, 409)
        refs = []
        for asset_id in image_ids:
            path = resolve_image_asset(inputs, asset_id)
            if not path:
                return self.send_json({"ok": False, "error": "参考图片不存在、不是图片，或素材 ID 不唯一，请刷新素材库后重试"}, 400)
            refs.append(path)
        upstream = urlsplit(self.server.upstream)
        if upstream.hostname != "127.0.0.1" or not upstream.port:
            return self.send_json({"ok": False, "error": "上游地址配置不安全"}, 500)
        payload = {"name": name, "refs": refs, "size": "1.0mp",
                   "concept": concept, "description": description.strip()}
        raw = json.dumps(payload).encode("utf-8")
        connection = http.client.HTTPConnection("127.0.0.1", upstream.port, timeout=930)
        try:
            connection.request("POST", "/api/refmods/build", body=raw,
                               headers=upstream_headers(self.server, {"Content-Type": "application/json",
                                        "Content-Length": str(len(raw))}))
            response = connection.getresponse()
            result_raw = response.read(256 * 1024 + 1)
            if len(result_raw) > 256 * 1024:
                return self.send_json({"ok": False, "error": "小肥猴返回内容过大"}, 502)
            result = json.loads(result_raw.decode("utf-8"))
            if response.status >= 400 or not isinstance(result, dict) or not result.get("ok"):
                message = result.get("error", "RefMod 制作失败") if isinstance(result, dict) else "小肥猴返回异常"
                return self.send_json({"ok": False, "error": mobile_error_summary(str(message))}, 409 if response.status == 409 else 400)
            item = result.get("refmod") or {}
            return self.send_json({"ok": True, "refmod": {
                "name": item.get("name"), "kb": item.get("kb")
            }})
        except (OSError, http.client.HTTPException, ValueError, json.JSONDecodeError):
            return self.send_json({"ok": False, "error": "RefMod 制作失败，请检查小肥猴后台连接"}, 502)
        finally:
            connection.close()

    def mobile_prompt_preview(self):
        """Preview the exact desktop H3 prompt expansion using indexed asset IDs only."""
        if self.headers.get("Transfer-Encoding"):
            return self.send_json({"ok": False, "error": "不支持分块请求"}, 411)
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0 or length > 64 * 1024:
            return self.send_json({"ok": False, "error": "提示词预览请求大小无效"}, 413 if length > 64 * 1024 else 400)
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            return self.send_json({"ok": False, "error": "请求必须使用 application/json"}, 415)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeError, ValueError):
            return self.send_json({"ok": False, "error": "请求 JSON 格式无效"}, 400)
        allowed = {"mode", "prompt", "reference_video_id", "person_image_ids",
                   "additional_video_ids", "audio_reference_ids", "audio_mode", "looks"}
        if not isinstance(body, dict) or set(body) - allowed:
            return self.send_json({"ok": False, "error": "提示词预览参数无效"}, 400)
        prompt = body.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8000:
            return self.send_json({"ok": False, "error": "请先填写提示词"}, 400)
        if body.get("mode") != "ref":
            return self.send_json({"ok": True, "prompt": prompt, "expanded": False})
        try:
            inputs = self.upstream_json("inputs")
            person_paths = resolve_asset_ids(inputs, body.get("person_image_ids", []),
                                             resolve_image_asset, 12, "人物参考图")
            video_id = body.get("reference_video_id", "")
            video_path = resolve_video_asset(inputs, video_id) if video_id else None
            if video_id and not video_path:
                raise ValueError("参考视频不存在，请刷新素材列表")
            extra_paths = resolve_asset_ids(inputs, body.get("additional_video_ids", []),
                                            resolve_video_asset, 3, "附加参考视频")
            audio_paths = resolve_asset_ids(inputs, body.get("audio_reference_ids", []),
                                            resolve_audio_asset, 3, "音频参考")
        except ValueError as exc:
            return self.send_json({"ok": False, "error": str(exc)}, 400)
        except (OSError, urllib.error.URLError, TimeoutError, RuntimeError, ValueError):
            return self.send_json({"ok": False, "error": "无法读取素材库，暂时不能预览自动扩写"}, 502)
        audio_mode = body.get("audio_mode", "generate")
        if audio_mode not in ("generate", "forced", "none"):
            return self.send_json({"ok": False, "error": "声音处理方式无效"}, 400)
        raw_looks = body.get("looks", [])
        if not isinstance(raw_looks, list) or len(raw_looks) not in (0, len(person_paths)) or len(raw_looks) > 12:
            return self.send_json({"ok": False, "error": "人物特征与所选图片数量不匹配"}, 400)
        look_fields = {"who", "hair", "hairColor", "top", "bottom", "acc", "other",
                       "place", "time", "weather", "light", "mood", "envOther", "scene"}
        looks = []
        for index, item in enumerate(raw_looks):
            if item is None:
                looks.append(None)
                continue
            if not isinstance(item, dict) or set(item) - look_fields:
                return self.send_json({"ok": False, "error": "人物特征字段无效"}, 400)
            clean = {}
            for key, value in item.items():
                if key == "scene":
                    if not isinstance(value, bool) or (index == 0 and value):
                        return self.send_json({"ok": False, "error": "第一张人物图不能设为场景图"}, 400)
                    clean[key] = value
                elif not isinstance(value, str) or len(value) > 80:
                    return self.send_json({"ok": False, "error": "人物特征每项最多 80 个字符"}, 400)
                else:
                    clean[key] = re.sub(r"[<>\\r\\n（）()]+", " ", value).strip()
            looks.append(clean or None)
        refs = person_paths + ([video_path] if video_path else []) + extra_paths + audio_paths
        upstream = urlsplit(self.server.upstream)
        if upstream.hostname != "127.0.0.1" or not upstream.port:
            return self.send_json({"ok": False, "error": "上游地址配置不安全"}, 500)
        payload = {"tab": "ref", "request": {
            "prompt": prompt.strip(), "refs": refs, "audio": audio_mode
        }, "looks": looks}
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        connection = http.client.HTTPConnection("127.0.0.1", upstream.port, timeout=30)
        try:
            connection.request("POST", "/api/expand", body=raw,
                               headers=upstream_headers(self.server, {"Content-Type": "application/json",
                                        "Content-Length": str(len(raw))}))
            response = connection.getresponse()
            result_raw = response.read(256 * 1024 + 1)
            if len(result_raw) > 256 * 1024:
                return self.send_json({"ok": False, "error": "提示词预览结果过大"}, 502)
            result = json.loads(result_raw.decode("utf-8"))
            if response.status >= 400 or not isinstance(result, dict) or not result.get("ok"):
                message = result.get("error", "提示词扩写失败") if isinstance(result, dict) else "小肥猴返回异常"
                return self.send_json({"ok": False, "error": mobile_error_summary(str(message))}, 502)
            expanded = bool(result.get("prompt"))
            return self.send_json({"ok": True, "prompt": result.get("prompt") or prompt,
                                   "expanded": expanded})
        except (OSError, http.client.HTTPException, ValueError, json.JSONDecodeError):
            return self.send_json({"ok": False, "error": "提示词预览失败，请检查小肥猴后台连接"}, 502)
        finally:
            connection.close()

    def do_POST(self):
        parsed = urlsplit(self.path)
        if parsed.query or parsed.fragment or parsed.path not in ("/m/api/upload", "/m/api/jobs", "/m/api/jobs/cancel", "/m/api/refmods/build", "/m/api/history/star", "/m/api/history/delete", "/m/api/prompt-preview", "/m/api/assets/delete", "/m/api/trash/restore", "/m/api/trash/purge", "/m/api/trash/empty"):
            return self.send_json({"ok": False, "error": "not found"}, 404)
        supplied = self.headers.get("Authorization", "")
        expected = "Bearer " + self.server.mobile_token
        if not hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
            return self.send_json({"ok": False, "error": "未授权"}, 401)
        if parsed.path == "/m/api/prompt-preview":
            return self.mobile_prompt_preview()
        if parsed.path == "/m/api/jobs":
            return self.submit_text_video()
        if parsed.path == "/m/api/refmods/build":
            return self.build_mobile_refmod()
        if parsed.path == "/m/api/jobs/cancel":
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                return self.send_json({"ok": False, "error": "请求必须使用 application/json"}, 415)
            return self.cancel_mobile_job()
        if parsed.path == "/m/api/history/star":
            return self.mobile_history_action("star")
        if parsed.path == "/m/api/history/delete":
            return self.mobile_history_action("delete")
        if parsed.path == "/m/api/assets/delete":
            return self.mobile_asset_delete()
        if parsed.path == "/m/api/trash/restore":
            return self.mobile_trash_action("restore")
        if parsed.path == "/m/api/trash/purge":
            return self.mobile_trash_action("purge")
        if parsed.path == "/m/api/trash/empty":
            return self.mobile_trash_empty()
        if self.headers.get("Transfer-Encoding"):
            return self.send_json({"ok": False, "error": "不支持分块传输，请使用带长度的文件上传"}, 411)
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0:
            return self.send_json({"ok": False, "error": "文件为空或缺少 Content-Length"}, 400)
        if length > MAX_UPLOAD_BYTES:
            return self.send_json({"ok": False, "error": "单个文件不能超过 256 MB"}, 413)

        raw_name = self.headers.get("X-Filename", "")
        try:
            name = unquote(raw_name, errors="strict").replace("\\", "/").split("/")[-1]
        except (UnicodeError, ValueError):
            name = ""
        name = "".join(ch for ch in name if ch >= " " and ch not in "\r\n\x7f").strip()
        if not name or len(name) > 180:
            return self.send_json({"ok": False, "error": "文件名无效"}, 400)
        ext = Path(name).suffix.lower()
        if ext not in UPLOAD_EXTENSIONS:
            return self.send_json({"ok": False, "error": "暂不支持该文件类型"}, 415)

        first = self.rfile.read(min(32, length))
        if not valid_upload_signature(ext, first):
            return self.send_json({"ok": False, "error": "文件内容与扩展名不匹配或文件格式不受支持"}, 415)

        upstream = urlsplit(self.server.upstream)
        if upstream.hostname != "127.0.0.1" or not upstream.port:
            return self.send_json({"ok": False, "error": "上游地址配置不安全"}, 500)
        connection = http.client.HTTPConnection("127.0.0.1", upstream.port, timeout=180)
        try:
            connection.putrequest("POST", "/api/upload")
            connection.putheader("Content-Type", "application/octet-stream")
            connection.putheader("Content-Length", str(length))
            connection.putheader("X-Filename", quote(name, safe=""))
            connection.endheaders()
            connection.send(first)
            remaining = length - len(first)
            while remaining:
                chunk = self.rfile.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise ConnectionError("上传数据提前结束")
                connection.send(chunk)
                remaining -= len(chunk)
            response = connection.getresponse()
            raw = response.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                return self.send_json({"ok": False, "error": "上游响应过大"}, 502)
            payload = json.loads(raw.decode("utf-8"))
            if response.status >= 400 or not isinstance(payload, dict) or not payload.get("ok"):
                message = payload.get("error", "小肥猴后台拒绝了上传") if isinstance(payload, dict) else "小肥猴后台响应异常"
                return self.send_json({"ok": False, "error": mobile_error_summary(str(message))}, 502)
            return self.send_json({
                "ok": True,
                "asset_id": ntpath.basename(str(payload.get("path") or "")),
                "name": payload.get("name") or name,
                "kind": payload.get("kind") or "other",
                "created": payload.get("created"),
                "dup": bool(payload.get("dup")),
            })
        except (OSError, http.client.HTTPException, ValueError, json.JSONDecodeError, ConnectionError):
            return self.send_json({"ok": False, "error": "上传失败，请检查小肥猴后台和网络连接"}, 502)
        finally:
            connection.close()

    def mobile_asset_delete(self):
        """Move one uniquely indexed input into the desktop app recycle bin."""
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            return self.send_json({"ok": False, "error": "请求必须使用 application/json"}, 415)
        try:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0 or length > 4096:
                return self.send_json({"ok": False, "error": "请求体大小无效"}, 400)
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeError, json.JSONDecodeError):
            return self.send_json({"ok": False, "error": "请求 JSON 格式无效"}, 400)
        asset_id = body.get("asset_id") if isinstance(body, dict) else None
        if not isinstance(asset_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", asset_id):
            return self.send_json({"ok": False, "error": "素材编号无效"}, 400)
        try:
            inputs = self.upstream_json("inputs")
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
            return self.send_json({"ok": False, "error": "无法读取素材索引"}, 502)
        matches = [
            item for item in (inputs.get("items") or [])
            if isinstance(item, dict) and item.get("kind") in ("image", "video", "audio")
            and ntpath.basename(str(item.get("path") or "")) == asset_id
            and item.get("path") and Path(item["path"]).is_file()
        ]
        if len(matches) != 1:
            return self.send_json({"ok": False, "error": "素材不存在或编号不唯一"}, 404)
        upstream = urlsplit(self.server.upstream)
        if upstream.hostname != "127.0.0.1" or not upstream.port:
            return self.send_json({"ok": False, "error": "上游地址配置不安全"}, 500)
        connection = http.client.HTTPConnection("127.0.0.1", upstream.port, timeout=20)
        try:
            payload = json.dumps({"paths": [asset_id]}, ensure_ascii=False).encode("utf-8")
            connection.request("POST", "/api/inputs/clear", body=payload,
                               headers=upstream_headers(self.server, {"Content-Type": "application/json",
                                        "Content-Length": str(len(payload))}))
            response = connection.getresponse()
            raw = response.read(64 * 1024 + 1)
            if len(raw) > 64 * 1024:
                return self.send_json({"ok": False, "error": "小肥猴响应过大"}, 502)
            result = json.loads(raw.decode("utf-8"))
            if response.status >= 400 or not isinstance(result, dict) or not result.get("ok") or int(result.get("cleared", 0)) != 1:
                return self.send_json({"ok": False, "error": "移入回收站失败"}, 502)
            return self.send_json({"ok": True, "recycled": True})
        except (OSError, http.client.HTTPException, ValueError, json.JSONDecodeError):
            return self.send_json({"ok": False, "error": "移入回收站失败，请检查小肥猴后台"}, 502)
        finally:
            connection.close()

    def mobile_history_reuse(self, history_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", history_id):
            return self.send_json({"ok": False, "error": "历史记录编号无效"}, 400)
        try:
            history = self.upstream_json("history")
            config = self.upstream_json("config")
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
            return self.send_json({"ok": False, "error": "无法读取历史记录或当前模型列表"}, 502)
        item = next((x for x in (history.get("items") or [])
                     if isinstance(x, dict) and str(x.get("id", "")) == history_id), None)
        if not item:
            return self.send_json({"ok": False, "error": "历史记录不存在或已被移除"}, 404)
        tab = item.get("tab")
        if tab not in ("t2v", "fl", "ref") or item.get("status") != "done":
            return self.send_json({"ok": False, "error": "这条记录不是可复用的已完成视频生成任务"}, 409)
        req = item.get("request") if isinstance(item.get("request"), dict) else {}
        profile = item.get("profile") if isinstance(item.get("profile"), dict) else {}
        prompt = req.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            return self.send_json({"ok": False, "error": "历史记录中没有可恢复的提示词"}, 409)

        checkpoints = [x for x in (config.get("checkpoints") or []) if isinstance(x, dict)]
        saved_checkpoint = str(profile.get("checkpoint") or "")
        def same_path(a, b):
            try:
                return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))
            except (TypeError, ValueError):
                return False
        checkpoint = next((x for x in checkpoints
                           if x.get("path") and saved_checkpoint and same_path(x.get("path"), saved_checkpoint)
                           and x.get("rel") and not x.get("bad")), None)
        if not checkpoint:
            return self.send_json({"ok": False, "error": "原主模型当前不可用，请手动选择模型后再生成"}, 409)

        available_loras = (config.get("loras") or []) + (config.get("loras_more") or [])
        restored_loras = []
        missing_loras = 0
        saved_loras = profile.get("loras") if isinstance(profile.get("loras"), list) else []
        for saved in saved_loras[:8]:
            if not isinstance(saved, dict):
                missing_loras += 1
                continue
            saved_file = str(saved.get("file") or "")
            # LoRA IDs exposed to mobile are exact config file identifiers.
            # Never fall back to basename: two folders may contain same-named files.
            matches = [x for x in available_loras if isinstance(x, dict)
                       and isinstance(x.get("file"), str)
                       and saved_file and x["file"] == saved_file]
            if len(matches) == 1:
                candidate = matches[0]
                try:
                    strength = max(0.0, min(2.0, float(saved.get("strength", 1.0))))
                except (TypeError, ValueError):
                    strength = 1.0
                restored_loras.append({"id": candidate["file"], "strength": strength})
            else:
                # Missing or duplicated identifiers are intentionally skipped.
                missing_loras += 1

        try:
            frames = int(req.get("frames") or 0)
        except (TypeError, ValueError):
            frames = 0
        try:
            seconds = float(item.get("cut") or (frames / 24.0))
        except (TypeError, ValueError):
            seconds = frames / 24.0
        seconds = max(1.0, min(15.0, round(seconds, 2)))
        size = req.get("size")
        if size not in MOBILE_SIZES:
            size = "640x1152"
        try:
            steps = int(req.get("steps") or 6)
        except (TypeError, ValueError):
            steps = 6
        steps = max(1, min(25, steps))
        try:
            seed = int(req.get("seed", -1))
        except (TypeError, ValueError):
            seed = -1
        seed = seed if -1 <= seed <= 2147483647 else -1

        return self.send_json({"ok": True, "reuse": {
            "mode": tab, "prompt": prompt[:8000], "model_id": mobile_checkpoint_id(checkpoint),
            "loras": restored_loras, "size": size, "seconds": seconds,
            "steps": steps, "seed": seed,
            "warnings": (["有 " + str(missing_loras) + " 个原 LoRA 当前不可用，已跳过"] if missing_loras else [])
                        + ["只恢复基础生成参数；原素材、参考视频、ControlNet、局部重绘及其他高级参数不会自动恢复。"]
        }})

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.query or parsed.fragment:
            return self.send_json({"ok": False, "error": "不支持查询参数"}, 400)

        if parsed.path in STATIC_FILES:
            filename, content_type = STATIC_FILES[parsed.path]
            try:
                data = (STATIC / filename).read_bytes()
            except OSError:
                return self.send_json({"ok": False, "error": "移动端页面文件缺失"}, 404)
            return self.send_bytes(data, content_type)

        if not parsed.path.startswith("/m/api/"):
            return self.send_json({"ok": False, "error": "not found"}, 404)
        if not self.authorized():
            return self.send_json({"ok": False, "error": "未授权，请先输入访问令牌"}, 401)

        reuse_match = re.fullmatch(r"/m/api/history/([A-Za-z0-9_-]{1,80})/reuse", parsed.path)
        if reuse_match:
            return self.mobile_history_reuse(reuse_match.group(1))

        if parsed.path == "/m/api/options":
            try:
                config = self.upstream_json("config")
                status = self.upstream_json("status")
            except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                return self.send_json({"ok": False, "error": "无法读取小肥猴模型或引擎状态"}, 502)
            checkpoints = [
                {"id": mobile_checkpoint_id(item), "name": item.get("name"),
                 "rel": item.get("rel"), "source_label": mobile_checkpoint_source_label(item),
                 "bad": bool(item.get("bad"))}
                for item in (config.get("checkpoints") or [])
                if isinstance(item, dict) and item.get("rel")
            ]
            try:
                inputs = self.upstream_json("inputs")
            except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                return self.send_json({"ok": False, "error": "无法读取素材库"}, 502)
            input_items = [item for item in (inputs.get("items") or []) if isinstance(item, dict)]
            asset_counts = {
                "total": len(input_items),
                "image": sum(1 for item in input_items if item.get("kind") == "image"),
                "video": sum(1 for item in input_items if item.get("kind") == "video"),
                "audio": sum(1 for item in input_items if item.get("kind") == "audio"),
                "video_missing": sum(1 for item in input_items
                                     if item.get("kind") == "video"
                                     and item.get("path") and not Path(item["path"]).is_file()),
            }
            loras = (config.get("loras") or []) + (config.get("loras_more") or [])
            images = [
                {"id": ntpath.basename(str(item.get("path") or "")),
                 "name": item.get("name") or ntpath.basename(str(item.get("path") or "")),
                 "width": (item.get("meta") or {}).get("width"),
                 "height": (item.get("meta") or {}).get("height")}
                for item in input_items
                if item.get("kind") == "image"
                and item.get("path") and Path(item["path"]).is_file()
            ]
            videos = [
                {"id": ntpath.basename(str(item.get("path") or "")),
                 "name": item.get("name") or ntpath.basename(str(item.get("path") or "")),
                 "duration": (item.get("meta") or {}).get("duration"),
                 "width": (item.get("meta") or {}).get("width"),
                 "height": (item.get("meta") or {}).get("height")}
                for item in input_items
                if item.get("kind") == "video"
                and item.get("path") and Path(item["path"]).is_file()
            ]
            audios = [
                {"id": ntpath.basename(str(item.get("path") or "")),
                 "name": item.get("name") or ntpath.basename(str(item.get("path") or ""))}
                for item in input_items
                if item.get("kind") == "audio"
                and item.get("path") and Path(item["path"]).is_file()
            ]
            control_assets = [
                {"id": ntpath.basename(str(item.get("path") or "")),
                 "name": item.get("name") or ntpath.basename(str(item.get("path") or "")),
                 "kind": item.get("kind")}
                for item in input_items
                if item.get("kind") in ("image", "video")
                and item.get("path") and Path(item["path"]).is_file()
            ]
            controlnets = [
                {"id": item.get("file"), "name": item.get("name"), "mb": item.get("mb"), "file_label": Path(str(item.get("file") or "")).name, "source_label": mobile_source_label(item.get("source"))}
                for item in (config.get("controlnets") or [])
                if isinstance(item, dict) and item.get("file")
            ]
            latent_upscalers = [
                {"id": item.get("file"), "name": item.get("name"), "mb": item.get("mb"), "file_label": Path(str(item.get("file") or "")).name, "source_label": mobile_source_label(item.get("source"))}
                for item in (config.get("latent_upscalers") or [])
                if isinstance(item, dict) and item.get("file")
            ]
            upscale_availability = config.get("upscalers") or {}
            upscalers = [
                {"id": name, "name": label}
                for name, label in (
                    ("relayvsr", "RelayVSR ×2"), ("relayvsr-x4", "RelayVSR ×4"),
                    ("seedvr2", "SeedVR2 3B"), ("seedvr2-7b", "SeedVR2 7B"),
                    ("seedvr2-7b-sharp", "SeedVR2 7B sharp"),
                )
                if upscale_availability.get("relayvsr-x2" if name == "relayvsr" else name)
            ]
            dials = [
                {"id": item.get("file"), "name": item.get("name"), "mb": item.get("mb"), "file_label": Path(str(item.get("file") or "")).name, "source_label": mobile_source_label(item.get("source"))}
                for item in (config.get("dials") or [])
                if isinstance(item, dict) and item.get("file")
            ]
            try:
                refmod_data = self.upstream_json("refmods")
            except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                refmod_data = {"refmods": []}
            refmods = [
                {"name": item.get("name"), "kb": item.get("kb")}
                for item in (refmod_data.get("refmods") or [])
                if isinstance(item, dict) and item.get("name")
            ]
            tela = status.get("tela") or {}
            caps = tela.get("caps") or {}
            return self.send_json({"ok": True, "tela_state": tela.get("state"),
                                   "supports_additional_videos": bool(tela.get("new")),
                                   "supports_remake": bool(tela.get("new")),
                                   "supports_multi_audio": bool(tela.get("multi_audio")),
                                   "supports_inpaint": bool(tela.get("new")),
                                   "supports_controlnet": bool(caps.get("cn")),
                                   "supports_latent_upscale": bool(caps.get("lup")),
                                   "supports_pixel_upscale": bool(caps.get("ups")),
                                   "supports_dial": bool(caps.get("dial")),
                                   "supports_audio_window": bool(caps.get("audio_win")),
                                   "supports_refmods": bool(tela.get("new")),
                                    "supports_reference_image_options": bool(caps.get("refsz")),
                                   "supports_reference_face_tools": bool(tela.get("new")),
                                   "supports_sigma_shift": bool(tela.get("new")),
                                   "checkpoints": checkpoints,
                                   "loras": [{"id": item.get("file"), "name": item.get("name"), "mb": item.get("mb"),
                                              "file_label": Path(str(item.get("file") or "")).name, "source_label": mobile_source_label(item.get("source"))}
                                             for item in loras
                                             if isinstance(item, dict) and item.get("file")],
                                   "images": images, "videos": videos, "audios": audios,
                                   "asset_counts": asset_counts,
                                   "control_assets": control_assets, "controlnets": controlnets,
                                   "latent_upscalers": latent_upscalers, "upscalers": upscalers,
                                   "dials": dials, "refmods": refmods,
                                   "sizes": sorted(MOBILE_SIZES)})
        if parsed.path == "/m/api/health":
            cookie = ("MOBILE_STUDIO_SESSION=" + self.server.mobile_token +
                      "; HttpOnly; SameSite=Strict; Path=/m/api/; Max-Age=28800")
            return self.send_json({"ok": True, "gateway": "online"},
                                  extra_headers=(("Set-Cookie", cookie),))
        if parsed.path == "/m/api/logout":
            cookie = "MOBILE_STUDIO_SESSION=; HttpOnly; SameSite=Strict; Path=/m/api/; Max-Age=0"
            return self.send_json({"ok": True}, extra_headers=(("Set-Cookie", cookie),))
        match = re.fullmatch(r"/m/api/assets/([A-Za-z0-9_.-]{1,180})/media", parsed.path)
        if match:
            try:
                return self.stream_asset_media(match.group(1))
            except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                return self.send_json({"ok": False, "error": "素材预览暂时不可用"}, 502)
        if parsed.path == "/m/api/trash":
            try:
                data = self.upstream_json("trash")
                items = []
                for item in data.get("items") or []:
                    if not isinstance(item, dict) or not item.get("path"):
                        continue
                    asset_id = ntpath.basename(str(item["path"]))
                    if re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", asset_id):
                        items.append({"asset_id": asset_id, "name": item.get("name") or asset_id,
                                      "kind": item.get("kind") or "other", "trashed": item.get("trashed")})
                return self.send_json({"ok": True, "items": items})
            except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                return self.send_json({"ok": False, "error": "无法读取回收站"}, 502)
        match = re.fullmatch(r"/m/api/assets/([A-Za-z0-9_.-]{1,180})/poster", parsed.path)
        if match:
            try:
                return self.stream_asset_poster(match.group(1))
            except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                return self.send_json({"ok": False, "error": "素材预览暂时不可用"}, 502)
        match = re.fullmatch(r"/m/api/history/([A-Za-z0-9_-]{1,80})/video", parsed.path)
        if match:
            try:
                return self.stream_history_video(match.group(1))
            except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError):
                return self.send_json({"ok": False, "error": "视频预览暂时不可用"}, 502)
        if parsed.path == "/m/api/overview":
            try:
                return self.send_json(self.overview())
            except (OSError, urllib.error.URLError, TimeoutError, ValueError, RuntimeError) as exc:
                return self.send_json({"ok": False, "error": f"无法读取小肥猴后台：{exc}"}, 502)
        return self.send_json({"ok": False, "error": "not found"}, 404)


def main():
    parser = argparse.ArgumentParser(description="H3-tela Studio mobile gateway")
    parser.add_argument("--host", default=os.environ.get("MOBILE_STUDIO_HOST", "127.0.0.1"),
                        help="绑定电脑上客户端可访问的明确 IPv4 地址；不要使用 0.0.0.0")
    parser.add_argument("--port", type=int, default=int(os.environ.get("MOBILE_STUDIO_PORT", "8788")))
    parser.add_argument("--upstream-port", type=int, default=int(os.environ.get("TELA_STUDIO_PORT", "8770")))
    args = parser.parse_args()

    token = os.environ.get("MOBILE_STUDIO_TOKEN", "")
    if len(token) < 32:
        print("请先设置环境变量 MOBILE_STUDIO_TOKEN（至少 32 个字符）。", file=sys.stderr)
        return 2
    try:
        address = ipaddress.ip_address(args.host)
    except ValueError:
        print("--host 必须是明确的 IPv4/IPv6 地址，不能是主机名。", file=sys.stderr)
        return 2
    if address.version != 4 or address.is_unspecified or address.is_multicast:
        print("--host 必须是明确的 IPv4 单播地址；请绑定电脑上客户端可访问的地址。", file=sys.stderr)
        return 2
    if not (1 <= args.port <= 65535 and 1 <= args.upstream_port <= 65535):
        print("端口必须在 1–65535 之间。", file=sys.stderr)
        return 2
    server = ThreadingHTTPServer((str(address), args.port), MobileHandler)
    server.mobile_token = token
    server.upstream = f"http://127.0.0.1:{args.upstream_port}"
    print(f"Mobile Studio 网关（HTTP）：http://{args.host}:{args.port}/mobile/")
    print("提供状态、模型、素材、历史、受限生成任务、上传和任务取消；不开放删除或设置修改。")
    print("如需 HTTPS，请在网关前使用现有反向代理终止 TLS；本服务本身只提供 HTTP。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
