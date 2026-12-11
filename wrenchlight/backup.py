"""Whole-car backup: read and save what every module will tell us, so it can be restored later.

Read-only by construction: every request here is KWP $1A (ReadEcuIdentification) or $22/$21
(ReadData...), which links.Link lets through without any permit. Nothing is written to the car.

What is saved per module that answers the scan:
  - identification: 1A 80 (part numbers), 1A 90 (VIN), 1A 9B (coding index)
  - coding change index 22 3F FF and the hardware, program and data references 22 25 02/03/04
  - coding data: BMW's standard coding job C_C_LESEN reads $22 $3000-$3EFF; we ask 3000, 3001, ...
    and keep every block that answers, stopping after a run of refusals
  - every approved reading in bmwjobs for that address (battery, adaptations, heights, ...)

Restoring is a write (C_C_SCHREIBEN, $2E) and lives in service.py like every other write.
"""
from __future__ import annotations

import json
import os
import time
from typing import Callable

from . import bmwjobs
from .diag import Diagnostics

BACKUP_DIR = os.path.expanduser("~/Wrenchlight/car-backups")

IDENT_READS = (bytes([0x1A, 0x80]), bytes([0x1A, 0x90]), bytes([0x1A, 0x9B]),
               bytes([0x22, 0x3F, 0xFF]), bytes([0x22, 0x25, 0x02]),
               bytes([0x22, 0x25, 0x03]), bytes([0x22, 0x25, 0x04]))
CODING_FIRST, CODING_LAST = 0x3000, 0x3EFF
CODING_GIVE_UP = 16  # consecutive refusals before we stop asking a module for more blocks


def _ask(link, addr: int, req: bytes, timeout: float = 1.5) -> dict:
    out = {"request": req.hex(" ").upper()}
    try:
        ans = link.kwp(addr, req, timeout)
        out["answer"] = ans.hex(" ").upper()
        out["ok"] = bool(ans) and ans[0] == req[0] + 0x40
    except Exception as e:  # noqa: BLE001 - a module that doesn't answer is recorded, not fatal
        out["ok"], out["error"] = False, str(e) or "no answer"
    return out


def coding_blocks(link, addr: int) -> list[dict]:
    blocks, misses = [], 0
    for ident in range(CODING_FIRST, CODING_LAST + 1):
        r = _ask(link, addr, bytes([0x22, ident >> 8, ident & 0xFF]))
        if r["ok"]:
            blocks.append(r)
            misses = 0
        else:
            misses += 1
            if misses >= CODING_GIVE_UP:
                break
    return blocks


def back_up(diag: Diagnostics, progress: Callable[[int, int], None] | None = None,
            out_dir: str = BACKUP_DIR) -> dict:
    found = diag.scan()
    link = diag.link
    data = {"kind": "wrenchlight-car-backup", "version": 1, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
            "modules": []}
    for i, m in enumerate(found):
        addr = int(m["address"], 16)
        entry = {"address": m["address"], "short": m.get("short"), "name": m.get("name"),
                 "ident": [_ask(link, addr, r) for r in IDENT_READS],
                 "coding": coding_blocks(link, addr),
                 "readings": []}
        for key in bmwjobs.APPROVED_READS:
            j = bmwjobs.BY_KEY[key]
            if j.address == addr:
                entry["readings"].append({"key": key, "job": j.job, **_ask(link, addr, j.request)})
        data["modules"].append(entry)
        if progress:
            progress(i + 1, len(found))
    os.makedirs(out_dir, exist_ok=True)
    name = "car-backup-%s.json" % time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(out_dir, name)
    with open(path, "w") as fh:
        json.dump(data, fh, indent=2)
    return {"path": path, "modules": len(data["modules"]),
            "coding_blocks": sum(len(e["coding"]) for e in data["modules"]),
            "summary": [{"module": "%s (0x%s)" % (e["short"], e["address"]), "coding_blocks": len(e["coding"]),
                         "readings": sum(1 for r in e["readings"] if r["ok"])} for e in data["modules"]]}
