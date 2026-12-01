"""Licence keys.

A key bought through Polar is activated once, online, through the
Wrenchlight site. The site answers with a pass signed by the seller's private
key. The app checks that signature offline with the public key below, so it
keeps working in the car on the adapter's WiFi. When the device is online and
the pass is more than a week old, the app quietly fetches a fresh one; a
refunded or disabled key stops getting passes, and a pass lasts 90 days.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import ssl
import subprocess
import time
import urllib.error
import urllib.request
import uuid

BASE_URL = os.environ.get("WRENCHLIGHT_LICENCE_URL", "https://wrenchlight.tekwagon.com")
BUY_URL = os.environ.get("WRENCHLIGHT_BUY_URL", "https://buy.polar.sh/polar_cl_JcQhNTosU0MEFBA8BPvrAFzjnFg9h2DcmGzat4MRNe4")
DIR = os.path.expanduser("~/Wrenchlight")
FILE = os.path.join(DIR, "licence.json")
REFRESH_AFTER = 7 * 86400

# RSA-2048 public key (PKCS#1 v1.5, SHA-256)
PUB_N = int("ac9e9e67d5b5e05d5cbcd01aaa63165bf5ce28a1c7e675d83b1db71ffbef2d5ce9b86efedb4d8d5df9deaba61f55c785f39842170bc9514ed6caf81af4336f13f1155887acb18d1266a3a9c379491dfc7f3b42c3095e91e9ebf93b5caa1c4da9bb639c2d724cc33584b94bf4338b164e5b1e94ab85176add25abf18fbaf8e2de05f663cb2bc95e1a8dc6ca2fdd4498af17840969f9143dad2bd3422a412b8ea0042730391c68f0a3bb09f974e4fc797ba137eb436862aaf466238da44609a25ef79afa1ec68ce2c6e9575a77e24516a5306027ff8e72322f2f34619ca4d587ff5d4400b030aed541b571a6286f54a35d8dec6c6dc56e9eb39854a085dcf53d9f", 16)
PUB_E = 65537
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


class LicenceError(Exception):
    def __init__(self, msg: str, revoked: bool = False) -> None:
        super().__init__(msg)
        self.revoked = revoked


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def rsa_verify(message: bytes, sig: bytes, n: int = PUB_N, e: int = PUB_E) -> bool:
    k = (n.bit_length() + 7) // 8
    if len(sig) != k:
        return False
    em = pow(int.from_bytes(sig, "big"), e, n).to_bytes(k, "big")
    t = _SHA256_PREFIX + hashlib.sha256(message).digest()
    expected = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return em == expected


def check_pass(token: str, device: str, key: str, now: float | None = None) -> dict:
    """Returns the pass payload if it is genuine, for this device and key, and not expired."""
    try:
        head, sig = token.split(".")
        payload = json.loads(_b64d(head))
    except Exception as e:  # noqa: BLE001
        raise LicenceError("The saved licence is damaged. Activate again.") from e
    if not rsa_verify(head.encode(), _b64d(sig)):
        raise LicenceError("The saved licence isn't genuine. Activate again.")
    if payload.get("d") != device:
        raise LicenceError("This licence was activated on another device.")
    if payload.get("k") != hashlib.sha256(key.strip().encode()).hexdigest()[:32]:
        raise LicenceError("The saved licence doesn't match the key.")
    if (now or time.time()) > payload.get("exp", 0):
        raise LicenceError("The licence needs a quick online check. Connect to the internet and open Wrenchlight.")
    return payload


def device_id() -> str:
    raw = ""
    try:
        if platform.system() == "Darwin":
            out = subprocess.check_output(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], text=True, timeout=5)
            for line in out.splitlines():
                if "IOPlatformUUID" in line:
                    raw = line.split("=")[-1].strip().strip('"')
    except Exception:  # noqa: BLE001
        raw = ""
    if not raw:
        path = os.path.join(DIR, "device-id")
        try:
            raw = open(path).read().strip()
        except OSError:
            raw = uuid.uuid4().hex
            os.makedirs(DIR, exist_ok=True)
            with open(path, "w") as f:
                f.write(raw)
    return hashlib.sha256(("wrenchlight:" + raw).encode()).hexdigest()[:32]


_CTX = None


def _ssl_context() -> ssl.SSLContext:
    """Trusted certificates for HTTPS. A bundled Python (the Mac app) may ship without any,
    so fall back to certifi if present, then to the system list macOS keeps at /etc/ssl/cert.pem."""
    global _CTX
    if _CTX is None:
        ctx = ssl.create_default_context()
        if not ctx.cert_store_stats().get("x509_ca"):
            try:
                import certifi  # type: ignore
                ctx.load_verify_locations(certifi.where())
            except Exception:  # noqa: BLE001
                for path in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
                    if os.path.exists(path):
                        ctx.load_verify_locations(path)
                        break
        _CTX = ctx
    return _CTX


def _post(path: str, body: dict, timeout: float = 12) -> dict:
    req = urllib.request.Request(BASE_URL + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read())
        except Exception:  # noqa: BLE001
            j = {}
        raise LicenceError(j.get("error") or "The licence server said no (HTTP %d)." % e.code,
                           revoked=bool(j.get("revoked"))) from e
    except (urllib.error.URLError, OSError) as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, ssl.SSLError):
            raise LicenceError("Couldn't make a secure connection to the licence server (%s). "
                               "Check the Mac's date and time are right, then try again." % reason) from e
        raise LicenceError("Can't reach the licence server. Activation needs internet once; "
                           "connect to your normal WiFi and try again.") from e


class Licence:
    def __init__(self, path: str = FILE) -> None:
        self.path = path
        self.device = device_id()
        self.data: dict = {}
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f)

    def status(self) -> dict:
        if not self.data.get("pass"):
            return {"licensed": False, "reason": "No licence key entered yet.", "buy_url": BUY_URL}
        try:
            p = check_pass(self.data["pass"], self.device, self.data.get("key", ""))
        except LicenceError as e:
            return {"licensed": False, "reason": str(e), "buy_url": BUY_URL}
        return {"licensed": True, "email": p.get("e", ""), "expires": p["exp"],
                "key_hint": "…" + self.data.get("key", "")[-4:], "buy_url": BUY_URL}

    @property
    def licensed(self) -> bool:
        return self.status()["licensed"]

    def activate(self, key: str) -> dict:
        key = key.strip()
        r = _post("/api/activate", {"key": key, "device": self.device, "name": platform.node()[:40] or "Mac"})
        check_pass(r["pass"], self.device, key)
        self.data = {"key": key, "instance": r["instance"], "pass": r["pass"]}
        self._save()
        return self.status()

    def refresh(self, force: bool = False) -> None:
        """Best effort: called at start-up; silent when offline."""
        if not self.data.get("pass"):
            return
        try:
            iat = json.loads(_b64d(self.data["pass"].split(".")[0])).get("iat", 0)
        except Exception:  # noqa: BLE001
            iat = 0
        if not force and time.time() - iat < REFRESH_AFTER:
            return
        try:
            r = _post("/api/refresh", {"key": self.data["key"], "device": self.device,
                                       "instance": self.data.get("instance", "")}, timeout=6)
            check_pass(r["pass"], self.device, self.data["key"])
            self.data["pass"] = r["pass"]
            self._save()
        except LicenceError as e:
            if e.revoked:
                self.data.pop("pass", None)
                self._save()

    def deactivate(self) -> None:
        if self.data.get("key") and self.data.get("instance"):
            _post("/api/deactivate", {"key": self.data["key"], "instance": self.data["instance"]})
        self.data = {}
        self._save()
