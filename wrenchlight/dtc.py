"""Fault code decoding.

Two kinds of codes:
* BMW codes from a module's KWP2000 fault memory (service 0x18). BMW shows
  these as 4 hex digits (for example 2A82). BMW's own descriptions live in
  their diagnostic data files, which are not shipped here; users can add
  their own notes in ~/Wrenchlight/notes.json.
* Generic OBD-II codes (Mode 03), decoded to P/C/B/U form with a short
  list of standard SAE descriptions.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

NOTES_PATH = os.path.expanduser("~/Wrenchlight/notes.json")

# ISO 14230-3 status byte, bits 6-5
_STORAGE = {
    0b00: "No fault stored",
    0b01: "Stored, not present now",
    0b10: "Present, maturing",
    0b11: "Present now",
}

SAE_GENERIC = {
    "P0101": "Mass air flow sensor range/performance",
    "P0128": "Coolant below thermostat regulating temperature",
    "P0171": "System too lean (bank 1)",
    "P0172": "System too rich (bank 1)",
    "P0174": "System too lean (bank 2)",
    "P0175": "System too rich (bank 2)",
    "P0300": "Random/multiple cylinder misfire",
    "P0301": "Cylinder 1 misfire",
    "P0302": "Cylinder 2 misfire",
    "P0303": "Cylinder 3 misfire",
    "P0304": "Cylinder 4 misfire",
    "P0305": "Cylinder 5 misfire",
    "P0306": "Cylinder 6 misfire",
    "P0307": "Cylinder 7 misfire",
    "P0308": "Cylinder 8 misfire",
    "P0420": "Catalyst efficiency below threshold (bank 1)",
    "P0430": "Catalyst efficiency below threshold (bank 2)",
    "P0440": "Evaporative emission system malfunction",
    "P0442": "Evaporative system small leak",
    "P0455": "Evaporative system large leak",
    "P0456": "Evaporative system very small leak",
    "P0500": "Vehicle speed sensor",
    "P0505": "Idle control system",
}


@dataclass
class Fault:
    code: str
    status: int | None = None
    kind: str = "bmw"  # "bmw" or "obd"
    description: str = ""
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "status": None if self.status is None else "%02X" % self.status,
            "kind": self.kind,
            "description": self.description,
            "flags": self.flags,
        }


def load_notes() -> dict:
    try:
        with open(NOTES_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def status_flags(status: int) -> list[str]:
    flags = [_STORAGE[(status >> 5) & 0b11]]
    if status & 0x80:
        flags.append("Warning lamp requested")
    if status & 0x10:
        flags.append("Test not complete since clear")
    return flags


def parse_kwp_faults(resp: bytes, notes: dict | None = None) -> list[Fault]:
    """Parse a positive 0x58 response: 58 N [hi lo status]*N."""
    if not resp or resp[0] != 0x58:
        raise ValueError("not a fault memory response: %s" % resp.hex(" "))
    notes = notes if notes is not None else load_notes()
    count = resp[1] if len(resp) > 1 else 0
    body = resp[2:]
    faults = []
    for i in range(min(count, len(body) // 3)):
        hi, lo, st = body[3 * i:3 * i + 3]
        code = "%02X%02X" % (hi, lo)
        faults.append(Fault(code, st, "bmw", notes.get(code, ""), status_flags(st)))
    return faults


def obd_code(hi: int, lo: int) -> str:
    letter = "PCBU"[(hi >> 6) & 0x03]
    return "%s%d%X%02X" % (letter, (hi >> 4) & 0x03, hi & 0x0F, lo)


def parse_obd_mode03(payloads: list[bytes]) -> list[Fault]:
    """Each payload starts with 0x43, optionally a count byte (CAN), then pairs."""
    seen: dict[str, Fault] = {}
    for p in payloads:
        if not p or p[0] != 0x43:
            continue
        body = p[1:]
        if len(body) % 2 == 1:  # CAN responses carry a count byte
            body = body[1:]
        for i in range(0, len(body) - 1, 2):
            hi, lo = body[i], body[i + 1]
            if hi == 0 and lo == 0:
                continue
            code = obd_code(hi, lo)
            seen.setdefault(code, Fault(code, None, "obd", SAE_GENERIC.get(code, "")))
    return list(seen.values())
