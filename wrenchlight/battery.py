"""Battery registration history and registration, from the engine computer (n62_tue2, DME 0x12).

Sources (bmw-unified-db, tables job / job_arg / job_result for sgbd n62_tue2):
  STATUS_SYSTEMCHECK_PM_INFO_1  "0x224022"  -> 22 40 22
  STATUS_SYSTEMCHECK_PM_INFO_2  "0x224023"  -> 22 40 23
  STEUERN_BATTERIETAUSCH_REGISTRIEREN "0x3130001000" -> 31 30 00 10 00
    The same SGBD's ADAP_SELEKTIV_LOESCHEN is "0x3130" with three selection bytes
    (AUSWAHLBYTE_1..3, bit = 1 clears), so registration is routine $30 "selectively clear
    adaptations" with only the battery bit set (byte 2, 0x10). The identical payload is accepted
    by an MSV70 (N52) DME on a real E90 (Klemme15 service catalogue, see bmwjobs.py).
  KOMBI komb70 STATUS_ABSOLUTER_GWSZ "KWP2000 0x21, 0x0B" -> 21 0B (odometer)

BMW's job list gives the *order* and *range* of every result, not byte offsets. The ranges fix
the sizes: km fields run 0-655350 (16-bit x 10 km), Ah totals 0-19088, hours 0-65535,
minutes 0-327675 (16-bit x 5). Laid end to end in BMW's order, the current km and the km
1-5 days ago are six 16-bit words starting at byte 27, followed by the km at the last five
battery registrations. Rather than trust that blindly, `decode_pm1` looks for the six km
words (non-increasing, within a few thousand km of each other, and near the odometer when we
have it) and reads the registrations right after them. If that pattern isn't there, nothing is
decoded and the raw bytes are shown.
"""
from __future__ import annotations

import json
import os
import time

from .bmwjobs import ReadError, read_data

DME, KOMBI = 0x12, 0x60
PM1 = bytes([0x22, 0x40, 0x22])
PM2 = bytes([0x22, 0x40, 0x23])
BZE = bytes([0x22, 0x40, 0x1A])
ODOMETER = bytes([0x21, 0x0B])
REGISTER = bytes([0x31, 0x30, 0x00, 0x10, 0x00])
CAPTURE_DIR = os.path.expanduser("~/Wrenchlight/captures")

PM1_KM_AT = 27       # expected start of the six km words, from BMW's result order
PM2_LENGTH = 35      # 5 single bytes + 6 x 16-bit Q_SOC + 6 + 6 percentages + 6 counters
ORDINALS = ("last", "2nd last", "3rd last", "4th last", "5th last")


def _u16(b: bytes, i: int) -> int:
    return b[i] << 8 | b[i + 1]


def _km_words(d: bytes, i: int, n: int) -> list[int]:
    return [_u16(d, i + 2 * k) * 10 for k in range(n)]


def find_km_anchor(d: bytes, odometer: int | None = None) -> int | None:
    """Offset of the six km words (now, 1..5 days ago), or None if the pattern isn't there."""
    best = None
    for i in range(0, len(d) - 11):
        km = _km_words(d, i, 6)
        if km[0] < 100 or any(km[k] < km[k + 1] for k in range(5)) or km[0] - km[5] > 5000 or km[5] == 0:
            continue
        if odometer and abs(km[0] - odometer) > 2000:
            continue
        score = (0 if i == PM1_KM_AT else 1, abs(i - PM1_KM_AT))
        if best is None or score < best[0]:
            best = (score, i)
    return best[1] if best else None


