"""Loopback only. Submit two integer ticks to the fixed native experiment."""
import argparse
import json
import re
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from dependencies import ROOT
from frontend import ENTRY, frontend
from native import PROGRAM
from policy import choice
from replay import integer, capture, encode
from showcase import local_film


def byte_range(header, length):
    """Single, inclusive byte range. Safari also probes the first two bytes."""
    if header is None:
        return 0, length - 1
    found = re.fullmatch(r"bytes=(\d{0,16})-(\d{0,16})", header)
    if not found or not any(found.groups()):
        raise ValueError("Invalid byte range")
    a, b = found.groups()
    first = int(a) if a else max(length-int(b), 0)
    last = min(length-1, int(b)) if a and b else length-1
    if first > last or first >= length:
        raise ValueError("Out of range")
    return first, last


def run_pair(data):
    if not isinstance(data, dict) or set(data) != {"seed", "ticks"}:
        raise ValueError("request")
    seed = integer(data["seed"], 0, 2**32-1)
    times = data["ticks"]
    if type(times) is not list or len(times) != 2:
        raise ValueError("two times required")
    policies = []
    for i, tick in enumerate(times):
        integer(tick, 0, 11999)
        policies.append({"id": f"at-{i}", "label": f"{tick/100:g} 秒投放", "actions": [[tick, 0, 2, 6]]})
    policies.append({"id": "hold", "label": "不投放", "actions": []})
    selected, path, _ = choice(seed)
    policies.append(selected)
    pack = capture({"seed": seed, "stride": 10, "limit": 12000, "policies": policies})
    pack["runs"][-1]["decision"] = {"t": 900, "path": path}
    return encode(pack)


class Handler(BaseHTTPRequestHandler):
    @property
    def origin(self):
        return f"http://127.0.0.1:{self.server.server_port}"

    def reply(self, status, body=b"", mime="text/plain; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                         "connect-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def send_film(self, head=False):
        if self.headers.get("Sec-Fetch-Site") not in {None, "none", "same-origin"}:
            return self.reply(403)
        path = self.server.film
        if not path or path.is_symlink() or not path.is_file():
            return self.reply(404)
        length = path.stat().st_size
        header = self.headers.get("Range")
        try:
            start, end = byte_range(header, length)
        except ValueError:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{length}")
            self.end_headers()
            return
        self.send_response(206 if header else 200)
        if header:
            self.send_header("Content-Range", f"bytes {start}-{end}/{length}")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(end-start+1))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        if head:
            return
        try:
            with path.open("rb") as stream:
                stream.seek(start)
                remaining = end-start+1
                while remaining:
                    data = stream.read(min(remaining, 256*1024))
                    if not data:
                        return
                    self.wfile.write(data)
                    remaining -= len(data)
        except (BrokenPipeError, ConnectionResetError):
            pass  # Normal for a seek in the video player.

    def do_HEAD(self):
        if "http://"+self.headers.get("Host", "") != self.origin:
            return self.reply(403)
        if self.path == "/match.mp4":
            return self.send_film(head=True)
        self.reply(404)

    def do_GET(self):
        if "http://"+self.headers.get("Host", "") != self.origin:
            return self.reply(403)
        if self.path == "/favicon.ico":
            return self.reply(204)
        if self.path == "/match.mp4":
            return self.send_film()
        if self.path not in ["/", "/replay.html"]:
            return self.reply(404)
        extras = b' data-film="true"' if self.server.film else b''
        doc = ENTRY.read_bytes().replace(
            b'<html lang="zh-CN">', b'<html lang="zh-CN" data-local="true"'+extras+b'>', 1)
        self.reply(200, doc, "text/html; charset=utf-8")

    def do_POST(self):
        if self.path != "/api/paired":
            return self.reply(404)
        if "http://"+self.headers.get("Host", "") != self.origin or self.headers.get("Origin") != self.origin:
            return self.reply(403)
        if self.headers.get_content_type() != "application/json":
            return self.reply(415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 512:
                return self.reply(413)
            self.connection.settimeout(5)
            result = run_pair(json.loads(self.rfile.read(size)))
        except (ValueError, TypeError, RecursionError, TimeoutError):
            return self.reply(400, b"Invalid trial input")
        except (RuntimeError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            return self.reply(500, b"Native simulation failed")
        self.reply(200, result, "application/json")


def make_server(port=0, film=None):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.film = film
    return server


def outdated():
    if not PROGRAM.is_file() or not ENTRY.is_file():
        return True
    return any(p.stat().st_mtime > ENTRY.stat().st_mtime
               for folder in ["scripts", "playground", "native", "benchmarks", "examples"]
               for p in (ROOT / folder).iterdir() if p.is_file())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--port", type=int, default=0)
    args = ap.parse_args()
    if outdated():
        frontend()
    with make_server(args.port, local_film()) as http:
        url = f"http://127.0.0.1:{http.server_port}/"
        print(f"Garden Hub  {url}", flush=True)
        print("在终端按 Ctrl+C 停止本机对照。", flush=True)
        if args.open:
            webbrowser.open(url + ("#movie" if http.film else ""))
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
