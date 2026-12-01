"""Local web server: serves the UI and a small JSON API on 127.0.0.1 only."""
from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import __version__, probe as probe_mod
from .licence import Licence, LicenceError
from .diag import DiagError, Diagnostics
from .links import BmwFastTcpLink, ElmTcpLink, GuardError, LinkError, SimLink

WEB = os.path.join(os.path.dirname(__file__), "web")
LICENCE: Licence | None = None
OPEN_PATHS = ("/", "/index.html", "/api/licence", "/api/licence/activate", "/api/licence/deactivate")


def licence() -> Licence:
    global LICENCE
    if LICENCE is None:
        LICENCE = Licence()
    return LICENCE


class Unlicensed(Exception):
    pass


class State:
    def __init__(self) -> None:
        self.link = None
        self.diag: Diagnostics | None = None
        self.log: deque = deque(maxlen=600)
        self.seq = 0
        self.lock = threading.Lock()
        self.scan_progress = (0, 0)

    def add_log(self, direction: str, text: str) -> None:
        with self.lock:
            self.seq += 1
            self.log.append({"n": self.seq, "t": time.strftime("%H:%M:%S"), "d": direction, "text": text})

    def connect(self, mode: str, host: str, port: int) -> dict:
        self.disconnect()
        if mode == "simulator":
            link = SimLink(log=self.add_log)
        elif mode == "bmw-fast":
            link = BmwFastTcpLink(host, port, log=self.add_log)
        elif mode == "elm327":
            link = ElmTcpLink(host, port, log=self.add_log)
        else:
            raise ValueError("unknown mode %r" % mode)
        self.link, self.diag = link, Diagnostics(link)
        self.add_log("info", "Connected: %s %s" % (mode, "" if mode == "simulator" else "%s:%d" % (host, port)))
        return self.status()

    def disconnect(self) -> None:
        if self.link:
            self.link.close()
            self.add_log("info", "Disconnected")
        self.link, self.diag = None, None

    def status(self) -> dict:
        return {"connected": self.link is not None, "mode": self.link.name if self.link else None,
                "version": __version__}


STATE = State()


class Handler(BaseHTTPRequestHandler):
    server_version = "Wrenchlight/" + __version__

    def log_message(self, *a) -> None:  # keep the terminal quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json")

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n) or b"{}")

    def _need_diag(self) -> Diagnostics:
        if not STATE.diag:
            raise LinkError("Not connected")
        return STATE.diag

    def _gate(self, path: str) -> None:
        if path not in OPEN_PATHS and not licence().licensed:
            raise Unlicensed("Wrenchlight needs a licence key. Open the Licence screen to enter one.")

    def do_GET(self) -> None:
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            self._gate(u.path)
            if u.path == "/api/licence":
                return self._json(licence().status())
            if u.path in ("/", "/index.html"):
                with open(os.path.join(WEB, "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if u.path == "/api/status":
                return self._json(STATE.status())
            if u.path == "/api/log":
                after = int(q.get("after", ["0"])[0])
                return self._json([e for e in list(STATE.log) if e["n"] > after])
            if u.path == "/api/faults":
                addr = int(q["addr"][0], 16)
                return self._json({"faults": self._need_diag().read_faults(addr)})
            if u.path == "/api/obd-faults":
                return self._json({"faults": self._need_diag().obd_faults()})
            if u.path == "/api/live":
                keys = q.get("keys", [""])[0]
                return self._json({"values": self._need_diag().live(keys.split(",") if keys else None,
                                                                   q.get("all", ["0"])[0] == "1")})
            if u.path == "/api/misfires":
                return self._json(self._need_diag().misfires())
            if u.path == "/api/scan-progress":
                d, t = STATE.scan_progress
                return self._json({"done": d, "total": t})
            self._json({"error": "not found"}, 404)
        except Exception as e:  # noqa: BLE001 - surface every failure to the UI
            self._fail(e)

    def do_POST(self) -> None:
        u = urlparse(self.path)
        try:
            self._gate(u.path)
            b = self._body()
            if u.path == "/api/licence/activate":
                return self._json(licence().activate(str(b.get("key", ""))))
            if u.path == "/api/licence/deactivate":
                STATE.disconnect()
                licence().deactivate()
                return self._json(licence().status())
            if u.path == "/api/connect":
                return self._json(STATE.connect(b.get("mode", "simulator"), b.get("host", ""),
                                                int(b.get("port") or 0)))
            if u.path == "/api/disconnect":
                STATE.disconnect()
                return self._json(STATE.status())
            if u.path == "/api/scan":
                STATE.scan_progress = (0, 0)
                found = self._need_diag().scan(bool(b.get("full")),
                                               lambda d, t: setattr(STATE, "scan_progress", (d, t)))
                return self._json({"modules": found})
            if u.path == "/api/clear":
                if b.get("confirm") != "CLEAR":
                    return self._json({"error": "Clearing needs confirmation"}, 400)
                addr = int(b["addr"], 16)
                STATE.add_log("info", "User confirmed clearing faults in module %02X" % addr)
                self._need_diag().clear_faults(addr)
                return self._json({"ok": True})
            if u.path == "/api/probe":
                hosts = [h.strip() for h in (b.get("hosts") or "").split(",") if h.strip()] or None
                r = probe_mod.probe(hosts, log=lambda s: STATE.add_log("probe", s))
                return self._json(r)
            self._json({"error": "not found"}, 404)
        except Exception as e:  # noqa: BLE001
            self._fail(e)

    def _fail(self, e: Exception) -> None:
        kind = {GuardError: 403, LinkError: 502, TimeoutError: 504, DiagError: 422,
                Unlicensed: 402, LicenceError: 400}.get(type(e), 500)
        STATE.add_log("error", "%s: %s" % (type(e).__name__, e))
        self._json({"error": str(e) or type(e).__name__}, kind)


def serve(port: int = 8765) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    return httpd
