"""Live values for the system screens (air suspension, parking brake, windows).

Reads only: KWP $21/$22 and $30 <id> $01 (ReportCurrentState), all from BMW's job notes for the
E70 modules (see bmwjobs.py for the sources). Every answer keeps its raw bytes next to the
decoded number, because the byte layout is BMW's job text, not yet a capture from Carl's car.
Numbers are decoded as big-endian 16-bit words; force can be negative (signed), the rest not.
"""
from __future__ import annotations

import json
import os
import time

from . import livedata
from .bmwjobs import ReadError

EHC, EMF, FRM, DME = 0x38, 0x2A, 0x72, 0x12
OBD = -1  # pseudo address: a standard OBD Mode 01 request to the engine computer
BATTERY_TESTS = os.path.expanduser("~/Wrenchlight/battery-tests")


def _u16(b: bytes, i: int) -> int | None:
    return (b[i] << 8 | b[i + 1]) if len(b) >= i + 2 else None


def _s16(b: bytes, i: int) -> int | None:
    v = _u16(b, i)
    return v - 0x10000 if v is not None and v >= 0x8000 else v


def _data(req: bytes, ans: bytes) -> bytes:
    """Strip the positive-answer header that echoes the request: 61 LID / 62 ID ID / 70 LID 01 / 71 ID."""
    if len(ans) >= 3 and ans[0] == 0x7F:
        raise ReadError("Module refused (NRC %02X)" % ans[2])
    if not ans or ans[0] != req[0] + 0x40:
        raise ReadError("Unexpected answer: %s" % ans.hex(" ").upper())
    n = {0x21: 1, 0x22: 2, 0x30: 2}.get(req[0], 1)
    if ans[1:1 + n] != req[1:1 + n]:
        raise ReadError("Answer is for another identifier")
    return bytes(ans[1 + n:])


# (key, label, request, decoder -> dict of name: (value, unit))
def _heights(d: bytes) -> dict:
    return {"left": (_u16(d, 0), "mm"), "right": (_u16(d, 2), "mm"),
            "battery": (_u16(d, 4), "mV"), "sensor_left": (_u16(d, 6), "mV"), "sensor_right": (_u16(d, 8), "mV")}


def _force(d: bytes) -> dict:
    return {"force": (_s16(d, 0), "N")}


def _force_sensor(d: bytes) -> dict:
    return {"sensor_mv": (_u16(d, 0), "mV"), "sensor_force": (_s16(d, 2), "N")}


def _motor(d: bytes) -> dict:
    v = _u16(d, 0)
    return {"motor_current": (None if v is None else round(v / 10, 1), "A")}


def _button(d: bytes) -> dict:
    v = d[0] if d else None
    return {"button": ({0: "neutral", 1: "pulled", 2: "pressed"}.get(v, "other") if v is not None else None, "")}


def _count(name, unit=""):
    def f(d: bytes) -> dict:
        return {name: (_u16(d, 0) if len(d) < 4 else (d[0] << 24 | d[1] << 16 | d[2] << 8 | d[3]), unit)}
    return f


def _signed(name):
    return lambda d: {name: (_s16(d, 0), "N")}


# emf_70 STATUS_AD_S1_BIS_S4 ($30 22 01): S1..S4 (slave) and S2 (master) in mV, then the same raw.
# Tables S1..S4 give each contact two bits in the digital byte ($30 18 01 STATUS_DIGITALEINGAENGE_BUTTON).
_CONTACT = {0: "open", 1: "closed", 2: "short to ground", 3: "broken wire or short to battery"}
_CONTACT_S1 = {0: "open", 1: "closed", 2: "short to ground or broken wire", 3: "short to battery"}


def _contacts(d: bytes) -> dict:
    return {"s%d_mv" % (i + 1): (_u16(d, 2 * i), "mV") for i in range(4)} | {"s2_master_mv": (_u16(d, 8), "mV")}


def _digital(d: bytes) -> dict:
    if not d:
        return {}
    v = d[0]
    return {"s%d_state" % (i + 1): ((_CONTACT_S1 if i == 0 else _CONTACT)[(v >> (2 * i)) & 3], "") for i in range(4)}


def _supply(d: bytes) -> dict:
    return {"kl30e": (_u16(d, 0), "mV"), "kl30p": (_u16(d, 2), "mV"), "kl15": (_u16(d, 4), "mV")}


def _window(d: bytes) -> dict:
    # STATUS_FENSTERHEBER: first bytes are bit flags; Carl's captures 2026-12-11 after "open"
    # read 01 0E..., after "close" 00 37.... Layout not decoded yet; raw shown.
    return {}


