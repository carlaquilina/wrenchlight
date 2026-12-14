"""Local web server: serves the UI and a small JSON API on 127.0.0.1 only."""
from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import __version__, backup as backup_mod, battery, bmwjobs, checkup, dtc, guide, probe as probe_mod, reports, service, share, systems
from .licence import Licence, LicenceError
from .diag import DiagError, Diagnostics
from .links import BmwFastTcpLink, ElmTcpLink, GuardError, LinkError, SimLink

WEB = os.path.join(os.path.dirname(__file__), "web")
LICENCE: Licence | None = None
LAST_REQUEST = time.monotonic()  # the Mac app quits after a long idle spell
OPEN_PATHS = ("/", "/index.html", "/api/hello", "/api/licence", "/api/licence/activate", "/api/licence/deactivate")
# The website may ask "is Wrenchlight running here?" (GET /api/hello) and nothing else.
SITE_ORIGINS = ("https://wrenchlight.tekwagon.com",)
LOCAL_HOSTS = ("127.0.0.1", "localhost")


def licence() -> Licence:
    global LICENCE
    if LICENCE is None:
        LICENCE = Licence()
    return LICENCE


class Unlicensed(Exception):
    pass


LOG_DIR = os.path.expanduser("~/Wrenchlight/logs")


def _prune_logs(keep: int = 40) -> None:
    try:
        names = sorted(n for n in os.listdir(LOG_DIR) if n.startswith("session-"))
        for n in names[:-keep]:
            os.remove(os.path.join(LOG_DIR, n))
    except OSError:
        pass


class State:
    def __init__(self) -> None:
        self.link = None
        self.diag: Diagnostics | None = None
        self.log: deque = deque(maxlen=600)
        self.seq = 0
        self.lock = threading.Lock()
        self.scan_progress = (0, 0)
        self.runner = None
        self.log_file = None
        self.log_path = None

    def add_log(self, direction: str, text: str) -> None:
        now = time.time()
        with self.lock:
            self.seq += 1
            self.log.append({"n": self.seq, "t": time.strftime("%H:%M:%S"), "d": direction, "text": text})
            # Every session is also written to a file, so a car test leaves a record to send back
            # later (the THOR's WiFi has no internet). Milliseconds show how long each answer took.
            try:
                if self.log_file is None:
                    os.makedirs(LOG_DIR, exist_ok=True)
                    self.log_path = os.path.join(LOG_DIR, "session-%s.txt" % time.strftime("%Y%m%d-%H%M%S"))
                    self.log_file = open(self.log_path, "a", encoding="utf-8", buffering=1)
                    self.log_file.write("Wrenchlight %s session log\n" % __version__)
                    _prune_logs()
                self.log_file.write("%s.%03d  %-5s %s\n" % (time.strftime("%H:%M:%S", time.localtime(now)),
                                                           int(now * 1000) % 1000, direction, text))
            except OSError:
                pass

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
        self.runner = service.Runner(self.diag, self.add_log)
        self.add_log("info", "Connected: %s %s" % (mode, "" if mode == "simulator" else "%s:%d" % (host, port)))
        return self.status()

    def disconnect(self) -> None:
        if self.link:
            self.link.close()
            self.add_log("info", "Disconnected")
        self.link, self.diag, self.runner = None, None, None
        with self.lock:
            if self.log_file is not None:
                try:
                    self.log_file.close()
                except OSError:
                    pass
                self.log_file = None  # the next connection starts a new file

    def status(self) -> dict:
        return {"connected": self.link is not None, "mode": self.link.name if self.link else None,
                "version": __version__, "reconnects": getattr(self.link, "reconnects", 0) if self.link else 0,
                "log_file": self.log_path}


STATE = State()


