"""Live data through standard OBD-II Mode 01 PIDs.

These work on any OBD-II car, so they are the safe first step. BMW's own
DME measurement blocks (oil temperature, VANOS position, per-cylinder
roughness, etc.) need BMW-specific identifiers and come in a later version.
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
]

BY_PID = {p.pid: p for p in PIDS}


def decode_mode01(payload: bytes) -> tuple[Pid, float] | None:
    if len(payload) < 3 or payload[0] != 0x41:
        return None
    p = BY_PID.get(payload[1])
    if not p or len(payload) < 2 + p.nbytes:
        return None
    return p, round(p.fn(payload[2:2 + p.nbytes]), 2)
