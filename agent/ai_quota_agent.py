#!/usr/bin/env python3
"""Local aggregate-only companion for the ESPP4-A AI quota dashboard."""

import argparse
import json
from pathlib import Path
import re
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


IDS = ("openai", "anthropic", "google")
HOST = re.compile(r"[a-zA-Z0-9._-]{1,31}")
STALE_SECONDS = 600
INTERVAL = 60
MIN_INTERVAL = 15
DISCOVERY_PORT = 8766
MAX_BYTES = 4096


def demo_providers(now):
    """Illustrative values. The provider APIs are never called in demo mode."""
    def meter(label, used, seconds, value=""):
        return {"label": label, "used": used, "reset": now + seconds, "value": value}

    return [
        {"id": "openai", "plan": "ChatGPT Plus", "status": "live",
         "updated": now - 120, "message": "演示额度，API 预算为每月 50 美元",
         "meters": [meter("5 小时窗口", 34, 11520), meter("每周", 61, 187200),
                    meter("本月 API 花费", 25, 1900800, "$12.40 / $50")]},
        {"id": "anthropic", "plan": "Claude Max", "status": "live",
         "updated": now - 60, "message": "演示额度，今日 API 花费 $4.75",
         "meters": [meter("5 小时窗口", 87, 2880), meter("每周", 42, 432000),
                    meter("本月 API 花费", -1, 1900800, "$86.12")]},
        {"id": "google", "plan": "Gemini API", "status": "live",
         "updated": now - 300, "message": "演示请求量，不含 Gemini App 订阅",
         "meters": [meter("今日请求", 18, 29580, "176 / 1000")]},
    ]


def _text(s, length):
    if not isinstance(s, str) or not s.isprintable() or len(s.encode("utf-8")) > length:
        raise ValueError("invalid display text")
    return s.strip()


def _integer(n, minimum=0, maximum=0xffffffff):
    if type(n) is not int or not minimum <= n <= maximum:
        raise ValueError("invalid meter field")
    return n


def _meter(item):
    label = _text(item["label"], 39)
    value = _text(item.get("value", ""), 47)
    used = _integer(item["used"], -1, 100)
    if not label or (used == -1 and not value):
        raise ValueError("missing meter text")
    return {"label": label, "used": used, "reset": _integer(item.get("reset", 0)),
            "value": value}


def _empty(provider, status="missing", message="未配置"):
    return {"id": provider, "plan": "", "status": status, "updated": 0,
            "message": message, "meters": []}


def _provider(item, now):
    status = item["status"]
    if status not in ("live", "stale", "error", "missing"):
        raise ValueError("invalid provider state")
    updated = _integer(item.get("updated", 0), 0, now)
    meters = item.get("meters", [])
    if not isinstance(meters, list) or len(meters) > 3:
        raise ValueError("invalid meter count")
    if status in ("live", "stale"):
        if not updated or not meters:
            raise ValueError("missing source time or meters")
        meters = [_meter(m) for m in meters]
        if now - updated > STALE_SECONDS or all(0 < m["reset"] <= now for m in meters):
            status = "stale"
    else:
        meters = []
    # Explicit allowlist. Never serialize the upstream record or an exception.
    return {"id": item["id"], "plan": _text(item.get("plan", ""), 47),
            "status": status, "updated": updated,
            "message": _text(item.get("message", ""), 95),
            "meters": meters}


def _project(providers, now):
    if not isinstance(providers, list):
        return [_empty(p, "error", "数据格式错误") for p in IDS]
    result = []
    for name in IDS:
        records = [p for p in providers if isinstance(p, dict) and p.get("id") == name]
        try:
            if len(records) > 1:
                raise ValueError("duplicate provider")
            result.append(_provider(records[0], now) if records else _empty(name))
        except (TypeError, ValueError, KeyError, AttributeError):
            result.append(_empty(name, "error", "数据格式错误"))
    return result


def encode_board(host, providers, now, demo=False):
    """Return the exact UTF-8 wire payload, with a fresh age check on every read."""
    if not HOST.fullmatch(host):
        raise ValueError("invalid host name")
    obj = {"version": 1, "host": host, "now": _integer(now), "demo": bool(demo),
           "providers": _project(providers, now)}
    blob = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(blob) > MAX_BYTES:
        obj["providers"] = [_empty(p, "error", "数据过长") for p in IDS]
        blob = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return blob


