#!/usr/bin/env python3
"""
Gate bridge: lets the phone app open the gate.

Why this exists: the gate is controlled over a WebSocket on the local network
(ws://192.168.x.x). A phone browser can't talk to it directly (it can't log in
with the right Origin, and https pages may not open ws:// connections). So this
program runs on a computer at the center, and does exactly what the hotkey script
does whenever the app asks it to:

    1. connect to the gate WebSocket with the right Origin
    2. log in
    3. send ManualReleaseCheckpoint twice

It also serves the app itself, so phones on the same Wi-Fi can open
http://<this-computer's-IP>:8787/ and add it to their home screen.

Setup:
    pip install websocket-client
    copy config.example.json to config.json and fill it in
    python gate_bridge.py

The gate password lives only in config.json on this computer. Never commit it.
"""

import hmac
import json
import mimetypes
import secrets
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import websocket  # pip install websocket-client

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent
CONFIG_FILE = HERE / "config.json"

# Only these files of the app are served. Everything else (config.json above
# all) is never sent to anyone.
APP_FILES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/app.js": "app.js",
    "/style.css": "style.css",
    "/sw.js": "sw.js",
    "/manifest.webmanifest": "manifest.webmanifest",
    "/icons/icon-192.png": "icons/icon-192.png",
    "/icons/icon-512.png": "icons/icon-512.png",
    "/icons/icon-512-maskable.png": "icons/icon-512-maskable.png",
    "/icons/apple-touch-icon.png": "icons/apple-touch-icon.png",
}
mimetypes.add_type("application/manifest+json", ".webmanifest")

_gate_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def load_config():
    if not CONFIG_FILE.exists():
        sys.exit(f"Missing {CONFIG_FILE}\nCopy config.example.json to config.json and fill it in.")
    cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    for field in ("ws_url", "origin", "user", "password", "checkpoint_id"):
        if not cfg.get(field):
            sys.exit(f"config.json: '{field}' is empty")
    if not cfg.get("app_key"):
        # First start: make a random key the app must send, and save it.
        cfg["app_key"] = secrets.token_urlsafe(18)
        CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        print("Made a new app key and saved it in config.json.")
    cfg.setdefault("port", 8787)
    cfg.setdefault("timeout_sec", 6)
    cfg.setdefault("double_release_delay_sec", 0.1)
    cfg.setdefault("allowed_origins", ["https://kkinnit-o8.github.io"])
    return cfg


# ---------------------------------------------------------------------------
# Talking to the gate (same steps as the hotkey script)
# ---------------------------------------------------------------------------

def ws_id(n):
    now = time.time()
    ms = int((now % 1) * 1000)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now))
    return f"{n}@{stamp}.{ms:03d}Z"


def recv_until(ws, match_id, match_type, timeout_sec):
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        ws.settimeout(max(0.1, deadline - time.time()))
        try:
            raw = ws.recv()
        except Exception:
            return None
        try:
            msg = json.loads(raw)
        except Exception:
            continue
        if msg.get("Id") == match_id and msg.get("Type") == match_type:
            return msg
    return None


def send_release(ws, n, cfg):
    release_id = ws_id(n)
    ws.send(json.dumps({
        "Id": release_id,
        "Msg": {"CheckpointId": cfg["checkpoint_id"]},
        "Type": "ManualReleaseCheckpoint",
    }))
    resp = recv_until(ws, release_id, "ManualReleaseCheckpoint", cfg["timeout_sec"])
    return bool(resp and resp.get("Msg") is True)


def connect_and_login(cfg):
    """Connect to the gate system and log in. Returns the socket, or None if refused."""
    ws = websocket.create_connection(cfg["ws_url"], timeout=cfg["timeout_sec"],
                                     origin=cfg["origin"])
    login_id = ws_id(1)
    ws.send(json.dumps({
        "Id": login_id,
        "Msg": {"User": cfg["user"], "Password": cfg["password"],
                "TransmitPreviousEvents": False},
        "Type": "Login",
    }))
    login = recv_until(ws, login_id, "Login", cfg["timeout_sec"])
    if not login or login.get("Msg") is not True:
        ws.close()
        return None
    return ws