def decode_pm1(d: bytes, odometer: int | None = None) -> dict:
    out: dict = {"length": len(d)}
    i = find_km_anchor(d, odometer)
    if i is None:
        out["confidence"] = "none"
        out["note"] = ("The current mileage isn't where BMW's field list puts it, so this answer isn't decoded. "
                       "The raw bytes are saved for a closer look.")
        return out
    km = _km_words(d, i, 6)
    out["km_now"] = km[0]
    out["km_days_ago"] = km[1:]
    regs = []
    if len(d) >= i + 22:
        for n, v in enumerate(_km_words(d, i + 12, 5)):
            regs.append({"which": ORDINALS[n], "km": v if v else None})
    out["registrations"] = regs
    ok = [r["km"] for r in regs if r["km"]]
    sane = all(v <= km[0] + 10 for v in ok) and all(ok[k] >= ok[k + 1] for k in range(len(ok) - 1))
    if i == PM1_KM_AT and len(d) >= 51:
        base = {"charge_balance_ah": round(_u16(d, 1) * 19088 / 65535, 1),
                "charged_total_ah": round(_u16(d, 3) * 19088 / 65535, 1),
                "discharged_total_ah": round(_u16(d, 5) * 19088 / 65535, 1),
                "hours_at_charge": dict(zip(("0-20%", "20-40%", "40-60%", "60-80%", "80-100%"),
                                            (_u16(d, 7 + 2 * k) for k in range(5)))),
                "discharged_engine_running_ah": round(_u16(d, 49) * 19088 / 65535, 1)}
        out.update(base)
    out["anchor"] = i
    agrees = odometer is not None and abs(km[0] - odometer) <= 1000
    out["confidence"] = "confirmed" if sane and (agrees or i == PM1_KM_AT) else "likely" if sane else "doubtful"
    return out


def decode_pm2(d: bytes) -> dict:
    out: dict = {"length": len(d)}
    if len(d) < 5:
        out["confidence"] = "none"
        return out
    soh = d[1] - 256 if d[1] >= 128 else d[1]
    out["registered_capacity_ah"] = d[0]
    out["health_offset_pct"] = round(soh * 100 / 256, 1)  # BMW range -50 .. +49.6 %
    out["calibrations"] = d[4]
    out["season_temp_c"] = d[3] - 256 if d[3] >= 128 else d[3]
    if len(d) >= 29:
        soc = list(d[23:29])
        out["charge_pct_days"] = [v if v <= 100 else round(v / 2.55) for v in soc]
    out["confidence"] = ("confirmed" if len(d) == PM2_LENGTH and 40 <= d[0] <= 150
                         else "likely" if 40 <= d[0] <= 150 else "doubtful")
    return out


def decode_odometer(d: bytes, near: int | None = None) -> int | None:
    """KOMBI STATUS_ABSOLUTER_GWSZ: km as a 24- or 32-bit number (BMW: 'long')."""
    cands = []
    if len(d) >= 3:
        cands.append(d[0] << 16 | d[1] << 8 | d[2])
    if len(d) >= 4:
        cands.append(int.from_bytes(d[:4], "big"))
    cands = [c for c in cands if 0 < c < 2_000_000]
    if not cands:
        return None
    if near:
        return min(cands, key=lambda c: abs(c - near))
    return cands[0]


def verdict(pm1: dict, pm2: dict, fitted_km: int | None = None) -> list[dict]:
    """Plain-English findings. Each: {level: ok|warn|bad|info, text}."""
    out = []
    if pm1.get("confidence") in (None, "none"):
        return [{"level": "info", "text": "The engine computer answered, but its battery memory couldn't be decoded "
                 "with confidence. The raw answer is saved."}]
    now = pm1["km_now"]
    regs = [r["km"] for r in pm1.get("registrations", []) if r["km"]]
    if not regs:
        out.append({"level": "bad", "text": "No battery registration is stored in the engine computer. "
                    "The battery in the car now has never been registered."})
    else:
        last = regs[0]
        out.append({"level": "info", "text": "Last battery registration: at %s km, %s km ago." % (f"{last:,}", f"{now - last:,}")})
        if fitted_km:
            if last >= fitted_km - 300:
                out.append({"level": "ok", "text": "That matches the battery you fitted at about %s km: it was registered." % f"{fitted_km:,}"})
            else:
                out.append({"level": "bad", "text": "That is before the battery you fitted at about %s km, so the current "
                            "battery was NOT registered. The car still charges it as the old, worn battery." % f"{fitted_km:,}"})
        elif now - last > 40000:
            out.append({"level": "warn", "text": "That is a long time ago. If the battery was changed since then, it wasn't registered."})
    cap = pm2.get("registered_capacity_ah")
    if cap:
        out.append({"level": "info", "text": "Registered capacity: %d Ah. The X5 4.8i left the factory with a 90 Ah AGM. "
                    "If the fitted battery's label says otherwise, the capacity needs coding, not just registering." % cap})
    return out


