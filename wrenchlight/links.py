"""Ways of talking to the car.

* BmwFastTcpLink  - the adapter passes raw BMW-FAST telegrams over TCP, the
                    same bytes an INPA K+DCAN cable carries.
* ElmTcpLink      - the adapter speaks ELM327 AT commands over TCP (what
                    BimmerLink/BimmerCode use with generic WiFi dongles).
* SimLink         - an in-process simulated E70, for testing without a car.

Which of the first two the THOR adapter uses is not documented; the probe
(probe.py) finds out. Every link enforces the read-only guard below.
"""
from __future__ import annotations

import re
import socket
import threading
import time
from typing import Callable

from . import telegram as tg

# KWP2000 services allowed without an explicit write permission.
READ_ONLY_SERVICES = {
    0x1A,  # ReadEcuIdentification
    0x18,  # ReadDTCByStatus
    0x17,  # ReadStatusOfDTC
    0x21,  # ReadDataByLocalIdentifier
    0x22,  # ReadDataByCommonIdentifier
    0x3E,  # TesterPresent
}
CLEAR_SERVICE = 0x14  # ClearDiagnosticInformation - needs allow_clear=True
# Never allowed, whatever a function asks for: reflashing a module is out of scope.
ALWAYS_BLOCKED = {0x34, 0x35, 0x36, 0x37}  # RequestDownload/Upload, TransferData, TransferExit
OBD_READ_MODES = {0x01, 0x03, 0x06, 0x07, 0x09}  # Mode 04 (clear) deliberately absent

OBD_FUNCTIONAL = 0x33

LogFn = Callable[[str, str], None]


def is_report_state(payload: bytes) -> bool:
    """KWP $30 <local id> $01 is InputOutputControl "ReportCurrentState": it only reports a value
    (force sensor, motor current, window status) and drives nothing, so it counts as a read."""
    return len(payload) == 3 and payload[0] == 0x30 and payload[2] == 0x01


class GuardError(PermissionError):
    pass


class LinkError(IOError):
    pass


class Link:
    name = "link"

    def __init__(self, log: LogFn | None = None) -> None:
        self.log: LogFn = log or (lambda d, t: None)
        self.lock = threading.RLock()

    # public, guarded -----------------------------------------------------
    def kwp(self, target: int, payload: bytes, timeout: float = 2.0,
            allow_clear: bool = False, permit: frozenset[int] | None = None) -> bytes:
        """Send one request. Anything that isn't a read needs allow_clear (clearing faults)
        or a permit, which only a confirmed service function (service.py) hands over."""
        payload = bytes(payload)
        sid = payload[0]
        if sid in ALWAYS_BLOCKED:
            raise GuardError("Service 0x%02X (reprogramming) is never allowed" % sid)
        allowed = (sid in READ_ONLY_SERVICES or (sid == CLEAR_SERVICE and allow_clear)
                   or is_report_state(payload) or (permit is not None and sid in permit))
        if not allowed:
            raise GuardError("Service 0x%02X blocked by read-only guard" % sid)
        is_read = sid in READ_ONLY_SERVICES or is_report_state(payload)
        with self.lock:
            try:
                resp = self._kwp(target, payload, timeout)
                self.silent = 0
                return resp
            except TimeoutError:
                # A module that doesn't exist or is asleep times out, which is normal. But when
                # several different requests in a row get nothing, the adapter itself has usually
                # stopped passing traffic without closing the connection. Reconnect and ask once
                # more (reads only).
                if timeout >= 1.0:  # short timeouts are module scans, where silence is expected
                    self.silent = getattr(self, "silent", 0) + 1
                if not is_read or getattr(self, "silent", 0) < 3 or not self._reopen():
                    raise
                self.silent = 0
                self.log("info", "Nothing answered %s times in a row; reconnected to the adapter, asking again" % 3)
                return self._kwp(target, payload, timeout)
            except (OSError, LinkError) as e:
                # The THOR sometimes drops the TCP connection mid-session ("Broken pipe").
                # A read is safe to repeat, so reconnect once and ask again. Anything that
                # changes the car is never repeated automatically.
                if not is_read or not self._reopen():
                    raise
                self.log("info", "Connection dropped (%s); reconnected, asking again" % (e or type(e).__name__))
                return self._kwp(target, payload, timeout)

    def _reopen(self) -> bool:
        return False  # links that can reconnect override this

    def obd(self, payload: bytes, timeout: float = 1.0) -> list[bytes]:
        payload = bytes(payload)
        if payload[0] not in OBD_READ_MODES:
            raise GuardError("OBD mode 0x%02X blocked by read-only guard" % payload[0])
        with self.lock:
            try:
                return self._obd(payload, timeout)
            except (OSError, LinkError) as e:
                if isinstance(e, TimeoutError) or not self._reopen():
                    raise
                self.log("info", "Connection dropped (%s); reconnected, asking again" % (e or type(e).__name__))
                return self._obd(payload, timeout)

    def close(self) -> None:
        pass

    # implemented by subclasses ------------------------------------------
    def _kwp(self, target: int, payload: bytes, timeout: float) -> bytes:
        raise NotImplementedError

    def _obd(self, payload: bytes, timeout: float) -> list[bytes]:
        raise NotImplementedError


