"""Live data through standard OBD-II (SAE J1979).

* Mode 01 PIDs. The engine computer says which PIDs it supports (PIDs 00, 20,
  40, 60 are bitmaps), and Wrenchlight only asks for those.
* Mode 06 misfire monitor: misfire counts per cylinder (monitor IDs A2-A9),
  as recorded by the engine computer's own misfire detection. CAN cars only.

BMW's own DME values (oil temperature, VANOS position) need BMW-specific
identifiers, which are not public; they come once they can be mapped on the car.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Pid:
    pid: int
    key: str
    name: str
    unit: str
    nbytes: int
    fn: Callable[[bytes], float]
    lo: float
    hi: float


def _a(b): return b[0]
def _ab(b): return b[0] * 256 + b[1]


PIDS: list[Pid] = [
    Pid(0x0C, "rpm", "Engine speed", "rpm", 2, lambda b: _ab(b) / 4, 0, 7000),
    Pid(0x05, "coolant", "Coolant temp", "°C", 1, lambda b: _a(b) - 40, -40, 130),
    Pid(0x0F, "iat", "Intake air temp", "°C", 1, lambda b: _a(b) - 40, -40, 80),
    Pid(0x0D, "speed", "Vehicle speed", "km/h", 1, _a, 0, 250),
    Pid(0x04, "load", "Calculated load", "%", 1, lambda b: _a(b) * 100 / 255, 0, 100),
    Pid(0x11, "throttle", "Throttle position", "%", 1, lambda b: _a(b) * 100 / 255, 0, 100),
    Pid(0x10, "maf", "Mass air flow", "g/s", 2, lambda b: _ab(b) / 100, 0, 300),
    Pid(0x0E, "timing", "Ignition advance", "°", 1, lambda b: _a(b) / 2 - 64, -20, 50),
    Pid(0x06, "stft1", "Short fuel trim B1", "%", 1, lambda b: _a(b) * 100 / 128 - 100, -25, 25),
    Pid(0x07, "ltft1", "Long fuel trim B1", "%", 1, lambda b: _a(b) * 100 / 128 - 100, -25, 25),
    Pid(0x08, "stft2", "Short fuel trim B2", "%", 1, lambda b: _a(b) * 100 / 128 - 100, -25, 25),
    Pid(0x09, "ltft2", "Long fuel trim B2", "%", 1, lambda b: _a(b) * 100 / 128 - 100, -25, 25),
    Pid(0x42, "volts", "Module voltage", "V", 2, lambda b: _ab(b) / 1000, 10, 16),
    Pid(0x5C, "oil", "Oil temp", "°C", 1, lambda b: _a(b) - 40, -40, 150),
    Pid(0x46, "ambient", "Outside air temp", "°C", 1, lambda b: _a(b) - 40, -40, 50),
    Pid(0x2F, "fuel", "Fuel level", "%", 1, lambda b: _a(b) * 100 / 255, 0, 100),
    Pid(0x49, "pedal", "Accelerator pedal", "%", 1, lambda b: _a(b) * 100 / 255, 0, 100),
    Pid(0x43, "absload", "Absolute load", "%", 2, lambda b: _ab(b) * 100 / 255, 0, 200),
    Pid(0x44, "lambda_cmd", "Commanded lambda", "λ", 2, lambda b: _ab(b) * 2 / 65536, 0.7, 1.3),
    Pid(0x24, "lambda_b1", "Lambda bank 1 (front)", "λ", 4, lambda b: _ab(b) * 2 / 65536, 0.7, 1.3),
    Pid(0x28, "lambda_b2", "Lambda bank 2 (front)", "λ", 4, lambda b: _ab(b) * 2 / 65536, 0.7, 1.3),
    Pid(0x15, "o2_b1s2", "O2 bank 1 (rear)", "V", 2, lambda b: _a(b) / 200, 0, 1.1),
    Pid(0x19, "o2_b2s2", "O2 bank 2 (rear)", "V", 2, lambda b: _a(b) / 200, 0, 1.1),
    Pid(0x3C, "cat_b1", "Catalyst temp bank 1", "°C", 2, lambda b: _ab(b) / 10 - 40, 0, 900),
    Pid(0x3E, "cat_b2", "Catalyst temp bank 2", "°C", 2, lambda b: _ab(b) / 10 - 40, 0, 900),
    Pid(0x33, "baro", "Barometric pressure", "kPa", 1, _a, 70, 110),
    Pid(0x1F, "runtime", "Time since engine start", "s", 2, _ab, 0, 3600),
    Pid(0x31, "dist_clear", "Distance since codes cleared", "km", 2, _ab, 0, 10000),
    Pid(0x21, "dist_mil", "Distance with warning lamp on", "km", 2, _ab, 0, 1000),
    Pid(0x30, "warmups", "Warm-ups since codes cleared", "", 1, _a, 0, 255),
]

# Shown by default; the rest appear under "More values".
DEFAULT_KEYS = ["rpm", "coolant", "oil", "iat", "speed", "load", "throttle", "maf", "timing",
                "stft1", "ltft1", "stft2", "ltft2", "volts"]

SUPPORT_PIDS = (0x00, 0x20, 0x40, 0x60)

# The same screen fed by the engine computer's own values (dme.py), for adapters that don't pass
# standard OBD on. (key, lo, hi) in display order; keys shared with the OBD list mean the same thing.
DME_ROWS = [
    ("rpm", 0, 7000), ("coolant", -40, 130), ("oil", -40, 150), ("iat", -40, 80), ("speed", 0, 250),
    ("throttle", 0, 100), ("maf", 0, 300), ("timing", -20, 50), ("stft1", -25, 25), ("stft2", -25, 25),
    ("volts", 10, 16), ("radiator_out", -40, 130),
    ("torque", 0, 100), ("injection_ms", 0, 20), ("idle_target", 0, 1500), ("cam_in", 0, 200), ("cam_ex", 0, 200),
    ("pedal_v", 0, 5), ("oil_level_short", 0, 75), ("oil_level_long", 0, 75), ("oil_level_now", 0, 75),
    ("battery_volts", 10, 16), ("battery_amps", -100, 100), ("battery_temp", -20, 60),
]
DME_DEFAULT_KEYS = ["rpm", "coolant", "oil", "iat", "speed", "throttle", "maf", "timing", "stft1", "stft2",
                    "volts", "radiator_out"]
DME_NAMES = {"rpm": "Engine speed", "coolant": "Coolant temp", "oil": "Oil temp", "iat": "Intake air temp",
             "speed": "Vehicle speed", "throttle": "Throttle position", "maf": "Mass air flow",
             "timing": "Ignition advance", "stft1": "Short fuel trim B1", "stft2": "Short fuel trim B2",
             "volts": "Battery voltage (engine computer)", "radiator_out": "Radiator outlet temp"}
DME_UNITS = {"rpm": "rpm", "coolant": "°C", "oil": "°C", "iat": "°C", "speed": "km/h", "throttle": "%",
             "maf": "g/s", "timing": "°", "stft1": "%", "stft2": "%", "volts": "V", "radiator_out": "°C"}


def parse_support(payload: bytes) -> set[int]:
    """41 base A B C D -> set of supported PIDs (bit 31 of ABCD is base+1)."""
    if len(payload) < 6 or payload[0] != 0x41 or payload[1] not in SUPPORT_PIDS:
        return set()
    base, bits = payload[1], int.from_bytes(payload[2:6], "big")
    return {base + i + 1 for i in range(32) if bits & (1 << (31 - i))}


# -- Mode 06 misfire monitor ---------------------------------------------------
MISFIRE_MIDS = {0xA2 + i: i + 1 for i in range(8)}  # A2 = cylinder 1 ... A9 = cylinder 8
TID_EWMA = 0x0B     # average misfire count over the last 10 driving cycles
TID_RECENT = 0x0C   # misfire count in the last or current driving cycle


def parse_mode06(payload: bytes) -> list[tuple[int, int, int]]:
    """CAN format: 46 then records of [MID TID UASID value(2) min(2) max(2)].
    Returns (mid, tid, value) tuples."""
    if not payload or payload[0] != 0x46:
        return []
    out, body = [], payload[1:]
    for i in range(0, len(body) - 8, 9):
        rec = body[i:i + 9]
        out.append((rec[0], rec[1], rec[3] * 256 + rec[4]))
    return out

BY_PID = {p.pid: p for p in PIDS}


def decode_mode01(payload: bytes) -> tuple[Pid, float] | None:
    if len(payload) < 3 or payload[0] != 0x41:
        return None
    p = BY_PID.get(payload[1])
    if not p or len(payload) < 2 + p.nbytes:
        return None
    return p, round(p.fn(payload[2:2 + p.nbytes]), 2)