class Handler(BaseHTTPRequestHandler):
    server_version = "Wrenchlight/" + __version__

    def log_message(self, *a) -> None:  # keep the terminal quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        origin = self.headers.get("Origin", "")
        if origin in SITE_ORIGINS and urlparse(self.path).path == "/api/hello":
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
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

    def _foreign(self, path: str) -> bool:
        """Blocks other websites (and DNS-rebinding tricks) from driving the local API."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        if host not in LOCAL_HOSTS:
            return True
        origin = self.headers.get("Origin")
        if not origin:
            return False
        local = urlparse(origin).hostname in LOCAL_HOSTS
        return not local and not (origin in SITE_ORIGINS and path == "/api/hello" and self.command == "GET")

    def do_OPTIONS(self) -> None:
        # Preflight from the website for /api/hello only (Chrome's local-network checks).
        origin = self.headers.get("Origin", "")
        self.send_response(204 if origin in SITE_ORIGINS and urlparse(self.path).path == "/api/hello" else 403)
        if origin in SITE_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Allow-Local-Network", "true")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _gate(self, path: str) -> None:
        if path not in OPEN_PATHS and not licence().licensed:
            raise Unlicensed("Wrenchlight needs a licence key. Open the Licence screen to enter one.")

    def do_GET(self) -> None:
        global LAST_REQUEST
        LAST_REQUEST = time.monotonic()
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if self._foreign(u.path):
                return self._json({"error": "forbidden"}, 403)
            self._gate(u.path)
            if u.path == "/api/hello":
                st = licence().status()
                return self._json({"app": "wrenchlight", "version": __version__, "licensed": st["licensed"]})
            if u.path == "/api/licence":
                return self._json(licence().status())
            if u.path == "/api/share":
                return self._json(share.SHARE.status())
            if u.path in ("/", "/index.html"):
                with open(os.path.join(WEB, "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if u.path == "/api/status":
                return self._json(STATE.status())
            if u.path == "/api/log":
                after = int(q.get("after", ["0"])[0])
                return self._json([e for e in list(STATE.log) if e["n"] > after])
            if u.path == "/api/log/file":
                return self._json({"path": STATE.log_path, "dir": LOG_DIR})
            if u.path == "/api/faults":
                addr = int(q["addr"][0], 16)
                return self._json({"faults": self._need_diag().read_faults(addr)})
            if u.path == "/api/obd-faults":
                return self._json({"faults": self._need_diag().obd_faults()})
            if u.path == "/api/live":
                keys = q.get("keys", [""])[0]
                return self._json(self._need_diag().live(keys.split(",") if keys else None,
                                                         q.get("all", ["0"])[0] == "1"))
            if u.path == "/api/system-live":
                return self._json(systems.live(self._need_diag().link, q.get("system", [""])[0],
                                                q.get("full", ["1"])[0] != "0"))
            if u.path == "/api/misfires":
                return self._json(self._need_diag().misfires())
            if u.path == "/api/service":
                if not STATE.runner:
                    return self._json({"functions": [f.to_dict() for f in service.FUNCTIONS]})
                return self._json({"functions": STATE.runner.catalogue()})
            if u.path == "/api/readings":
                return self._json({"readings": bmwjobs.readings()})
            if u.path == "/api/module-reads":
                return self._json(bmwjobs.module_reads())
            if u.path == "/api/reports":
                return self._json({"reports": reports.listing()})
            if u.path == "/api/report":
                return self._json(reports.load(q.get("id", [""])[0]))
            if u.path == "/api/notes":
                return self._json({"notes": dtc.load_notes()})
            if u.path == "/api/scan-progress":
                d, t = STATE.scan_progress
                return self._json({"done": d, "total": t})
            self._json({"error": "not found"}, 404)
        except Exception as e:  # noqa: BLE001 - surface every failure to the UI
            self._fail(e)

    def do_POST(self) -> None:
        u = urlparse(self.path)
        try:
            if self._foreign(u.path) or "application/json" not in (self.headers.get("Content-Type") or ""):
                return self._json({"error": "forbidden"}, 403)
            self._gate(u.path)
            b = self._body()
            if u.path == "/api/licence/activate":
                return self._json(licence().activate(str(b.get("key", ""))))
            if u.path == "/api/licence/deactivate":
                STATE.disconnect()
                licence().deactivate()
                return self._json(licence().status())
            if u.path == "/api/share":
                if b.get("on"):
                    share.SHARE.start(RemoteHandler)
                else:
                    share.SHARE.stop()
                return self._json(share.SHARE.status())
            if u.path == "/api/autoconnect":
                r = guide.auto_connect(STATE, log=lambda m: STATE.add_log("probe", m))
                r["status"] = STATE.status()
                return self._json(r)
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
            if u.path == "/api/service/check":
                self._need_diag()
                return self._json(STATE.runner.check(str(b.get("key", ""))))
            if u.path == "/api/service/run":
                self._need_diag()
                return self._json(STATE.runner.run(str(b.get("key", "")), str(b.get("confirm", ""))))
            if u.path == "/api/backup":
                STATE.scan_progress = (0, 0)
                r = backup_mod.back_up(self._need_diag(), lambda d, t: setattr(STATE, "scan_progress", (d, t)))
                STATE.add_log("info", "Whole-car backup saved: %s (%d modules, %d coding blocks)"
                              % (r["path"], r["modules"], r["coding_blocks"]))
                return self._json(r)
            if u.path == "/api/checkup":
                STATE.scan_progress = (0, 0)
                r = checkup.run(self._need_diag(), STATE.link.name,
                                lambda d, t: setattr(STATE, "scan_progress", (d, t)))
                STATE.add_log("info", "Car check: %d of %d answered, saved %s" % (r["ok"], r["total"], r["saved"]))
                r["log_file"] = STATE.log_path
                return self._json(r)
            if u.path == "/api/battery/save":
                r = systems.save_battery_test(b.get("test"))
                STATE.add_log("info", "Battery drain test saved: %s (%d samples)" % (r["path"], r["samples"]))
                return self._json(r)
            if u.path == "/api/battery/history":
                km = b.get("fitted_km")
                r = battery.history(self._need_diag().link, int(km) if str(km or "").isdigit() else None)
                STATE.add_log("info", "Battery history read: %s" % (r["saved"]))
                return self._json(r)
            if u.path == "/api/readings/read":
                diag = self._need_diag()
                r = bmwjobs.run_read(diag.link, str(b.get("key", "")))
                STATE.add_log("info", "Reading %s: %s" % (r["key"], r.get("reply") or r.get("error")))
                return self._json(r)
            if u.path == "/api/module-reads/read":
                r = bmwjobs.run_module_read(self._need_diag().link, str(b.get("sgbd", "")), str(b.get("job", "")))
                STATE.add_log("info", "Reading %s %s: %s" % (r["sgbd"], r["job"], r.get("reply") or r.get("error")))
                return self._json(r)
            if u.path == "/api/reports/save":
                r = reports.save(b.get("report"))
                STATE.add_log("info", "Scan report saved: %s (%d faults)" % (r["id"], r["faults"]))
                return self._json(r)
            if u.path == "/api/reports/delete":
                reports.delete(str(b.get("id", "")))
                return self._json({"ok": True})
            if u.path == "/api/notes":
                return self._json({"notes": reports.set_note(str(b.get("key", "")), str(b.get("text", "")))})
            if u.path == "/api/probe":
                hosts = [h.strip() for h in (b.get("hosts") or "").split(",") if h.strip()] or None
                r = probe_mod.probe(hosts, log=lambda s: STATE.add_log("probe", s))
                return self._json(r)
            self._json({"error": "not found"}, 404)
        except Exception as e:  # noqa: BLE001
            self._fail(e)

    def _fail(self, e: Exception) -> None:
        kind = {GuardError: 403, LinkError: 502, TimeoutError: 504, DiagError: 422,
                Unlicensed: 402, LicenceError: 400, service.ServiceError: 409, reports.ReportError: 400,
                bmwjobs.ReadError: 400}.get(type(e), 500)
        STATE.add_log("error", "%s: %s" % (type(e).__name__, e))
        self._json({"error": str(e) or type(e).__name__}, kind)


class RemoteHandler(Handler):
    """Viewers on the WiFi (iPad, phone). They need the PIN once, then a cookie."""

    def _foreign(self, path: str) -> bool:
        if not share.is_ip_host(self.headers.get("Host")):
            return True  # only reachable by IP address, which stops DNS-rebinding tricks
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            return True
        # Viewers watch; anything that changes the car only runs from the main device.
        changes_car = self.command == "POST" and (path.startswith("/api/service/") or path == "/api/clear"
                                                   or path.startswith("/api/readings/")
                                                   or path.startswith("/api/module-reads/")
                                                   or path == "/api/backup")
        changes_car = changes_car or path in ("/api/battery/save", "/api/battery/history", "/api/checkup")
        # Viewers can read saved reports but not delete them or change the notes on this device.
        changes_files = self.command == "POST" and path in ("/api/reports/delete", "/api/notes")
        return path.startswith("/api/share") or path.startswith("/api/licence/") or changes_car or changes_files

    def _viewer_ok(self) -> bool:
        return share.SHARE.allowed(self.headers.get("Cookie"))

    def do_GET(self) -> None:
        if not self._viewer_ok():
            return self._send(200, share.pin_page(), "text/html; charset=utf-8")
        super().do_GET()

    def do_POST(self) -> None:
        if urlparse(self.path).path == "/view/pin":
            n = int(self.headers.get("Content-Length") or 0)
            form = dict(p.split("=", 1) for p in self.rfile.read(min(n, 200)).decode().split("&") if "=" in p)
            token = share.SHARE.try_pin(form.get("pin", ""))
            if not token:
                return self._send(200, share.pin_page("That PIN isn't right. Check it on the main device."),
                                  "text/html; charset=utf-8")
            self.send_response(303)
            self.send_header("Set-Cookie", "%s=%s; Path=/; HttpOnly; SameSite=Strict" % (share.COOKIE, token))
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if not self._viewer_ok():
            return self._json({"error": "Enter the PIN first"}, 403)
        super().do_POST()


def serve(port: int = 8765) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    return httpd
