"""Live engine values straight from the engine computer (DME, n62_tue2, address 0x12), in BMW's own format.

Why: through the THOR in "BMW direct" mode the app talks BMW-FAST, which the adapter turns into
BMW's diagnostic CAN (0x6F1 + module address). Standard OBD-II live data (Mode 01 on CAN 0x7DF) is
a different addressing scheme that a BMW-FAST-to-D-CAN translator does not pass on (EdiabasLib's
interfaces don't either: a functional request is re-sent physically to each module). So on Carl's
car the OBD gauges stayed empty. The DME answers BMW's own reads, and its job file has the full
byte layout for them.

Source: bmw-unified-db, n62_tue2 table BETRIEBSWTAB (NAME, TELEGRAM, BYTE, DATA_TYPE, FACT_A,
FACT_B, unit). BYTE counts from the first byte of the module's answer (the 0x62 / 0x70 / 0x61), so a
value at BYTE 3 of "22 40 00" is the first data byte after "62 40 00". DATA_TYPE: 2 = unsigned 8-bit,
3 = signed 8-bit, 5 = unsigned 16-bit, 7 = signed 16-bit. value = raw * FACT_A + FACT_B.
Rows whose BYTE column is a placeholder (22 40 2B / 2C list every value at byte 3) are laid out
here from the job's result order instead, and say so.
"""
from __future__ import annotations

DME = 0x12

MESSWERTE = bytes([0x22, 0x40, 0x00])   # STATUS_MESSWERTE: the main engine values block
IBS = bytes([0x22, 0x40, 0x2B])         # STATUS_MESSWERTE_IBS: battery sensor
OIL = bytes([0x30, 0x0E, 0x01])         # STATUS_OELNIV sensor values ($30 .. 01 = report current state)

# (key, label, BYTE in the answer, DATA_TYPE, FACT_A, FACT_B, unit)
MESSWERTE_FIELDS = [
    ("injection_ms", "Injection time", 3, 5, 0.008, 0, "ms"),
    ("lambda_corr_b1", "Lambda control bank 1", 5, 5, 0.000030517578125, 0, ""),
    ("lambda_corr_b2", "Lambda control bank 2", 7, 5, 0.000030517578125, 0, ""),
    ("speed", "Vehicle speed", 9, 2, 1.25, 0, "km/h"),
    ("rpm", "Engine speed", 10, 5, 0.25, 0, "rpm"),
    ("idle_target", "Idle target speed", 12, 2, 10, 0, "rpm"),
    ("cam_in", "Intake cam angle", 13, 5, 0.1, 0, "°CA"),
    ("cam_ex", "Exhaust cam angle", 15, 5, 0.1, 0, "°CA"),
    ("iat", "Intake air temp", 17, 2, 0.75, -48, "°C"),
    ("coolant", "Coolant temp", 18, 2, 0.75, -48, "°C"),
    ("timing", "Ignition advance", 19, 3, 0.75, 0, "°"),
    ("throttle", "Throttle position", 20, 2, 0.392156, 0, "%"),
    ("maf_kgh", "Air mass", 21, 5, 0.1, 0, "kg/h"),
    ("torque", "Engine torque (indicated)", 23, 5, 0.0015259, 0, "%"),
    ("volts", "Battery voltage (engine computer)", 25, 2, 0.0942, 0, "V"),
    ("pedal_v", "Accelerator pedal sensor 1", 26, 5, 0.0048828, 0, "V"),
    ("radiator_out", "Radiator outlet temp", 28, 2, 0.75, -48, "°C"),
    ("oil_level_short", "Oil level (short average)", 45, 2, 0.29296875, 0, "mm"),
    ("oil_level_long", "Oil level (long average)", 46, 2, 0.29296875, 0, "mm"),
]
# 30 0E 01: oil condition sensor (OZNIV u8, OZTEMP s16 x0.1, OZPERM u16)
OIL_FIELDS = [
    ("oil_level_now", "Oil level (sensor now)", 3, 2, 0.29296875, 0, "mm"),
    ("oil", "Oil temp", 4, 7, 0.1, 0, "°C"),
]
# 22 40 2B: result order TBATT, UBATT, IBATT; the table gives each one's scaling but not its byte,
# so they are laid out end to end in that order (u8, u16, u16 = 5 bytes) and only used if the
# answer is exactly that long and the voltage is plausible.
IBS_FIELDS = [
    ("battery_temp", "Battery temp (sensor)", 3, 2, 0.75, -48, "°C"),
    ("battery_volts", "Battery voltage (sensor)", 4, 5, 0.00025, 6, "V"),
    ("battery_amps", "Battery current (sensor)", 6, 5, 0.08, -200, "A"),
]
IBS_DATA_LEN = 5