def open_gate(cfg):
    """Returns (http_status, result_dict)."""
    if not _gate_lock.acquire(blocking=False):
        return 409, {"ok": False, "message": "Already busy"}
    try:
        ws = connect_and_login(cfg)
        if ws is None:
            return 502, {"ok": False, "message": "Gate login rejected or timed out"}
        try:
            ok1 = send_release(ws, 2, cfg)
            time.sleep(cfg["double_release_delay_sec"])
            ok2 = send_release(ws, 3, cfg)
        finally:
            ws.close()

        confirmed = int(ok1) + int(ok2)
        if confirmed == 0:
            return 502, {"ok": False, "confirmed": 0, "message": "Release not confirmed"}
        return 200, {"ok": True, "confirmed": confirmed,
                     "message": "Gate opened" if confirmed == 2 else "Only one release confirmed"}
    except Exception as e:
        return 502, {"ok": False, "message": f"Could not reach the gate: {e}"}
    finally:
        _gate_lock.release()


def close_gate(cfg):
    """Send the close command from config.json ("close_type" and "close_msg").

    The close command isn't in the original hotkey script, so it has to be copied
    from the gate's web page first (see the README). Returns (http_status, result).
    """
    close_type = cfg.get("close_type")
    if not close_type:
        return 501, {"ok": False, "message": "Close command not set up (close_type in config.json)"}
    if not _gate_lock.acquire(blocking=False):
        return 409, {"ok": False, "message": "Already busy"}
    try:
        ws = connect_and_login(cfg)
        if ws is None:
            return 502, {"ok": False, "message": "Gate login rejected or timed out"}
        try:
            # Fill in {checkpoint_id} wherever it appears in the copied message.
            msg = json.loads(json.dumps(cfg.get("close_msg", {}))
                             .replace("{checkpoint_id}", cfg["checkpoint_id"]))
            close_id = ws_id(2)
            ws.send(json.dumps({"Id": close_id, "Msg": msg, "Type": close_type}))
            resp = recv_until(ws, close_id, close_type, cfg["timeout_sec"])
        finally:
            ws.close()
        if resp and resp.get("Msg") is True:
            return 200, {"ok": True, "message": "Gate closing"}
        return 502, {"ok": False, "message": "Close not confirmed"}
    except Exception as e:
        return 502, {"ok": False, "message": f"Could not reach the gate: {e}"}
    finally:
        _gate_lock.release()


# ---------------------------------------------------------------------------
# Web server for the phone
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    cfg = None  # set in main()

    def log_message(self, fmt, *args):
        print(f"{time.strftime('%H:%M:%S')} {self.client_address[0]} {fmt % args}")

    def cors_headers(self):
        origin = self.headers.get("Origin")
        if origin and origin in self.cfg["allowed_origins"]:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def send_json(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.cors_headers()
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):  # browser's permission check before a cross-site POST
        self.send_response(204)
        self.cors_headers()
        self.send_header("Access-Control-Allow-Methods", "POST")
        self.send_header("Access-Control-Allow-Headers", "X-Gate-Key, Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_POST(self):
        if self.path != "/open":
            return self.send_json(404, {"ok": False, "message": "Not found"})
        key = self.headers.get("X-Gate-Key", "")
        if not hmac.compare_digest(key.encode(), self.cfg["app_key"].encode()):
            time.sleep(1)  # slow down guessing
            return self.send_json(401, {"ok": False, "message": "Wrong app key"})
        status, result = open_gate(self.cfg)
        print("  ->", result["message"])
        self.send_json(status, result)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        name = APP_FILES.get(path)
        if not name:
            return self.send_json(404, {"ok": False, "message": "Not found"})
        data = (APP_DIR / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # sends nothing, just picks the LAN interface
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    cfg = load_config()
    if "--test" in sys.argv:  # open the gate once from this computer and quit
        status, result = open_gate(cfg)
        print(result["message"])
        sys.exit(0 if result["ok"] else 1)

    Handler.cfg = cfg
    server = ThreadingHTTPServer(("0.0.0.0", cfg["port"]), Handler)
    print(f"Gate bridge running. On a phone on the same Wi-Fi, open:\n"
          f"    http://{local_ip()}:{cfg['port']}/\n"
          f"In the app, add a gate with method 'Gate bridge', that address, and the app key:\n"
          f"    {cfg['app_key']}\n"
          f"Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
