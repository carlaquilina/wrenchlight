"""A simulated E70 4.8i, so the app can be tried and tested without a car.

Run a fake adapter on this Mac:
    python3 -m wrenchlight.simulator --mode bmw-fast --port 35000
    python3 -m wrenchlight.simulator --mode elm327   --port 35001
"""
from __future__ import annotations

import argparse
import math
import socket
import socketserver
import threading
import time

from . import telegram as tg


class SimEcu:
    def __init__(self, address: int, part: str, faults: list[tuple[int, int]]) -> None:
        self.address = address
        self.part = part
        self.faults = list(faults)

    def ident(self) -> bytes:
        # 5A 80 + 7-digit BMW part number in ASCII + filler, loosely modelled
        return bytes([0x5A, 0x80]) + b"0000" + self.part.encode() + b"\x01\x02\x03"


class SimulatedE70:
    def __init__(self) -> None:
        self.t0 = time.monotonic()
        self.ecus = {
            0x12: SimEcu(0x12, "7568412", [(0x2A82, 0x60), (0x29E0, 0x20)]),  # DME
            0x18: SimEcu(0x18, "7572633", []),                                 # EGS
            0x29: SimEcu(0x29, "6780120", [(0x5E20, 0x20)]),                   # DSC
            0x40: SimEcu(0x40, "6943835", []),                                 # CAS
            0x60: SimEcu(0x60, "9187066", []),                                 # KOMBI
            0x72: SimEcu(0x72, "6981467", [(0xA6B4, 0x60)]),                   # FRM
            0x78: SimEcu(0x78, "9195470", []),                                 # IHKA
            0x38: SimEcu(0x38, "6788520", []),                                 # EHC
            0x20: SimEcu(0x20, "6781580", []),                                 # RDC
        }
        self.obd_codes = [(0x01, 0x71), (0x03, 0x03)]  # P0171, P0303
        self.odometer = 182_346
        self.battery_regs = [121_050, 64_310, 0, 0, 0]  # km at the last five registrations (none recently)

    def _pm1(self) -> bytes:
        """PM_INFO_1 laid out in BMW's result order (see battery.py); synthetic values."""
        w = lambda v: bytes([v >> 8 & 0xFF, v & 0xFF])  # noqa: E731
        km = [self.odometer - d * 37 for d in range(6)]
        body = bytes([1]) + w(400) + w(30000) + w(29600) + b"".join(w(h) for h in (210, 640, 1200, 3100, 900))
        body += b"".join(w(m // 5) for m in (2000, 90000, 160000, 30000, 100))
        body += b"".join(w(k // 10) for k in km) + b"".join(w(k // 10) for k in self.battery_regs) + w(1400)
        return body + bytes(8) + b"".join(w(n) for n in (0, 2, 11, 0, 0, 0))

    def _dme_values(self) -> bytes:
        """STATUS_MESSWERTE (22 40 00) laid out as n62_tue2's BETRIEBSWTAB says (see dme.py)."""
        t = time.monotonic() - self.t0
        rpm = 700 + 1800 * (0.5 + 0.5 * math.sin(t / 3))
        a = bytearray(47)
        a[0:3] = b"\x62\x40\x00"
        w = lambda i, v: a.__setitem__(slice(i, i + 2), int(v).to_bytes(2, "big"))  # noqa: E731
        w(3, 2.9 / 0.008)
        w(5, 1.02 / 0.000030517578125); w(7, 0.98 / 0.000030517578125)
        a[9] = int(max(0, (rpm - 800) / 30) / 1.25)
        w(10, rpm / 0.25)
        a[12] = 70
        w(13, 1205); w(15, 1102)
        a[17] = int((25 + 48) / 0.75); a[18] = int((min(92, 20 + t * 2) + 48) / 0.75)
        a[19] = 16
        a[20] = int(4 / 0.392156)
        w(21, rpm / 40 / 0.1)
        w(23, 12 / 0.0015259)
        a[25] = 148  # 13.94 V
        w(26, 0.74 / 0.0048828)
        a[28] = int((80 + 48) / 0.75)
        a[45] = 160; a[46] = 158
        return bytes(a)

    def _rdc_wheel(self, slot: int) -> bytes:
        pressures = (3.45, 3.43, 3.71, 3.70)  # absolute bar
        d = bytearray(21)
        d[0:4] = (0x1A2B3C00 + slot).to_bytes(4, "big")
        d[4] = slot
        d[5] = round(pressures[slot] / 0.025)
        d[6] = 14 + slot
        d[7] = round(3.4 / 0.025)
        d[8:10] = (412).to_bytes(2, "big")
        d[10] = 96
        d[11:13] = (180).to_bytes(2, "big")
        d[13:15] = (64).to_bytes(2, "big")
        return bytes([0x61, 0x30 + slot]) + bytes(d)

    def _extra(self, target: int, payload: bytes) -> bytes | None:
        p = bytes(payload)
        if target == 0x12 and p == bytes([0x22, 0x40, 0x00]):
            return self._dme_values()
        if target == 0x12 and p == bytes([0x30, 0x0E, 0x01]):
            return bytes([0x70, 0x0E, 0x01, 150]) + (int((min(105, 20 + (time.monotonic() - self.t0) * 1.5)) * 10)).to_bytes(2, "big") + bytes([0x1F, 0x40])
        if target == 0x12 and p == bytes([0x22, 0x40, 0x2B]):
            return bytes([0x62, 0x40, 0x2B, int((18 + 48) / 0.75)]) + int((12.62 - 6) / 0.00025).to_bytes(2, "big") + int((-2.4 + 200) / 0.08).to_bytes(2, "big")
        if target == 0x12 and p[:1] == b"\x01":
            return bytes([0x7F, 0x01, 0x11])  # a BMW diagnostic address doesn't do OBD Mode 01
        if target == 0x38 and p == bytes([0x21, 0xC0]):
            return bytes([0x61, 0xC0]) + b"".join(int(v).to_bytes(2, "big") for v in (412, 409, 12450, 2310, 2296))
        if target == 0x20 and len(p) == 2 and p[0] == 0x21 and 0x30 <= p[1] <= 0x33:
            return self._rdc_wheel(p[1] - 0x30)
        if target == 0x20 and p == bytes([0x21, 0x36]):
            return bytes([0x61, 0x36, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 1, 0, 0]) + (433).to_bytes(2, "big")
        if target == 0x12 and p == bytes([0x22, 0x40, 0x22]):
            return bytes([0x62, 0x40, 0x22]) + self._pm1()
        if target == 0x12 and p == bytes([0x22, 0x40, 0x23]):
            return bytes([0x62, 0x40, 0x23, 80, 0xEC, 140, 14, 3]) + bytes(12) + bytes([70] * 6) + bytes([62] * 6) + bytes(6)
        if target == 0x12 and p == bytes([0x31, 0x30, 0x00, 0x10, 0x00]):
            self.battery_regs = [self.odometer] + self.battery_regs[:4]
            return bytes([0x71, 0x30])
        if target == 0x60 and p == bytes([0x21, 0x0B]):
            return bytes([0x61, 0x0B, self.odometer >> 16, self.odometer >> 8 & 0xFF, self.odometer & 0xFF, 0x01])
        if p[:1] in (b"\x21", b"\x22") and target in (0x12, 0x60):
            return bytes([p[0] + 0x40]) + p[1:] + bytes([0x00, 0x00])
        if p[:1] in (b"\x30", b"\x31", b"\x32"):
            return bytes([p[0] + 0x40]) + p[1:2]
        return None

    # -- BMW KWP2000 ------------------------------------------------------
    def handle_kwp(self, target: int, payload: bytes) -> bytes | None:
        ecu = self.ecus.get(target)
        if ecu is None or not payload:
            return None
        sid = payload[0]
        if sid == 0x1A:
            return ecu.ident()
        if sid == 0x3E:
            return bytes([0x7E])
        if sid == 0x18:
            body = b"".join(bytes([c >> 8, c & 0xFF, s]) for c, s in ecu.faults)
            return bytes([0x58, len(ecu.faults)]) + body
        if sid == 0x14:
            ecu.faults.clear()
            return bytes([0x54]) + payload[1:3]
        extra = self._extra(target, payload)
        if extra is not None:
            return extra
        return bytes([0x7F, sid, 0x11])  # serviceNotSupported

    # -- OBD-II -------------------------------------------------------------
    def _values(self) -> dict[int, bytes]:
        t = time.monotonic() - self.t0
        rpm = 700 + 1800 * (0.5 + 0.5 * math.sin(t / 3))
        coolant = min(92, 20 + t * 2)
        tp = int(20 + 60 * (0.5 + 0.5 * math.sin(t / 3)))
        r = int(rpm * 4)
        return {
            0x0C: bytes([r >> 8, r & 0xFF]),
            0x05: bytes([int(coolant + 40)]),
            0x0F: bytes([65]),
            0x0D: bytes([int(max(0, (rpm - 800) / 30))]),
            0x04: bytes([tp]),
            0x11: bytes([tp]),
            0x10: (lambda m: bytes([m >> 8, m & 0xFF]))(int(rpm / 4 * 100 / 10)),
            0x0E: bytes([int((12 + 64) * 2)]),
            0x06: bytes([130]), 0x07: bytes([138]),
            0x08: bytes([126]), 0x09: bytes([131]),
            0x42: bytes([0x36, 0x6E]),  # 13.934 V
            0x5C: bytes([int(min(105, 20 + t * 1.5) + 40)]),
            0x46: bytes([58]),
            0x2F: bytes([140]),
            0x49: bytes([tp // 2]),
            0x24: bytes([0x80, 0x00, 0x00, 0x00]),
            0x28: bytes([0x7F, 0x00, 0x00, 0x00]),
            0x15: bytes([140, 0xFF]),
            0x19: bytes([150, 0xFF]),
            0x1F: bytes([0, int(t) % 256]),
            0x31: bytes([0x01, 0xF4]),
            0x30: bytes([12]),
        }

    def _support(self, base: int) -> bytes | None:
        pids = set(self._values()) | {0x20, 0x40}
        if base > 0x40:
            return None
        bits = 0
        for p in pids:
            if base < p <= base + 32:
                bits |= 1 << (32 - (p - base))
        return bits.to_bytes(4, "big")

    # misfire counts per cylinder (cylinder 5 has a few)
    MISFIRES = {1: (0, 0), 2: (0, 0), 3: (0, 1), 4: (0, 0), 5: (7, 4), 6: (0, 0), 7: (0, 0), 8: (1, 0)}

    def handle_obd(self, payload: bytes) -> list[bytes]:
        mode = payload[0]
        if mode == 0x01 and len(payload) >= 2 and payload[1] in (0x00, 0x20, 0x40, 0x60):
            v = self._support(payload[1])
            return [bytes([0x41, payload[1]]) + v] if v else []
        if mode == 0x06 and len(payload) >= 2 and 0xA2 <= payload[1] <= 0xA9:
            recent, avg = self.MISFIRES[payload[1] - 0xA1]
            rec = lambda tid, v: bytes([payload[1], tid, 0x24, v >> 8, v & 0xFF, 0, 0, 0xFF, 0xFF])  # noqa: E731
            return [bytes([0x46]) + rec(0x0B, avg) + rec(0x0C, recent)]
        if mode == 0x01 and len(payload) >= 2:
            v = self._values().get(payload[1])
            return [bytes([0x41, payload[1]]) + v] if v else []
        if mode == 0x03:
            body = b"".join(bytes(p) for p in self.obd_codes)
            return [bytes([0x43, len(self.obd_codes)]) + body]
        return []


# ---------------------------------------------------------------------------
# Fake adapters on TCP
class _Handler(socketserver.BaseRequestHandler):
    car: SimulatedE70

    def handle(self) -> None:
        if self.server.mode == "bmw-fast":
            self._bmw_fast()
        else:
            self._elm()

    def _bmw_fast(self) -> None:
        dec = tg.StreamDecoder()
        while True:
            chunk = self.request.recv(4096)
            if not chunk:
                return
            for t in dec.feed(chunk):
                if t.target == 0x33:
                    # A BMW-FAST-to-D-CAN adapter puts this on CAN 0x6F1 with 0x33 as the first byte,
                    # where nothing answers (the THOR on Carl's car, 2026-12-14). Only an adapter
                    # started with obd_functional=True (tests) answers it.
                    if getattr(self.server, "obd_functional", False):
                        for p in self.server.car.handle_obd(t.data):
                            self.request.sendall(tg.encode(tg.TESTER, p, 0x12))
                    continue
                resp = self.server.car.handle_kwp(t.target, t.data)
                if resp is not None:
                    self.request.sendall(tg.encode(tg.TESTER, resp, t.target))

    # --- ELM327 emulation (only what ElmTcpLink uses) ---------------------
    def _elm(self) -> None:
        st = {"caf": True, "h": False, "s": True, "e": True, "sh": "7DF", "cra": None}
        pending: dict = {"rx": None}
        buf = b""
        while True:
            chunk = self.request.recv(4096)
            if not chunk:
                return
            buf += chunk
            while b"\r" in buf:
                line, buf = buf.split(b"\r", 1)
                cmd = line.decode("ascii", "replace").strip().upper().replace(" ", "")
                out = self._elm_cmd(cmd, st, pending)
                echo = (line.decode() + "\r") if st["e"] else ""
                self.request.sendall((echo + "\r".join(out) + "\r\r>").encode())

    def _fmt(self, st, header: str, data: bytes) -> str:
        sep = " " if st["s"] else ""
        h = (header + sep) if st["h"] else ""
        return h + sep.join("%02X" % b for b in data)

    def _elm_cmd(self, cmd: str, st: dict, pending: dict) -> list[str]:
        car = self.server.car
        if cmd.startswith("AT"):
            c = cmd[2:]
            if c == "Z":
                st.update(caf=True, h=False, s=True, e=True, sh="7DF", cra=None)
                return ["ELM327 v1.5 (simulated)"]
            if c in ("E0", "E1"):
                st["e"] = c == "E1"
            elif c in ("H0", "H1"):
                st["h"] = c == "H1"
            elif c in ("S0", "S1"):
                st["s"] = c == "S1"
            elif c in ("CAF0", "CAF1"):
                st["caf"] = c == "CAF1"
            elif c.startswith("SH"):
                st["sh"] = c[2:]
            elif c.startswith("CRA"):
                st["cra"] = c[3:]
            elif c == "AR":
                st["cra"] = None
            elif c == "I":
                return ["ELM327 v1.5 (simulated)"]
            return ["OK"]
        try:
            data = bytes.fromhex(cmd)
        except ValueError:
            return ["?"]
        if st["sh"] == "6F1" and not st["caf"]:
            return self._bmw_isotp(data, st, pending)
        if st["sh"] == "7DF":
            lines = []
            for p in car.handle_obd(data):
                if len(p) <= 7:
                    lines.append(self._fmt(st, "7E8", p))
                else:
                    lines.append("%03X" % len(p))
                    for i in range(0, len(p), 7):
                        lines.append("%d:%s" % (i // 7, " ".join("%02X" % b for b in p[i:i + 7])))
            return lines or ["NO DATA"]
        return ["NO DATA"]

    def _bmw_isotp(self, frame: bytes, st: dict, pending: dict) -> list[str]:
        car = self.server.car
        target, pci = frame[0], frame[1]
        hdr = "6%02X" % target
        kind = pci >> 4
        if kind == 3:  # flow control from tester: send remaining CFs
            rest = pending.get("rx")
            if not rest:
                return ["NO DATA"]
            pending["rx"] = None
            lines, seq = [], 1
            for i in range(0, len(rest), 6):
                lines.append(self._fmt(st, hdr, bytes([tg.TESTER, 0x20 | (seq & 0xF)]) + rest[i:i + 6]))
                seq += 1
            return lines
        if kind == 0:
            req = frame[2:2 + (pci & 0x0F)]
        else:
            return ["NO DATA"]  # tester multi-frame requests not needed by the app
        resp = car.handle_kwp(target, req)
        if resp is None:
            return ["NO DATA"]
        if len(resp) <= 6:
            return [self._fmt(st, hdr, bytes([tg.TESTER, len(resp)]) + resp)]
        n = len(resp)
        pending["rx"] = resp[5:]
        return [self._fmt(st, hdr, bytes([tg.TESTER, 0x10 | (n >> 8), n & 0xFF]) + resp[:5])]


class SimServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, port: int, mode: str, car: SimulatedE70 | None = None, host: str = "127.0.0.1"):
        self.mode = mode
        self.car = car or SimulatedE70()
        super().__init__((host, port), _Handler)

    def start_background(self) -> threading.Thread:
        th = threading.Thread(target=self.serve_forever, daemon=True)
        th.start()
        return th


def main() -> None:
    ap = argparse.ArgumentParser(description="Run a simulated E70 behind a fake WiFi adapter")
    ap.add_argument("--mode", choices=["bmw-fast", "elm327"], default="bmw-fast")
    ap.add_argument("--port", type=int, default=35000)
    a = ap.parse_args()
    srv = SimServer(a.port, a.mode)
    print("Simulated %s adapter on 127.0.0.1:%d (Ctrl+C to stop)" % (a.mode, a.port))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
