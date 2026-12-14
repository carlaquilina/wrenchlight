"""Car check: one tap that asks each system the app relies on a single read-only question, times the
answer and saves a report. It is the first thing to run when a screen shows nothing, and the report
(plus the session log) is what to send back, because the car's WiFi adapter has no internet.

Every request here is a read ($1A identify, $21/$22 read, $30 <id> 01 report current state, OBD
Mode 01). Nothing is written to any module.
"""
from __future__ import annotations

import json
import os
import time

from . import dme

CHECK_DIR = os.path.expanduser("~/Wrenchlight/checks")

# (key, what, module address, request)
STEPS = [
    ("dme-ident", "Engine computer: identify", 0x12, bytes([0x1A, 0x80])),
    ("dme-values", "Engine computer: live values (BMW)", 0x12, dme.MESSWERTE),
    ("dme-oil", "Engine computer: oil sensor", 0x12, dme.OIL),
    ("dme-ibs", "Engine computer: battery sensor", 0x12, dme.IBS),
    ("dme-pm1", "Engine computer: battery memory 1 (registrations)", 0x12, bytes([0x22, 0x40, 0x22])),
    ("dme-pm2", "Engine computer: battery memory 2 (capacity)", 0x12, bytes([0x22, 0x40, 0x23])),
    ("kombi-odo", "Instrument cluster: odometer", 0x60, bytes([0x21, 0x0B])),
    ("ehc-heights", "Air suspension: ride heights", 0x38, bytes([0x21, 0xC0])),
    ("ehc-ident", "Air suspension: identify", 0x38, bytes([0x1A, 0x80])),
    ("emf-force", "Parking brake: force", 0x2A, bytes([0x22, 0x00, 0x16])),
    ("rdc-ident", "Tyre pressure module: identify", 0x20, bytes([0x1A, 0x80])),
    ("rdc-wheel1", "Tyre pressure: wheel 1", 0x20, bytes([0x21, 0x30])),
    ("rdc-status", "Tyre pressure: status", 0x20, bytes([0x21, 0x36])),
]


def _verdict(ans: bytes, req: bytes) -> str:
    if ans and ans[0] == 0x7F:
        return "refused (NRC %02X)" % (ans[2] if len(ans) > 2 else 0)
    if ans and ans[0] == (req[0] + 0x40) & 0xFF:
        return "ok"
    return "odd answer"


def run(diag, link_name: str = "", progress=None, check_dir: str = CHECK_DIR) -> dict:
    link = diag.link
    rows = []
    total = len(STEPS) + 1
    for i, (key, what, addr, req) in enumerate(STEPS):
        if progress:
            progress(i + 1, total)
        t0 = time.monotonic()
        row = {"key": key, "what": what, "module": "%02X" % addr, "request": req.hex(" ").upper()}
        try:
            ans = link.kwp(addr, req, 2.0)
            row["result"] = _verdict(ans, req)
            row["answer"] = ans.hex(" ").upper()
            row["bytes"] = len(ans)
        except TimeoutError:
            row["result"] = "no answer"
        except OSError as e:
            row["result"] = "connection problem: %s" % (e or type(e).__name__)
        row["ms"] = int((time.monotonic() - t0) * 1000)
        rows.append(row)
    if progress:
        progress(total, total)
    t0 = time.monotonic()
    row = {"key": "obd", "what": "Standard OBD through the adapter (PIDs 01-20)", "module": "OBD", "request": "01 00"}
    try:
        got = link.obd(bytes([0x01, 0x00]), 1.0)
        row["result"] = "ok" if got else "no answer"
        row["answer"] = " | ".join(p.hex(" ").upper() for p in got)
    except OSError as e:
        row["result"] = "connection problem: %s" % (e or type(e).__name__)
    row["ms"] = int((time.monotonic() - t0) * 1000)
    rows.append(row)

    # Decode what we can, so the report says in words what the numbers were.
    decoded = {}
    by = {r["key"]: r for r in rows}
    if by["dme-values"].get("result") == "ok":
        ans = bytes.fromhex(by["dme-values"]["answer"])
        decoded["engine"] = {k: v["value"] for k, v in dme.decode(ans, dme.MESSWERTE_FIELDS, dme.byte_order(ans)).items()}
    ok = sum(1 for r in rows if r["result"] == "ok")
    out = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "adapter": link_name, "rows": rows, "decoded": decoded,
           "live_source": diag.live_source(), "ok": ok, "total": len(rows),
           "reconnects": getattr(link, "reconnects", 0)}
    os.makedirs(check_dir, exist_ok=True)
    path = os.path.join(check_dir, "car-check-%s.json" % time.strftime("%Y%m%d-%H%M%S"))
    with open(path, "w") as fh:
        json.dump(out, fh, indent=1)
    out["saved"] = path
    return out
