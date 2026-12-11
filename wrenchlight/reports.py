"""Saved fault scans ("reports") and the user's own notes on fault codes.

A report is a snapshot of a whole-car fault scan, saved on this device so it
can be opened later without the car or the internet (the THOR adapter's WiFi
has no internet, so codes are looked up afterwards). Nothing here talks to the
car: the scan itself only uses the read-only identify / read-fault requests.
"""
from __future__ import annotations

import json
import os
import re
import time

from . import __version__, dtc

DIR = os.path.expanduser("~/Wrenchlight/scans")
MAX_BYTES = 2_000_000
ID_RE = re.compile(r"^scan-\d{8}-\d{6}(-\d+)?$")
NOTE_KEY_RE = re.compile(r"^(?:[0-9A-F]{2}:)?(?:[0-9A-F]{4}|[PCBU][0-3][0-9A-F]{3})$")


class ReportError(ValueError):
    pass


def _path(rid: str) -> str:
    if not ID_RE.match(rid or ""):
        raise ReportError("Unknown report")
    return os.path.join(DIR, rid + ".json")


def _count(report: dict) -> int:
    n = sum(len(m.get("faults") or []) for m in report.get("modules") or [] if isinstance(m, dict))
    return n + len((report.get("obd") or {}).get("faults") or [])


def summary(report: dict) -> dict:
    mods = [m for m in report.get("modules") or [] if isinstance(m, dict)]
    return {"id": report.get("id"), "created": report.get("created"), "created_ts": report.get("created_ts"),
            "modules": len([m for m in mods if m.get("answered", True)]),
            "with_faults": len([m for m in mods if m.get("faults")]),
            "faults": _count(report), "connection": report.get("connection")}


def save(report: dict) -> dict:
    if not isinstance(report, dict) or not isinstance(report.get("modules"), list):
        raise ReportError("Not a scan report")
    if len(json.dumps(report)) > MAX_BYTES:
        raise ReportError("Report too large")
    os.makedirs(DIR, exist_ok=True)
    now = time.time()
    base = time.strftime("scan-%Y%m%d-%H%M%S", time.localtime(now))
    rid, i = base, 1
    while os.path.exists(os.path.join(DIR, rid + ".json")):
        i += 1
        rid = "%s-%d" % (base, i)
    report = dict(report, id=rid, created_ts=int(now), app_version=__version__,
                  created=time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now)))
    tmp = os.path.join(DIR, rid + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    os.replace(tmp, os.path.join(DIR, rid + ".json"))
    return summary(report)


def load(rid: str) -> dict:
    try:
        with open(_path(rid), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise ReportError("That report isn't on this device any more") from None


def listing() -> list[dict]:
    out = []
    try:
        names = os.listdir(DIR)
    except FileNotFoundError:
        return []
    for n in names:
        if n.endswith(".json") and ID_RE.match(n[:-5]):
            try:
                out.append(summary(load(n[:-5])))
            except (OSError, ValueError):
                continue
    return sorted(out, key=lambda s: s.get("created_ts") or 0, reverse=True)


def delete(rid: str) -> None:
    try:
        os.remove(_path(rid))
    except FileNotFoundError:
        pass


def set_note(key: str, text: str) -> dict:
    key = (key or "").strip().upper()
    if not NOTE_KEY_RE.match(key):
        raise ReportError("Not a fault code")
    text = (text or "").strip()[:2000]
    notes = dtc.load_notes()
    if text:
        notes[key] = text
    else:
        notes.pop(key, None)
    os.makedirs(os.path.dirname(dtc.NOTES_PATH), exist_ok=True)
    tmp = dtc.NOTES_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(notes, f, indent=1, sort_keys=True)
    os.replace(tmp, dtc.NOTES_PATH)
    return notes