def file_providers(path):
    if not path.is_file():
        raise ValueError("aggregate file missing")
    with path.open("rb") as source:
        data = source.read(65537)
    if len(data) > 65536:
        raise ValueError("aggregate file too large")
    obj = json.loads(data.decode("utf-8-sig"))
    if obj.get("demo", False) is not False:
        raise ValueError("demo data is only available in --demo mode")
    records = obj["providers"]
    if not isinstance(records, list):
        raise ValueError("expected providers array")
    return records


def live_providers(now):
    # Keep the demo and file reader usable without any CLI or provider module.
    if __package__:
        from .sources import collect
    else:
        from sources import collect
    return collect(now)


class Cache:
    """One background collector. Readers never wait for a CLI or file operation."""

    def __init__(self, source, host, demo=False):
        self.source, self.host, self.demo = source, host, demo
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.providers = [_empty(p, "missing", "等待首次采集") for p in IDS]
        self.last_start = -float("inf")
        self.busy = False
        self.thread = threading.Thread(target=self._run, daemon=True)

    def read(self):
        with self.lock:
            providers = self.providers
        return encode_board(self.host, providers, int(time.time()), self.demo)

    def request_refresh(self):
        with self.lock:
            if self.busy or self.wake.is_set() or time.monotonic() - self.last_start < MIN_INTERVAL:
                return False
            self.wake.set()
            return True

    def refresh(self):
        with self.lock:
            self.wake.clear()
            self.busy = True
            self.last_start = time.monotonic()
        now = int(time.time())
        try:
            records = _project(self.source(now), int(time.time()))
        except Exception:
            # Source exceptions can contain private filenames or request details.
            records = [_empty(p, "error", "采集失败，请检查电脑端设置") for p in IDS]
        with self.lock:
            self.providers = records
            self.busy = False

    def _run(self):
        while not self.stop.is_set():
            if self.last_start != -float("inf"):
                self.wake.wait(INTERVAL)
            if not self.stop.is_set():
                self.refresh()

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.thread.is_alive():
            self.thread.join(timeout=1)


class Handler(BaseHTTPRequestHandler):
    server_version = "P4-AIQ/1"
    sys_version = ""

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path not in ("/board", "/refresh"):
            self.send_error(404)
            return
        if self.path == "/refresh":
            self.server.cache.request_refresh()
        data = self.server.cache.read()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Server(HTTPServer):
    def __init__(self, address, cache):
        self.cache = cache
        super().__init__(address, Handler)

    def get_request(self):
        stream, addr = super().get_request()
        stream.settimeout(3)
        return stream, addr


def beacon(port, host):
    if not HOST.fullmatch(host):
        raise ValueError("invalid host name")
    return f"P4-AIQ/1 {_integer(port, 1, 65535)} {host}".encode("ascii")


def announce(port, host, stop):
    data = beacon(port, host)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        while not stop.is_set():
            try:
                sock.sendto(data, ("255.255.255.255", DISCOVERY_PORT))
            except OSError:
                # Manual IP entry remains available when broadcasts are blocked.
                pass
            stop.wait(5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="simulated data only")
    mode.add_argument("--live", action="store_true", help="enable configured local sources")
    mode.add_argument("--file", type=Path, help="read an aggregate-only JSON file")
    parser.add_argument("--host-name", default="P4-PC", help="display name, e.g. WORK-PC")
    parser.add_argument("--port", type=int, default=8765, help="HTTP port (default 8765)")
    parser.add_argument("--lan", action="store_true", help="serve unencrypted data on the LAN and advertise over UDP")
    parser.add_argument("--once", action="store_true", help="print one snapshot and exit without listening")
    args = parser.parse_args()
    if not HOST.fullmatch(args.host_name) or not 1 <= args.port <= 65535:
        parser.error("host name must match [a-zA-Z0-9._-]{1,31}, port must be 1..65535")
    if args.demo:
        source = demo_providers
    elif args.file:
        def source(_now):
            return file_providers(args.file)
    else:
        source = live_providers
    cache = Cache(source, args.host_name, args.demo)
    if args.once:
        cache.refresh()
        sys.stdout.buffer.write(cache.read() + b"\n")
        return
    address = "0.0.0.0" if args.lan else "127.0.0.1"
    with Server((address, args.port), cache) as server:
        if not args.live:
            cache.refresh()
        cache.thread.start()
        if args.lan:
            threading.Thread(target=announce, args=(args.port, args.host_name, cache.stop), daemon=True).start()
        print(f"P4-AIQ {args.host_name} listening on {address}:{args.port} (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            cache.close()


if __name__ == "__main__":
    main()