def _is_pending(resp: bytes, sid: int) -> bool:
    return len(resp) >= 3 and resp[0] == 0x7F and resp[1] == sid and resp[2] == 0x78


def answers(resp: bytes, sid: int) -> bool:
    """True when resp is a reply to service `sid`: positive (sid + 0x40) or negative (7F sid ..).
    KWP2000 (ISO 14230-3) rule. Anything else from the module, such as a late reply to an
    earlier request, must not be taken as the answer to this one."""
    if not resp:
        return False
    if resp[0] == 0x7F:
        return len(resp) >= 2 and resp[1] == sid
    return resp[0] == (sid + 0x40) & 0xFF


# ---------------------------------------------------------------------------
class SimLink(Link):
    name = "simulator"

    def __init__(self, car=None, log: LogFn | None = None) -> None:
        super().__init__(log)
        from .simulator import SimulatedE70
        self.car = car or SimulatedE70()

    def _kwp(self, target, payload, timeout):
        self.log("tx", tg.encode(target, payload).hex(" ").upper())
        resp = self.car.handle_kwp(target, payload)
        if resp is None:
            raise TimeoutError("no answer from 0x%02X" % target)
        self.log("rx", tg.encode(tg.TESTER, resp, target).hex(" ").upper())
        return resp

    def _obd(self, payload, timeout):
        self.log("tx", "OBD " + payload.hex(" ").upper())
        out = self.car.handle_obd(payload)
        for p in out:
            self.log("rx", "OBD " + p.hex(" ").upper())
        return out


# ---------------------------------------------------------------------------
class _TcpMixin:
    sock: socket.socket

    def _connect(self, host: str, port: int, timeout: float = 4.0) -> None:
        try:
            self.sock = socket.create_connection((host, port), timeout=timeout)
        except OSError as e:
            raise LinkError("Could not reach %s:%d (%s)" % (host, port, e)) from e
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def _recv(self, deadline: float) -> bytes:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return b""
        self.sock.settimeout(remaining)
        try:
            chunk = self.sock.recv(4096)
        except socket.timeout:
            return b""
        if not chunk:
            raise LinkError("adapter closed the connection")
        return chunk

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass

    def _reopen(self) -> bool:
        self.close()
        time.sleep(0.5)
        try:
            self._connect(self.host, self.port)
            self._after_reconnect()
        except Exception as e:  # noqa: BLE001
            self.log("info", "Reconnect failed: %s" % e)
            return False
        self.reconnects = getattr(self, "reconnects", 0) + 1
        return True

    def _after_reconnect(self) -> None:
        pass


