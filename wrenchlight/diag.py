"""High-level diagnostic actions built on a Link."""
from __future__ import annotations

from typing import Callable

from . import dme, dtc, livedata, modules
from .links import Link

READ_FAULTS = bytes([0x18, 0x02, 0xFF, 0xFF])
CLEAR_FAULTS = bytes([0x14, 0xFF, 0xFF])
IDENT = bytes([0x1A, 0x80])

NRC = {
    0x10: "general reject", 0x11: "service not supported", 0x12: "sub-function not supported",
    0x21: "busy, repeat request", 0x22: "conditions not correct", 0x31: "request out of range",
    0x33: "security access denied",
}


class DiagError(RuntimeError):
    pass


def _check(resp: bytes, sid: int) -> bytes:
    if resp and resp[0] == 0x7F:
        code = resp[2] if len(resp) > 2 else 0
        raise DiagError("Module refused 0x%02X: %s (NRC %02X)" % (sid, NRC.get(code, "unknown"), code))
    if not resp or resp[0] != sid + 0x40:
        raise DiagError("Unexpected answer: %s" % resp.hex(" ").upper())
    return resp


def _printable(b: bytes) -> str:
    return "".join(chr(c) if 32 <= c < 127 else "." for c in b)


class Diagnostics:
    def __init__(self, link: Link) -> None:
        self._supported: set[int] | None = None
        self._source: str | None = None
        self.link = link

    def identify(self, address: int, timeout: float = 0.6) -> dict | None:
        try:
            resp = self.link.kwp(address, IDENT, timeout)
        except TimeoutError:
            return None
        m = modules.BY_ADDRESS.get(address)
        info = {
            "address": "%02X" % address,
            "short": m.short if m else "?",
            "name": m.name if m else "Unknown module",
            "known": m is not None,
        }
        if resp and resp[0] == 0x5A:
            info["ident_hex"] = resp[2:].hex(" ").upper()
            info["ident_text"] = _printable(resp[2:])
        else:
            info["ident_hex"] = resp.hex(" ").upper()
            info["ident_text"] = ""
        return info

    def scan(self, full: bool = False, progress: Callable[[int, int], None] | None = None) -> list[dict]:
        addrs = list(range(0x00, 0x100)) if full else [m.address for m in modules.E70_MODULES]
        addrs = [a for a in addrs if a not in (0xF1, 0x33, 0xDF, 0xEF)]
        found = []
        for i, a in enumerate(addrs):
            if progress:
                progress(i + 1, len(addrs))
            info = self.identify(a, 0.6 if not full else 0.35)
            if info:
                found.append(info)
        return found

    def read_faults(self, address: int) -> list[dict]:
        resp = _check(self.link.kwp(address, READ_FAULTS, 2.0), 0x18)
        return [f.to_dict() for f in dtc.parse_kwp_faults(resp, address=address)]

    def clear_faults(self, address: int) -> None:
        _check(self.link.kwp(address, CLEAR_FAULTS, 3.0, allow_clear=True), 0x14)

    def obd_faults(self) -> list[dict]:
        return [f.to_dict() for f in dtc.parse_obd_mode03(self.link.obd(bytes([0x03]), 1.5))]

    def supported_pids(self) -> set[int] | None:
        """PIDs the engine computer says it supports, or None if it won't say."""
        if self._supported is None:
            found: set[int] = set()
            for base in livedata.SUPPORT_PIDS:
                if base and base not in found:
                    break
                try:
                    for payload in self.link.obd(bytes([0x01, base]), 0.8):
                        found |= livedata.parse_support(payload)
                except TimeoutError:
                    break
            self._supported = found or set()
        return self._supported or None

    def live_source(self) -> str:
        """'obd' when the engine computer answers standard OBD Mode 01 through this adapter,
        otherwise 'dme': BMW's own engine values (dme.py). Decided once per connection."""
        if self._source is None:
            try:
                sup = self.supported_pids()
            except (OSError, ValueError):
                sup = None
            self._source = "obd" if sup else "dme"
            self.link.log("info", "Live data: %s" % ("standard OBD (engine computer lists %d values)" % len(sup)
                                                     if sup else "standard OBD got no answer through this adapter, "
                                                     "using the engine computer's own BMW values instead"))
        return self._source

    def live(self, keys: list[str] | None = None, everything: bool = False) -> dict:
        """{"values": [{key, name, unit, value, lo, hi}], "source", "errors", "raw"}."""
        if self.live_source() == "obd":
            rows = self._live_obd(keys, everything)
            if any(r["value"] is not None for r in rows):
                return {"values": rows, "source": "obd", "errors": {}, "raw": {}}
            self.link.log("info", "Live data: OBD stopped answering, switching to the engine computer's own values")
            self._source = "dme"
        return self._live_dme(keys, everything)

    def _live_obd(self, keys, everything) -> list[dict]:
        out = []
        supported = self.supported_pids()
        wanted = keys or (None if everything else livedata.DEFAULT_KEYS)
        for p in livedata.PIDS:
            if wanted and p.key not in wanted:
                continue
            if supported is not None and p.pid not in supported:
                continue
            value = None
            try:
                for payload in self.link.obd(bytes([0x01, p.pid]), 0.8):
                    dec = livedata.decode_mode01(payload)
                    if dec:
                        value = dec[1]
                        break
            except TimeoutError:
                pass
            out.append({"key": p.key, "name": p.name, "unit": p.unit, "value": value,
                        "lo": p.lo, "hi": p.hi})
        return out

    def _live_dme(self, keys, everything) -> dict:
        values, raw, errors = dme.read_engine(self.link)
        wanted = keys or (None if everything else livedata.DME_DEFAULT_KEYS)
        if not wanted or "oil" in wanted:
            v, r, e = dme.read_oil(self.link)
            values.update(v); raw.update(r); errors.update(e)
        if everything:
            v, r, e = dme.read_ibs(self.link)
            values.update(v); raw.update(r); errors.update(e)
        for b in ("1", "2"):
            lam = values.get("lambda_corr_b" + b)
            if lam:  # lambda controller output around 1.0 = short-term fuel trim
                values["stft" + b] = {"value": round((lam["value"] - 1) * 100, 1), "unit": "%",
                                      "name": "Short fuel trim B" + b}
        rows = []
        for key, lo, hi in livedata.DME_ROWS:
            if wanted and key not in wanted:
                continue
            v = values.get(key)
            if v is None and key not in livedata.DME_DEFAULT_KEYS:
                continue
            rows.append({"key": key, "name": v["name"] if v else livedata.DME_NAMES.get(key, key),
                         "unit": v["unit"] if v else livedata.DME_UNITS.get(key, ""),
                         "value": v["value"] if v else None, "lo": lo, "hi": hi})
        return {"values": rows, "source": "dme", "errors": errors, "raw": raw}

    def misfires(self) -> dict:
        """Per-cylinder misfire counts from the engine computer's misfire monitor (OBD Mode 06)."""
        cyls = []
        for mid, cyl in livedata.MISFIRE_MIDS.items():
            recent = avg = None
            try:
                for payload in self.link.obd(bytes([0x06, mid]), 1.0):
                    for m, tid, val in livedata.parse_mode06(payload):
                        if m != mid:
                            continue
                        if tid == livedata.TID_RECENT:
                            recent = val
                        elif tid == livedata.TID_EWMA:
                            avg = val
            except TimeoutError:
                pass
            if recent is not None or avg is not None:
                cyls.append({"cylinder": cyl, "recent": recent, "average": avg})
        if not cyls:
            return {"cylinders": [], "note": "The engine computer didn't report misfire counts. "
                    "Some cars only report them over CAN, or only after a full drive cycle."}
        return {"cylinders": cyls}
