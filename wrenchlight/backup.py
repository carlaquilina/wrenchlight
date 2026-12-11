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
PACE = 0.03  # seconds between requests: the THOR dropped the connection when hammered (2026-12-11)


class LinkLost(RuntimeError):
    pass


def _ask(link, addr: int, req: bytes, timeout: float = 1.5) -> dict:
    out = {"request": req.hex(" ").upper()}
    time.sleep(PACE)
    try:
        ans = link.kwp(addr, req, timeout)
        out["answer"] = ans.hex(" ").upper()
        out["ok"] = bool(ans) and ans[0] == req[0] + 0x40
    except TimeoutError:
        out["ok"], out["error"] = False, "no answer"
    except OSError as e:
        # Link.kwp already reconnected once and asked again; this request still broke it.
        out["ok"], out["error"], out["link_lost"] = False, str(e) or type(e).__name__, True
        reopen = getattr(link, "_reopen", None)
        if not (reopen and reopen()):
            raise LinkLost(out["error"]) from e
    except Exception as e:  # noqa: BLE001 - a module that doesn't answer is recorded, not fatal
        out["ok"], out["error"] = False, str(e) or "no answer"
    return out


def coding_blocks(link, addr: int) -> list[dict]:
    blocks, misses = [], 0
    for ident in range(CODING_FIRST, CODING_LAST + 1):
        r = _ask(link, addr, bytes([0x22, ident >> 8, ident & 0xFF]))
        if r.get("link_lost"):  # this block keeps knocking the adapter over: note it and move on
            blocks.append(r)
            break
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
    lost = None
    for i, m in enumerate(found):
        addr = int(m["address"], 16)
        entry = {"address": m["address"], "short": m.get("short"), "name": m.get("name"),
                 "ident": [], "coding": [], "readings": []}
        try:
            entry["ident"] = [_ask(link, addr, r) for r in IDENT_READS]
            entry["coding"] = coding_blocks(link, addr)
            for key in bmwjobs.APPROVED_READS:
                j = bmwjobs.BY_KEY[key]
                if j.address == addr:
                    entry["readings"].append({"key": key, "job": j.job, **_ask(link, addr, j.request)})
        except LinkLost as e:
            lost = "Lost the connection to the adapter at %s (%s) and couldn't reconnect" % (m.get("short"), e)
        entry["complete"] = lost is None and all(r["ok"] for r in entry["ident"][:1])
        data["modules"].append(entry)
        if progress:
            progress(i + 1, len(found))
        if lost:
            break
    data["complete"] = lost is None and len(data["modules"]) == len(found) and all(e["complete"] for e in data["modules"])
    data["problem"] = lost or ""
    data["reconnects"] = getattr(link, "reconnects", 0)
    os.makedirs(out_dir, exist_ok=True)
    name = "car-backup-%s.json" % time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(out_dir, name)
    with open(path, "w") as fh:
        json.dump(data, fh, indent=2)
    return {"path": path, "modules": len(data["modules"]), "found": len(found),
            "complete": data["complete"], "problem": data["problem"], "reconnects": data["reconnects"],
            "missing": [e["short"] for e in data["modules"] if not e["complete"]]
                       + [m.get("short") for m in found[len(data["modules"]):]],
            "coding_blocks": sum(sum(1 for c in e["coding"] if c["ok"]) for e in data["modules"]),
            "summary": [{"module": "%s (0x%s)" % (e["short"], e["address"]), "coding_blocks": sum(1 for c in e["coding"] if c["ok"]), "complete": e["complete"],
                         "readings": sum(1 for r in e["readings"] if r["ok"])} for e in data["modules"]]}