def _read(link, addr: int, req: bytes) -> tuple[bytes | None, str | None, str | None]:
    try:
        ans = link.kwp(addr, req, 2.5)
    except (OSError, TimeoutError, ReadError) as e:
        return None, None, str(e) or "no answer"
    try:
        return read_data(req, ans), ans.hex(" ").upper(), None
    except ReadError as e:
        return None, ans.hex(" ").upper(), str(e)


def history(link, fitted_km: int | None = None, capture_dir: str = CAPTURE_DIR) -> dict:
    """Read-only. Reads the odometer, both power-management fields and the battery condition
    memory, decodes what can be decoded with confidence, and saves every answer."""
    raw, errors = {}, {}
    odo_data, raw["odometer"], err = _read(link, KOMBI, ODOMETER)
    if err:
        errors["odometer"] = err
    d1, raw["pm1"], err = _read(link, DME, PM1)
    if err:
        errors["pm1"] = err
    d2, raw["pm2"], err = _read(link, DME, PM2)
    if err:
        errors["pm2"] = err
    d3, raw["bze"], err = _read(link, DME, BZE)
    if err:
        errors["bze"] = err
    odo = decode_odometer(odo_data) if odo_data else None
    pm1 = decode_pm1(d1, odo) if d1 else {"confidence": "none"}
    if odo_data and pm1.get("km_now"):
        odo = decode_odometer(odo_data, pm1["km_now"])
    pm2 = decode_pm2(d2) if d2 else {"confidence": "none"}
    out = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "odometer": odo, "pm1": pm1, "pm2": pm2,
           "raw": raw, "errors": errors, "fitted_km": fitted_km,
           "findings": verdict(pm1, pm2, fitted_km) if d1 else
           [{"level": "bad", "text": "The engine computer didn't give its battery memory: %s" % errors.get("pm1", "no answer")}]}
    os.makedirs(capture_dir, exist_ok=True)
    path = os.path.join(capture_dir, "%s-battery-history.json" % time.strftime("%Y%m%d-%H%M%S"))
    with open(path, "w") as fh:
        json.dump(out, fh, indent=1)
    out["saved"] = path
    return out


def registered_now(before: dict, after: dict) -> dict:
    """After a registration: did a new entry appear at today's mileage?"""
    b = [r["km"] for r in before.get("pm1", {}).get("registrations", [])]
    a = [r["km"] for r in after.get("pm1", {}).get("registrations", [])]
    now = after.get("pm1", {}).get("km_now")
    if not a or now is None:
        return {"proven": False, "text": "Couldn't read the battery memory back, so it isn't proven yet. Read the history again."}
    if a[0] and abs(a[0] - now) <= 20 and (not b or a[:4] == b[1:5] or a[0] != b[0]):
        return {"proven": True, "text": "Registered: the engine computer now lists a battery change at %s km." % f"{a[0]:,}"}
    return {"proven": False, "text": "The engine computer accepted the command, but no new entry at today's mileage "
            "appeared in its battery memory yet. Some engine computers file it at the next ignition cycle: switch "
            "the ignition off, wait 30 seconds, switch it on and read the history again."}