def _raw(ans: bytes, pos: int, dtype: int, big: bool = True) -> int | None:
    n = 2 if dtype in (5, 7) else 1
    if pos + n > len(ans):
        return None
    b = ans[pos:pos + n]
    v = int.from_bytes(b, "big" if big else "little")
    if dtype == 3 and v >= 0x80:
        v -= 0x100
    if dtype == 7 and v >= 0x8000:
        v -= 0x10000
    return v


def decode(ans: bytes, fields, big: bool = True) -> dict:
    """{key: {"value", "unit", "name"}} for every field the answer is long enough for."""
    out = {}
    for key, label, pos, dtype, fa, fb, unit in fields:
        r = _raw(ans, pos, dtype, big)
        if r is None:
            continue
        out[key] = {"value": round(r * fa + fb, 3 if abs(fa) < 0.01 else 2), "unit": unit, "name": label}
    return out


def byte_order(ans: bytes) -> bool:
    """True = big-endian (BMW's usual). The pedal sensor (0.3-4.8 V whenever the ignition is on)
    tells the two apart: only one order gives a plausible voltage."""
    big, little = _raw(ans, 26, 5, True), _raw(ans, 26, 5, False)
    if big is None:
        return True
    ok = lambda r: 0.15 <= r * 0.0048828 <= 5.0  # noqa: E731
    return not (not ok(big) and ok(little))


def check_answer(req: bytes, ans: bytes) -> None:
    """Raise ValueError unless ans is the positive answer to req (same identifier echoed)."""
    if not ans:
        raise ValueError("empty answer")
    if ans[0] == 0x7F:
        raise ValueError("refused (NRC %02X)" % (ans[2] if len(ans) > 2 else 0))
    n = {0x21: 1, 0x22: 2, 0x30: 2}.get(req[0], 1)
    if ans[0] != req[0] + 0x40 or ans[1:1 + n] != req[1:1 + n]:
        raise ValueError("unexpected answer %s" % ans.hex(" ").upper())


def read_engine(link, timeout: float = 1.5) -> tuple[dict, dict, dict]:
    """Read the main DME block. Returns (values, raw, errors)."""
    values, raw, errors = {}, {}, {}
    try:
        ans = link.kwp(DME, MESSWERTE, timeout)
        raw["dme-4000"] = ans.hex(" ").upper()
        check_answer(MESSWERTE, ans)
        if len(ans) < 30:
            raise ValueError("answer too short (%d bytes)" % len(ans))
        big = byte_order(ans)
        values.update(decode(ans, MESSWERTE_FIELDS, big))
        if "maf_kgh" in values:
            values["maf"] = {"value": round(values["maf_kgh"]["value"] / 3.6, 2), "unit": "g/s", "name": "Mass air flow"}
        if not big:
            raw["byte-order"] = "little-endian (pedal sensor check)"
    except (OSError, ValueError) as e:
        errors["dme-4000"] = str(e) or "no answer"
    return values, raw, errors


def read_oil(link, timeout: float = 1.5) -> tuple[dict, dict, dict]:
    values, raw, errors = {}, {}, {}
    try:
        ans = link.kwp(DME, OIL, timeout)
        raw["dme-oil"] = ans.hex(" ").upper()
        check_answer(OIL, ans)
        values.update(decode(ans, OIL_FIELDS))
        if "oil" in values and not -40 <= values["oil"]["value"] <= 170:
            del values["oil"]
    except (OSError, ValueError) as e:
        errors["dme-oil"] = str(e) or "no answer"
    return values, raw, errors


def read_ibs(link, timeout: float = 1.5) -> tuple[dict, dict, dict]:
    values, raw, errors = {}, {}, {}
    try:
        ans = link.kwp(DME, IBS, timeout)
        raw["ibs"] = ans.hex(" ").upper()
        check_answer(IBS, ans)
        if len(ans) - 3 != IBS_DATA_LEN:
            raise ValueError("battery sensor answer is %d bytes, layout expects %d; kept raw" % (len(ans) - 3, IBS_DATA_LEN))
        v = decode(ans, IBS_FIELDS)
        if not 6 <= v.get("battery_volts", {}).get("value", 0) <= 17:
            raise ValueError("battery sensor layout doesn't fit (voltage implausible); kept raw")
        values.update(v)
    except (OSError, ValueError) as e:
        errors["ibs"] = str(e) or "no answer"
    return values, raw, errors
