"""Read-only Mobile Studio gateway for H3-tela Studio.

This first MVP deliberately exposes no mutation endpoints. It binds to one
explicit IP address (use the PC's WireGuard address for remote access), keeps
the original H3-tela server on 127.0.0.1, and requires a bearer token.
"""
from __future__ import annotations

import argparse
import hmac
import http.cookies
import re
import ipaddress
import json
import os
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
STATIC = HERE / "mobile"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/mobile/": ("index.html", "text/html; charset=utf-8"),
    "/mobile/index.html": ("index.html", "text/html; charset=utf-8"),
    "/mobile/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/mobile/style.css": ("style.css", "text/css; charset=utf-8"),
}
UPSTREAM_PATHS = {
    "status": "/api/status",
    "config": "/api/config",
    "inputs": "/api/inputs",
    "history": "/api/history",
}


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def primitive_map(value):
    if not isinstance(value, dict):
        return {}
    return {str(k): v for k, v in value.items()
            if isinstance(v, (str, int, float, bool)) or v is None}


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
        query = __import__("urllib.parse", fromlist=["urlencode"]).urlencode({"path": output})
        url = self.server.upstream + "/file?" + query
        headers = {"Accept": "video/*,application/octet-stream"}
        byte_range = self.headers.get("Range")
        if byte_range and re.fullmatch(r"bytes=\d*-\d*", byte_range):
            headers["Range"] = byte_range
        request = urllib.request.Request(url, headers=headers)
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

    def upstream_json(self, key):
        url = self.server.upstream + UPSTREAM_PATHS[key]
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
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
                    {k: item.get(k) for k in ("name", "rel", "gb", "bad")}
                    for item in checkpoints if isinstance(item, dict)
                ],
                "loras": [
                    {k: item.get(k) for k in ("name", "file", "mb")}
                    for item in loras if isinstance(item, dict)
                ],
            },
            "inputs": [
                {k: item.get(k) for k in ("name", "kind", "created")}
                for item in (inputs.get("items") or []) if isinstance(item, dict)
            ],
            "history": [
                {**{k: item.get(k) for k in
                    ("id", "tab", "status", "created_at", "finished_at", "star")},
                 "output_name": Path(str(item.get("out") or "")).name,
                 "has_video": Path(str(item.get("out") or "")).suffix.lower()
                             in {".mp4", ".webm", ".mov", ".mkv"}}
                for item in (history.get("items") or []) if isinstance(item, dict)
            ],
        }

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

        if parsed.path == "/m/api/health":
            cookie = ("MOBILE_STUDIO_SESSION=" + self.server.mobile_token +
                      "; HttpOnly; SameSite=Strict; Path=/m/api/; Max-Age=28800")
            return self.send_json({"ok": True, "gateway": "online"},
                                  extra_headers=(("Set-Cookie", cookie),))
        if parsed.path == "/m/api/logout":
            cookie = "MOBILE_STUDIO_SESSION=; HttpOnly; SameSite=Strict; Path=/m/api/; Max-Age=0"
            return self.send_json({"ok": True}, extra_headers=(("Set-Cookie", cookie),))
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
    parser = argparse.ArgumentParser(description="H3-tela Studio read-only mobile gateway")
    parser.add_argument("--host", default=os.environ.get("MOBILE_STUDIO_HOST", "127.0.0.1"),
                        help="绑定的单一 IP；远程使用时填写电脑的 WireGuard IP，不要使用 0.0.0.0")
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
        print("--host 必须是明确的 IPv4 单播地址；请绑定电脑的 WireGuard IPv4 地址。", file=sys.stderr)
        return 2
    if not (1 <= args.port <= 65535 and 1 <= args.upstream_port <= 65535):
        print("端口必须在 1–65535 之间。", file=sys.stderr)
        return 2

    server = ThreadingHTTPServer((str(address), args.port), MobileHandler)
    server.mobile_token = token
    server.upstream = f"http://127.0.0.1:{args.upstream_port}"
    print(f"Mobile Studio 只读网关：http://{args.host}:{args.port}/mobile/")
    print("仅提供状态、模型、素材和历史只读数据；没有生成、删除或设置接口。")
    print("请确保该 IP 是 WireGuard 接口地址，并在 Windows 防火墙中只允许 WireGuard 网络访问。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
