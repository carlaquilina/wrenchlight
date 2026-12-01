"""Let an iPad or phone on the same WiFi open Wrenchlight in its browser.

Off by default. When switched on, a second web server listens on the WiFi (port 8766).
A viewer must type the 6-digit PIN shown on this device once; the browser then keeps a
cookie. Five wrong PINs lock it for a minute. Switching sharing off forgets every viewer.
"""
from __future__ import annotations

import html
import ipaddress
import os
import secrets
import socket
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

PORT = 8766
COOKIE = "wl_view"


class Share:
    def __init__(self) -> None:
        self.httpd: ThreadingHTTPServer | None = None
        self.pin = ""
        self.tokens: set[str] = set()
        self.fails = 0
        self.locked_until = 0.0
        self.lock = threading.Lock()

    @property
    def on(self) -> bool:
        return self.httpd is not None

    def start(self, handler_cls, port: int | None = None) -> None:
        if self.httpd:
            return
        self.pin = "%06d" % secrets.randbelow(1_000_000)
        self.tokens = set()
        httpd = ThreadingHTTPServer(("0.0.0.0", PORT if port is None else port), handler_cls)
        httpd.daemon_threads = True
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.httpd = httpd

    def stop(self) -> None:
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
        self.httpd, self.pin, self.tokens = None, "", set()

    def status(self) -> dict:
        port = self.httpd.server_address[1] if self.httpd else PORT
        return {"on": self.on, "pin": self.pin if self.on else "",
                "urls": ["http://%s:%d/" % (ip, port) for ip in local_ips()] if self.on else []}

    def try_pin(self, pin: str) -> str | None:
        with self.lock:
            if time.monotonic() < self.locked_until:
                return None
            if self.on and secrets.compare_digest(str(pin).strip(), self.pin):
                self.fails = 0
                token = secrets.token_urlsafe(24)
                self.tokens.add(token)
                return token
            self.fails += 1
            if self.fails >= 5:
                self.fails, self.locked_until = 0, time.monotonic() + 60
            return None

    def allowed(self, cookie_header: str | None) -> bool:
        for part in (cookie_header or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE and v in self.tokens:
                return True
        return False


def local_ips() -> list[str]:
    """This device's addresses on its networks (WiFi first), skipping loopback."""
    ips: list[str] = []
    for probe in ("192.168.4.1", "10.255.255.255", "8.8.8.8"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((probe, 9))  # no packet is sent for UDP connect
            ip = s.getsockname()[0]
            s.close()
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
        except OSError:
            pass
    return ips


def is_ip_host(host_header: str | None) -> bool:
    host = urlparse("//" + (host_header or "")).hostname or ""
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def pin_page(error: str = "") -> bytes:
    with open(os.path.join(os.path.dirname(__file__), "web", "pin.html"), encoding="utf-8") as f:
        return f.read().replace("{error}", html.escape(error)).encode()


SHARE = Share()