def _raw_only(d: bytes) -> dict:
    return {}  # kept as raw bytes (saved with every drain test) until a capture shows the layout


SLOW = "slow"  # values that rarely change: read only when the screen asks for everything

SYSTEMS: dict[str, list[tuple]] = {
    "air-suspension": [
        ("heights", EHC, bytes([0x21, 0xC0]), _heights),
    ],
    "parking-brake": [
        ("force", EMF, bytes([0x22, 0x00, 0x16]), _force),
        ("force-sensor", EMF, bytes([0x30, 0x19, 0x01]), _force_sensor),
        ("motor", EMF, bytes([0x30, 0x31, 0x01]), _motor),
        ("button", EMF, bytes([0x30, 0x30, 0x01]), _button),
        ("switch-contacts", EMF, bytes([0x30, 0x22, 0x01]), _contacts),
        ("switch-digital", EMF, bytes([0x30, 0x18, 0x01]), _digital),
        ("supply", EMF, bytes([0x30, 0x21, 0x01]), _supply, SLOW),
        ("reached", EMF, bytes([0x22, 0x00, 0x01]), _signed("reached"), SLOW),
        ("last-apply", EMF, bytes([0x22, 0x00, 0x15]), _signed("last_apply"), SLOW),
        ("last-release", EMF, bytes([0x22, 0x00, 0x14]), _signed("last_release"), SLOW),
        ("applies", EMF, bytes([0x22, 0x00, 0x19]), _count("applies"), SLOW),
        ("emergency", EMF, bytes([0x22, 0x00, 0x20]), _count("emergency_releases"), SLOW),
    ],
    # Battery and charging. Voltage and engine speed are standard OBD (PID 42 module voltage,
    # PID 0C rpm), so they're trustworthy. The engine computer's own battery memory (n62_tue2:
    # STATUS_MESSWERTE_IBS 22 40 2B, STATUS_MESSWERTE_GEN 22 40 2C, STATUS_UBATT 22 40 00,
    # STATUS_BATTERIEINTEGRATOR 22 40 01, PM_INFO_1/2 22 40 22/23, BZE 22 40 1A) has no public
    # byte layout, so it is captured raw and decoded once Carl's car shows what it sends.
    "battery": [
        ("volts", OBD, bytes([0x01, 0x42]), None),
        ("rpm", OBD, bytes([0x01, 0x0C]), None),
        ("ibs", DME, bytes([0x22, 0x40, 0x2B]), _raw_only),
        ("alternator", DME, bytes([0x22, 0x40, 0x2C]), _raw_only),
        ("dme-ubatt", DME, bytes([0x22, 0x40, 0x00]), _raw_only, SLOW),
        ("dme-soc", DME, bytes([0x22, 0x40, 0x01]), _raw_only, SLOW),
    ],
    "windows": [
        ("window-status", FRM, bytes([0x30, 0x0A, 0x01]), _window),
    ],
}


def live(link, system: str, full: bool = True) -> dict:
    if system not in SYSTEMS:
        raise ValueError("Unknown system %r" % system)
    values, raw, errors = {}, {}, {}
    for key, addr, req, dec, *flags in SYSTEMS[system]:
        if SLOW in flags and not full:
            continue
        if addr == OBD:
            try:
                for payload in link.obd(req, 0.8):
                    dec = livedata.decode_mode01(payload)
                    if dec:
                        raw[key] = payload.hex(" ").upper()
                        values[dec[0].key] = {"value": dec[1], "unit": dec[0].unit}
                        break
                else:
                    errors[key] = "no answer"
            except (ReadError, OSError) as e:
                errors[key] = str(e) or "no answer"
            continue
        try:
            ans = link.kwp(addr, req, 1.5)
            raw[key] = ans.hex(" ").upper()
            for name, (v, unit) in dec(_data(req, ans)).items():
                values[name] = {"value": v, "unit": unit}
        except (ReadError, OSError) as e:
            errors[key] = str(e) or "no answer"
    return {"system": system, "values": values, "raw": raw, "errors": errors}


def save_battery_test(test: dict) -> dict:
    """Save a drain test (phases, every voltage sample, raw battery-sensor answers)."""
    if not isinstance(test, dict) or not isinstance(test.get("samples"), list):
        raise ValueError("Not a drain test")
    os.makedirs(BATTERY_TESTS, exist_ok=True)
    name = "drain-test-%s.json" % time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(BATTERY_TESTS, name)
    with open(path, "w") as fh:
        json.dump(test, fh, indent=1)
    return {"path": path, "samples": len(test["samples"])}