class BmwFastTcpLink(_TcpMixin, Link):
    name = "bmw-fast"

    def __init__(self, host: str, port: int, log: LogFn | None = None) -> None:
        Link.__init__(self, log)
        self.host, self.port = host, port
        self._connect(host, port)
        self.dec = tg.StreamDecoder()

    def _after_reconnect(self) -> None:
        self.dec = tg.StreamDecoder()

    def _send(self, raw: bytes) -> None:
        self.log("tx", raw.hex(" ").upper())
        self.sock.sendall(raw)

    def _collect(self, deadline: float) -> list[tg.Telegram]:
        chunk = self._recv(deadline)
        tels = self.dec.feed(chunk) if chunk else []
        for t in tels:
            self.log("rx", t.hex())
        return tels

    def _kwp(self, target, payload, timeout):
        sent = tg.encode(target, payload)
        self._send(sent)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for t in self._collect(deadline):
                if t.source == tg.TESTER:  # echo of our own frame
                    continue
                if t.source != target or t.target != tg.TESTER:
                    continue
                if not answers(t.data, payload[0]):
                    self.log("info", "ignored a stray reply from 0x%02X" % target)
                    continue
                if _is_pending(t.data, payload[0]):
                    deadline = time.monotonic() + 5.0
                    continue
                return t.data
        self.log("info", "no answer from 0x%02X within %.1f s" % (target, timeout))
        raise TimeoutError("no answer from 0x%02X" % target)

    def _obd(self, payload, timeout):
        # A BMW-FAST-to-D-CAN adapter (the THOR in "BMW direct" mode) sends every telegram on CAN
        # 0x6F1 with the target as the first byte. The old functional request to 0x33 therefore
        # went nowhere: the engine computer only answers OBD on 0x7DF, and the adapter has no way
        # to put it there. Asking the engine computer (0x12) directly is the one form that can
        # work; whether its BMW diagnostic address accepts OBD Mode 01 is checked once per
        # connection by Diagnostics, which falls back to BMW's own reads (dme.py) if not.
        sent = tg.encode(0x12, payload)
        self._send(sent)
        out: list[bytes] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for t in self._collect(deadline):
                if t.source == 0x12 and t.target == tg.TESTER and t.data and t.data[0] in (payload[0] + 0x40, 0x7F):
                    if t.data[0] == 0x7F:
                        return out
                    out.append(t.data)
                    deadline = min(deadline, time.monotonic() + 0.15)
        return out


class ElmTcpLink(_TcpMixin, Link):
    """ELM327-compatible adapter. BMW modules are reached with ISO-TP using
    BMW's extended addressing: tester sends on CAN ID 0x6F1 with the module
    address as the first data byte; the module answers on 0x600 + address.
    """

    name = "elm327"
    _HEX = re.compile(r"^[0-9A-F]+$")

    def __init__(self, host: str, port: int, log: LogFn | None = None) -> None:
        Link.__init__(self, log)
        self.host, self.port = host, port
        self._connect(host, port)
        self.mode: tuple | None = None
        self.version = ""
        self._init()

    def _after_reconnect(self) -> None:
        self.mode = None
        self._init()

    # -- low level -------------------------------------------------------
    def cmd(self, text: str, timeout: float = 2.0) -> list[str]:
        self.log("tx", text)
        self.sock.sendall((text + "\r").encode("ascii"))
        buf = b""
        deadline = time.monotonic() + timeout
        while b">" not in buf:
            chunk = self._recv(deadline)
            if not chunk:
                break
            buf += chunk
        text_out = buf.decode("ascii", "replace").replace(">", "")
        lines = [ln.strip() for ln in re.split(r"[\r\n]+", text_out) if ln.strip()]
        for ln in lines:
            self.log("rx", ln)
        return lines

    def _init(self) -> None:
        lines = self.cmd("ATZ", 3.0)
        self.version = next((ln for ln in lines if "ELM" in ln.upper()), "")
        for c in ("ATE0", "ATL0", "ATS0", "ATSP6", "ATST32"):
            self.cmd(c)

    def _set_mode(self, mode: tuple) -> None:
        if self.mode == mode:
            return
        if mode[0] == "bmw":
            target = mode[1]
            for c in ("ATCAF0", "ATH1", "ATSH6F1", "ATCRA6%02X" % target):
                self.cmd(c)
        else:
            for c in ("ATAR", "ATCAF1", "ATH0", "ATSH7DF"):
                self.cmd(c)
        self.mode = mode

    def _frames(self, lines: list[str]) -> list[bytes]:
        out = []
        for ln in lines:
            s = ln.replace(" ", "").upper()
            # 11-bit header (3 hex digits) followed by whole data bytes
            if not self._HEX.match(s) or len(s) < 5 or len(s) % 2 == 0:
                continue
            out.append(bytes.fromhex(s[3:]))
        return out

    def _send_frame(self, data: bytes, timeout: float) -> list[bytes]:
        return self._frames(self.cmd(data.hex().upper(), timeout))

    # -- BMW over ISO-TP with extended addressing -------------------------
    def _kwp(self, target, payload, timeout):
        self._set_mode(("bmw", target))
        n = len(payload)
        if n <= 6:
            frames = self._send_frame(bytes([target, n]) + payload, timeout)
        else:
            frames = self._send_frame(bytes([target, 0x10 | (n >> 8), n & 0xFF]) + payload[:5], timeout)
            sent = 5
            seq = 1
            fc = next((f for f in frames if len(f) >= 2 and f[1] >> 4 == 3), None)
            if fc is None:
                raise TimeoutError("no flow control from 0x%02X" % target)
            frames = []
            while sent < n:
                chunk = payload[sent:sent + 6]
                frames = self._send_frame(bytes([target, 0x20 | (seq & 0x0F)]) + chunk, timeout)
                sent += len(chunk)
                seq += 1
        deadline = time.monotonic() + timeout
        while True:
            resp = self._reassemble(target, frames, deadline)
            if resp is None:
                raise TimeoutError("no answer from 0x%02X" % target)
            if _is_pending(resp, payload[0]):
                deadline = time.monotonic() + 5.0
                frames = self._wait_more(deadline)
                continue
            return resp

    def _wait_more(self, deadline: float) -> list[bytes]:
        # After a "response pending" the ELM may already be back at its prompt;
        # read whatever else the module sends before the deadline.
        lines = []
        buf = b""
        while time.monotonic() < deadline:
            chunk = self._recv(min(deadline, time.monotonic() + 0.5))
            if not chunk:
                break
            buf += chunk
        if buf:
            lines = [ln.strip() for ln in re.split(r"[\r\n>]+", buf.decode("ascii", "replace")) if ln.strip()]
            for ln in lines:
                self.log("rx", ln)
        return self._frames(lines)

    def _reassemble(self, target: int, frames: list[bytes], deadline: float) -> bytes | None:
        frames = [f for f in frames if f and f[0] == tg.TESTER]
        if not frames:
            return None
        first = frames[0]
        kind = first[1] >> 4
        if kind == 0:
            return first[2:2 + (first[1] & 0x0F)]
        if kind != 1:
            return None
        total = ((first[1] & 0x0F) << 8) | first[2]
        data = bytearray(first[3:])
        rest = frames[1:]
        if len(data) < total and not rest:
            rest = self._send_frame(bytes([target, 0x30, 0x00, 0x00]), max(0.5, deadline - time.monotonic()))
            rest = [f for f in rest if f and f[0] == tg.TESTER]
        for f in rest:
            if f[1] >> 4 == 2:
                data.extend(f[2:])
        if len(data) < total:
            raise LinkError("incomplete multi-frame answer (%d of %d bytes)" % (len(data), total))
        return bytes(data[:total])

    # -- generic OBD-II ----------------------------------------------------
    def _obd(self, payload, timeout):
        self._set_mode(("obd",))
        lines = self.cmd(payload.hex().upper(), timeout)
        out: list[bytes] = []
        multi = bytearray()
        for ln in lines:
            s = ln.replace(" ", "").upper()
            m = re.match(r"^([0-9A-F]):([0-9A-F]+)$", s)
            if m:
                multi.extend(bytes.fromhex(m.group(2)))
            elif self._HEX.match(s) and len(s) % 2 == 0 and len(s) >= 4:
                out.append(bytes.fromhex(s))
        if multi:
            out.append(bytes(multi))
        return [p for p in out if p and p[0] == payload[0] + 0x40]
