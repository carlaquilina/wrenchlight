"""BMW diagnostic jobs for the E70 4.8i, with where each request comes from.

Nothing here is sent to a car by itself. `server` / `service` decide what may run.

Evidence labels (keep them exact, the UI and tests rely on them):
  CAPTURED_TARGET  - captured on Carl's E70 / that exact module
  REAL_OTHER       - real-car tested, on a different car or ECU (named in `tested_on`)
  SGBD_DERIVED     - taken from the target SGBD's own job documentation or source code;
                     not verified on a real target car
  SIMULATOR        - simulator only
  NO_SOURCE        - unverified, or no source found

Sources:
  BMWDB  = bmw-unified-db v1.2.0 (github.com/gediz/bmw-unified-db, MIT code; its data is
           decoded from BMW SGBD files). Rows: table `job` (description) for sgbd n62_tue2,
           emf_70, frm_70; table `vehicle_ecu` (E70SGET.000) maps E70 group 8BMOT -> n62_tue2,
           EMF -> emf_70, FRM -> frm_70; table `routing` (T_GRTB.PRG) gives the addresses.
  K15    = Expos-AI/Klemme15 @ 310a78f2, tools/service-catalog/build_service.py lines 151-155:
           native "31 30 00 10 00" / expect "71 30" accepted by an MSV70 (N52) in an E90 325i.
           Klemme15 lists n62_tue / n62_tue2 WITHOUT a native request (BMW files only).
  M3C    = forums.m3cutters.co.uk thread 240363: Tool32 on MSS60 shows
           _TEL_AUFTRAG "8A 12 F1 31 30 00 00 00 10 00 00 00 00" (10-byte payload), although
           BMW's own MSS60 job comment says "$31 30 00 10 00". So a job comment is not proof
           of the bytes the job really sends.

Addresses (BMWDB routing, chassis E70): DME 0x12, DSC 0x29, EMF 0x2A, KOMBI 0x60,
FRM 0x72, IHKA 0x78. The adaptive headlight motors (SMC left/right, E70 groups
LSMC/RSMC) have no address of their own: they sit behind the FRM's LIN gateway
(KWP service $A6), whose framing is not documented in any source we have.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass

CAPTURED_TARGET = "Captured on target E70/module"
REAL_OTHER = "Real-car tested, different car or ECU"
SGBD_DERIVED = "Derived from the target SGBD or source code; not verified on a real target car"
SIMULATOR = "Simulator-only"
NO_SOURCE = "Unverified or no source found"

READ_SERVICES = {0x1A, 0x17, 0x18, 0x21, 0x22}


@dataclass(frozen=True)
class Job:
    key: str
    sgbd: str            # BMW SGBD variant the request belongs to
    address: int
    job: str             # BMW job name
    request: bytes | None  # KWP2000 payload (no BMW-FAST header/checksum); None = not known
    evidence: str
    source: str
    what: str
    results: tuple[str, ...] = ()  # BMW result names, units and ranges, for decoding later
    tested_on: str = ""

    @property
    def read_only(self) -> bool:
        return self.request is not None and self.request[0] in READ_SERVICES

    def to_dict(self) -> dict:
        return {"key": self.key, "sgbd": self.sgbd, "address": "%02X" % self.address, "job": self.job,
                "request": self.request.hex(" ").upper() if self.request else None,
                "evidence": self.evidence, "source": self.source, "what": self.what,
                "results": list(self.results), "tested_on": self.tested_on, "read_only": self.read_only}


def _b(text: str) -> bytes:
    return bytes.fromhex(text)


DME, DSC, EMF, KOMBI, FRM, IHKA = 0x12, 0x29, 0x2A, 0x60, 0x72, 0x78
VGSG, EHC, CAS = 0x19, 0x38, 0x40

JOBS: list[Job] = [
    # --- DME n62_tue2 (ME9.2.3): battery --------------------------------------------
    Job("dme-battery-pm1", "n62_tue2", DME, "STATUS_SYSTEMCHECK_PM_INFO_1", _b("22 40 22"), SGBD_DERIVED,
        "BMWDB job description '0x224022'",
        "Power management field 1, includes the km at the last 5 battery replacements",
        ("STAT_BATTERIETAUSCH_LETZTER_WERT .. _FUENFTLETZTER_WERT: 0-655350 km",
         "STAT_KM_STAND_AKTUELL_WERT: 0-655350 km",
         "STAT_BATTERIELADUNG_GESAMT_WERT / ENTLADUNG: 0-19088 Ah")),
    Job("dme-battery-pm2", "n62_tue2", DME, "STATUS_SYSTEMCHECK_PM_INFO_2", _b("22 40 23"), SGBD_DERIVED,
        "BMWDB job description '0x224023'",
        "Power management field 2: registered capacity, state of health, state of charge",
        ("STAT_BATTERIE_KAPAZITAET_WERT: 0-255 Ah", "STAT_SOH_WERT: -50..49.6 %",
         "STAT_SOC_FIT_WERT: 0-100 %", "STAT_KALIBRIER_EVENT_CNT_WERT: 0-255")),
    Job("dme-battery-bze", "n62_tue2", DME, "_STATUS_BZEINFO", _b("22 40 1A"), SGBD_DERIVED,
        "BMWDB job description '0x22401A'",
        "Battery condition detection: capacity loss over the last 5 starts",
        ("STAT_QV_OUT_M_WERT: 0-99.6 %", "STAT_QV_OUT_1..5_WERT: Ah")),
    Job("dme-ubatt", "n62_tue2", DME, "STATUS_UBATT", _b("22 40 00"), SGBD_DERIVED,
        "BMWDB job description '0x224000'", "Battery voltage seen by the DME"),
    Job("dme-ibs", "n62_tue2", DME, "STATUS_MESSWERTE_IBS", _b("22 40 2B"), SGBD_DERIVED,
        "BMWDB job description '0x22402B'", "Battery sensor: temperature, voltage, current"),
    Job("dme-battery-register", "n62_tue2", DME, "STEUERN_BATTERIETAUSCH_REGISTRIEREN", _b("31 30 00 10 00"),
        SGBD_DERIVED,
        "BMWDB job description '0x3130001000' (needs ignition on, engine speed 0); "
        "same payload accepted by MSV70/N52 in K15; M3C shows a job comment can differ from the real telegram",
        "Register a replacement battery (write). Never runs until captured on the target DME.",
        ("JOB_STATUS", "_TEL_AUFTRAG", "_TEL_ANTWORT"),
        tested_on="MSV70 (N52), E90 325i, per K15 - not the N62"),
    # --- CBS: who owns which item (BMW CBS_RESET argument text, n62_tue2/komb70) ----------
    Job("cbs-read-dme", "n62_tue2", DME, "CBS_DATEN_LESEN", None, NO_SOURCE,
        "BMWDB: KWP $22 ReadDataByCommonIdentifier, identifier not documented", "CBS item kept by the DME (engine oil)"),
    Job("cbs-read-dsc", "dxc_70", DSC, "CBS_DATEN_LESEN", None, NO_SOURCE,
        "BMWDB: KWP $22, identifier not documented", "CBS items kept by DSC (front and rear brake pads)"),
    Job("cbs-read-ihka", "ihka70", IHKA, "CBS_DATEN_LESEN", None, NO_SOURCE,
        "BMWDB: KWP $22, identifier not documented", "CBS item kept by climate control (microfilter)"),
    Job("cbs-read-kombi", "komb70", KOMBI, "CBS_DATEN_LESEN", None, NO_SOURCE,
        "BMWDB: KWP $22, identifier not documented", "CBS items kept by the cluster (brake fluid, vehicle check, ...)"),
    # --- EMF emf_70 ---------------------------------------------------------------
    Job("emf-force-reached", "emf_70", EMF, "STATUS_FESTELLKRAFT_LESEN", _b("22 00 01"), SGBD_DERIVED,
        "BMWDB job description '$22 ... $0001 F_ERREICHT'", "Clamping force reached", ("STAT_F_ERREICHT_WERT: 0-65535 N",)),
    Job("emf-force-release", "emf_70", EMF, "STATUS_LETZTE_LOESEKRAFT", _b("22 00 14"), SGBD_DERIVED,
        "BMWDB '$22 ... $0014 F_LOESE'", "Last release force", ("STAT_LETZTE_LOESEKRAFT_WERT: 0-65535 N",)),
    Job("emf-force-apply", "emf_70", EMF, "STATUS_LETZTE_ANZUGSKRAFT", _b("22 00 15"), SGBD_DERIVED,
        "BMWDB '$22 ... $0015 F_ANZ'", "Last apply force", ("STAT_LETZTE_ANZUGSKRAFT_WERT: 0-65535 N",)),
    Job("emf-force-now", "emf_70", EMF, "STATUS_AKTUELLE_ISTKRAFT", _b("22 00 16"), SGBD_DERIVED,
        "BMWDB '$22 ... $0016 F_IST'", "Current force", ("STAT_AKTUELLE_ISTKRAFT_WERT: 0-65535 N",)),
    Job("emf-count-apply-button", "emf_70", EMF, "STATUS_BETAETIGUNGSZAEHLER_ANZ", _b("22 00 17"), SGBD_DERIVED,
        "BMWDB '$22 ... $0017'", "Button presses, apply direction"),
    Job("emf-count-release-button", "emf_70", EMF, "STATUS_BETAETIGUNGSZAEHLER_LOES", _b("22 00 18"), SGBD_DERIVED,
        "BMWDB '$22 ... $0018'", "Button presses, release direction"),
    Job("emf-count-applies", "emf_70", EMF, "STATUS_ANZAHL_FESTSTELLVORGAENGE", _b("22 00 19"), SGBD_DERIVED,
        "BMWDB '$22 ... $0019'", "Number of applications", ("STAT_ANZAHL_FESTSTELLVORGAENGE_WERT: 0-4294967295",)),
    Job("emf-count-emergency", "emf_70", EMF, "STATUS_ANZAHL_NOTENTRIEGELUNGEN", _b("22 00 20"), SGBD_DERIVED,
        "BMWDB '$22 ... $0020'", "Emergency releases"),
    Job("emf-count-degraded", "emf_70", EMF, "STATUS_ANZAHL_DEGRADED_MODI", _b("22 00 21"), SGBD_DERIVED,
        "BMWDB '$22 ... $0021'", "Times the brake ran in a degraded mode"),
    # Motor current and button state use KWP $30 InputOutputControl (ReportCurrentState).
    # $30 can also drive outputs, so the read-only guard keeps it blocked.
    Job("emf-motor-current", "emf_70", EMF, "STATUS_MOTORSTROM", None, SGBD_DERIVED,
        "BMWDB '$30 ... $31 I_MOT $01 RCS' (exact byte order not stated)", "Motor current",
        ("STAT_AD_I_MOT_WERT: 0-65535, unit 100 mA",)),
    # --- FRM frm_70 --------------------------------------------------------------
    Job("frm-faults", "frm_70", FRM, "FS_LESEN", _b("18 02 FF FF"), SGBD_DERIVED,
        "BMWDB '$18 ReadDiagnosticTroubleCodesByStatus'; 18 02 FF FF is the payload Wrenchlight already uses",
        "Fault memory, includes 9CC1/9CC2 (left/right headlight SMC reports a fault)"),
    Job("frm-ahl-status", "frm_70", FRM, "STATUS_FLC_FLA_AHL", None, SGBD_DERIVED,
        "BMWDB '$30 ... $01 ReportCurrentState $28' (order not stated, $30 blocked)", "Whether AHL is active"),
    Job("smc-step-losses", "frm_70", FRM, "STATUS_SCHRITTVERLUSTE_SMC", None, SGBD_DERIVED,
        "BMWDB '$A6 LINGateway $30 $01 $53' (gateway framing not documented)",
        "Lost steps per range for the left or right headlight motor"),
    Job("smc-info-memory", "frm_70", FRM, "IS_LESEN_SMC_L_LEAR", None, SGBD_DERIVED,
        "BMWDB '$A6 LINGateway $22 $2000' (gateway framing not documented)",
        "The headlight motor's own info memory (left; _R_ for right)"),
    # --- EHC ehc_70: rear air suspension (no pressure sensors; heights only) ----------
    Job("ehc-heights", "ehc_70", EHC, "STATUS_ANALOGWERTE", _b("21 C0"), SGBD_DERIVED,
        "BMWDB job description '$21 ReadDataByLocalIdentifier $C0'",
        "Air suspension: rear left and right ride height, battery and sensor supply voltage",
        ("STAT_ANALOG_RL: mm", "STAT_ANALOG_RR: mm", "STAT_ANALOG_U_KL30: mV",
         "STAT_ANALOG_USENS1: mV", "STAT_ANALOG_USENS2: mV")),
    Job("ehc-filters", "ehc_70", EHC, "STATUS_FILTERWERTE", _b("21 C1"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier $C1'",
        "Air suspension: filtered heights the levelling works from",
        ("STAT_FASTFILTER_RL / _RR", "STAT_SLOWFILTER_RL / _RR", "STAT_A_QUER")),
    Job("ehc-controller", "ehc_70", EHC, "STATUS_REGLERWERTE", _b("21 C2"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier $C2'",
        "Air suspension: what the levelling is doing now (mode, ignition, doors, speed, command per side)",
        ("STAT_STATE_MODE", "STAT_STATE_CMD_LEFT", "STAT_STATE_CMD_RIGHT", "STAT_STATE_SPEED")),
    Job("ehc-plausibility", "ehc_70", EHC, "STATUS_PLAUSIWERTE", _b("21 C3"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier $C3'",
        "Air suspension: how long it has been levelling, one-sided levelling time, height change per side",
        ("STAT_PLAUS_CTRLACTIVITY_TIME: x30 ms", "STAT_PLAUS_CTRL1SIDE_TIME: x30 ms",
         "STAT_PLAUS_HL_DELTA: mm", "STAT_PLAUS_HR_DELTA: mm")),
    Job("ehc-leak", "ehc_70", EHC, "GROBLECK_LESEN", _b("22 10 01"), SGBD_DERIVED,
        "BMWDB '$22 ReadDataByCommonIdentifier $1001 Grobleck'",
        "Air suspension: big-leak record", ("BYTE1", "BYTE2", "BYTE3")),
    # --- DME n62_tue2: adaptations (read-only) -------------------------------------
    Job("dme-cam-adaptation", "n62_tue2", DME, "STATUS_NOCKENWELLE_ADAPTION", _b("22 40 06"), SGBD_DERIVED,
        "BMWDB job description '0x224006'", "VANOS: learned intake and exhaust cam stop positions",
        ("STAT_VSEADP_WERT / STAT_VSEADP2_WERT (intake, banks 1/2)",
         "STAT_VSAADP_WERT / STAT_VSAADP2_WERT (exhaust, banks 1/2)")),
    Job("dme-idle-adjust", "n62_tue2", DME, "STATUS_LL_ABGLEICH", _b("22 5F F0"), SGBD_DERIVED,
        "BMWDB job description '0x225FF0'", "Idle speed offsets (normal, A/C, low battery, in gear)",
        ("STAT_DNLLMV_WERT: -128..127 rpm", "STAT_DNSACMV_WERT: rpm", "STAT_DNSLBV_WERT: rpm",
         "STAT_DNFSACMV_WERT: rpm", "STAT_DNFSMV_WERT: rpm")),
    # --- VGSG vgsg70: xDrive transfer case ------------------------------------------
    Job("vgsg-clutch", "vgsg70", VGSG, "STATUS_KUPPLUNG", _b("21 01"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier LID01'", "Transfer case: status and error flags",
        ("STAT_ERR_INFO_DXC_WERT", "STAT_STATUS_INFO_DXC_WERT")),
    Job("vgsg-actuator", "vgsg70", VGSG, "STATUS_VG_AKTUATOR_POSITION", _b("21 03"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier LID03'", "Transfer case: actuator position",
        ("STAT_AKTUATOR_POSITION_WERT",)),
    Job("vgsg-oil-temp", "vgsg70", VGSG, "STATUS_VG_OEL_TEMP", _b("21 06"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier LID06'", "Transfer case: oil temperature",
        ("STAT_OEL_TEMP_WERT",)),
    Job("vgsg-clutch-load", "vgsg70", VGSG, "STATUS_T_BELASTUNG_KUPPLUNG", _b("21 07"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier LID07'", "Transfer case: clutch heat load",
        ("STAT_THERMISCHE_BELASTUNG_KUPPLUNG_WERT",)),
    Job("vgsg-clutch-wear", "vgsg70", VGSG, "STATUS_LT_LAMELLEN_INTEGRATOREN", _b("21 1F"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier LID1F'", "Transfer case: lifetime clutch plate wear counters",
        ("STAT_LT_LAMELLE_1_WERT", "STAT_LT_LAMELLE_2_WERT", "STAT_LT_LAMELLE_3_WERT")),
    Job("vgsg-calibration", "vgsg70", VGSG, "STATUS_KALIBRIERUNG", _b("21 21"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier LID21'", "Transfer case: calibration status",
        ("STAT_KALIB_INFO_WERT",)),
    # --- KOMBI komb70: instrument cluster ----------------------------------------
    Job("kombi-odometer", "komb70", KOMBI, "STATUS_ABSOLUTER_GWSZ", _b("21 0B"), SGBD_DERIVED,
        "BMWDB job description 'KWP2000 0x21, 0x0B'", "Odometer kept by the instrument cluster",
        ("STAT_GWSZ_WERT: km",)),
    Job("kombi-cc-active", "komb70", KOMBI, "STATUS_CHECKCONTROL_LESEN", _b("21 09"), SGBD_DERIVED,
        "BMWDB job description 'KWP2000: $21, $09'", "Check-control messages showing now",
        ("STAT_CC_ID_ANZAHL", "STAT_CC_NUMMERN: 2 bytes per message")),
    Job("kombi-cc-history", "komb70", KOMBI, "STATUS_CHECKCONTROL_HISTORY", _b("21 0F"), SGBD_DERIVED,
        "BMWDB job description 'KWP2000: $21, $0F'", "Check-control message history with the km of each",
        ("STAT_ANZAHL_WERT", "STAT_CC_ID_n", "STAT_GWSZ_STAND_WERT_n: km, 8 km steps")),
    Job("kombi-weekly-km", "komb70", KOMBI, "STATUS_CBS_WOCHEN_KM", _b("21 B0"), SGBD_DERIVED,
        "BMWDB job description 'KWP2000 $21 $B0'", "Average km per week and per quarter, used by the service display"),
    Job("kombi-tank", "komb70", KOMBI, "STATUS_TANKINHALT", _b("21 0A"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier $0A Tankinhalt'", "Fuel level senders 1 and 2 in litres"),
    Job("kombi-voltage", "komb70", KOMBI, "STATUS_KLEMMENSPANNUNG", _b("21 21"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier $21 Klemmenspannung'", "Supply voltage at the cluster (mV)"),
    Job("kombi-outside-temp", "komb70", KOMBI, "STATUS_A_TEMP_LESEN", _b("21 22"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier $22 A-Temp'", "Outside temperature, shown and raw (0.5 C steps)"),
    Job("kombi-kl30-hours", "komb70", KOMBI, "STATUS_KL30_H_ZAEHLER", _b("21 0D"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier $0D Kl.30 Stundenzaehler'", "Hours the cluster has had battery power"),
    # --- DME n62_tue2: routine status and more battery memory ----------------------
    Job("dme-ibs-ident", "n62_tue2", DME, "IDENT_IBS", _b("22 40 21"), SGBD_DERIVED,
        "BMWDB job description '0x224021'", "Battery sensor (IBS) part number and software"),
    Job("dme-gen-info", "n62_tue2", DME, "_STATUS_GENINFO", _b("22 40 1B"), SGBD_DERIVED,
        "BMWDB job description '0x22401B'", "Alternator diagnosis memory"),
    Job("dme-igr-info", "n62_tue2", DME, "_STATUS_IGRINFO", _b("22 40 16"), SGBD_DERIVED,
        "BMWDB job description '0x224016'", "Intelligent alternator control memory"),
    Job("dme-vvt-learn-status", "n62_tue2", DME, "STATUS_VVT_ANSCHLAG", _b("21 1B"), SGBD_DERIVED,
        "BMWDB job description '0x211B'", "Valvetronic stop learning: status"),
    Job("dme-disa-learn-status", "n62_tue2", DME, "STATUS_DISA_ANSCHLAG", _b("21 2A"), SGBD_DERIVED,
        "BMWDB job description '0x212A'", "Intake flap (DISA) stop learning: status"),
    Job("dme-leak-test-status", "n62_tue2", DME, "STATUS_SYSTEMCHECK_DMTL", _b("21 19"), SGBD_DERIVED,
        "BMWDB job description '0x2119'", "Fuel tank leak test: status and result"),
    Job("dme-basic-adapt-status", "n62_tue2", DME, "STATUS_SYSTEMCHECK_GRUNDADAPT", _b("21 27"), SGBD_DERIVED,
        "BMWDB job description '0x2127'", "Basic adaptations: status"),
    # --- CAS ---------------------------------------------------------------------
    Job("cas-key-battery", "cas", CAS, "STATUS_SCHLUESSEL_BATTERIEZUSTAND", _b("21 22"), SGBD_DERIVED,
        "BMWDB '$21 ReadDataByLocalIdentifier LocalIdentifier $22' (1 byte)", "Remote key battery state"),
]

BY_KEY = {j.key: j for j in JOBS}

# FRM fault codes that matter for the adaptive headlights (BMWDB `dtc`, sgbd frm_70).
FRM_AHL_FAULTS = {
    0x9CC1: "The left headlight's motor electronics (SMC) report a fault",
    0x9CC2: "The right headlight's motor electronics (SMC) report a fault",
    0x9CD1: "Left headlight motor has a different VIN than the light module",
    0x9CD2: "Right headlight motor has a different VIN than the light module",
    0x9CB2: "Headlight levelling sensor faulty",
    0x9CB7: "Headlight levelling driver fault",
}


class ReadError(RuntimeError):
    pass


def read_data(request: bytes, response: bytes) -> bytes:
    """Validate a KWP2000 read answer and return its data bytes.

    ISO 14230-3: $22 ReadDataByCommonIdentifier answers 0x62 + the 2-byte identifier asked for;
    $21 ReadDataByLocalIdentifier answers 0x61 + the 1-byte local identifier. A negative answer
    is 7F <service> NRC. Nothing here decides what the data bytes mean: that needs a capture
    from the target module."""
    if request[:1] == b"\x22" and len(request) == 3:
        n = 2
    elif request[:1] == b"\x21" and len(request) == 2:
        n = 1
    else:
        raise ValueError("not a $21 or $22 request: %s" % request.hex(" "))
    sid = request[0]
    if len(response) >= 3 and response[0] == 0x7F and response[1] == sid:
        raise ReadError("Module refused the read (NRC %02X)" % response[2])
    if len(response) < 1 + n or response[0] != sid + 0x40:
        raise ReadError("Unexpected answer: %s" % response.hex(" ").upper())
    if response[1:1 + n] != request[1:1 + n]:
        raise ReadError("Answer is for identifier %s, not %s" % (response[1:1 + n].hex().upper(), request[1:1 + n].hex().upper()))
    return bytes(response[1 + n:])


# Carl approved these reads on 2026-12-01 ("Yes, reads only"): $22 requests taken from BMW's
# job notes, shown as raw bytes until a capture from his car confirms how to decode them.
# 2026-12-11: extended to $21 local-identifier reads (EHC, VGSG, CAS) for ProTool parity; still
# read services only, never $30 (InputOutputControl can drive outputs).
APPROVED_READS = tuple(j.key for j in JOBS if j.read_only and j.request[0] in (0x21, 0x22))
CAPTURE_DIR = os.path.expanduser("~/Wrenchlight/captures")


def readings() -> list[dict]:
    return [BY_KEY[k].to_dict() for k in APPROVED_READS]


def run_read(link, key: str, capture_dir: str = CAPTURE_DIR) -> dict:
    """Send one approved read and save the exchange, so it can become evidence."""
    if key not in APPROVED_READS:
        raise ReadError("Unknown or not approved reading %r" % key)
    j = BY_KEY[key]
    out = j.to_dict()
    out["time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        resp = link.kwp(j.address, j.request, 2.0)
        out["reply"] = resp.hex(" ").upper()
        out["data"] = read_data(j.request, resp).hex(" ").upper()
        out["ok"] = True
    except (ReadError, TimeoutError) as e:
        out["ok"], out["error"] = False, str(e) or "no answer"
    os.makedirs(capture_dir, exist_ok=True)
    with open(os.path.join(capture_dir, "%s-%s.json" % (time.strftime("%Y%m%d-%H%M%S"), key)), "w") as fh:
        json.dump(out, fh, indent=2)
    return out


# --- Every module's read jobs (generated by tools/make_module_reads.py from BMW's job headers) ---
MODULE_READS_FILE = os.path.join(os.path.dirname(__file__), "web", "module-reads.json")
_MODULE_READS: dict | None = None


def module_reads() -> dict:
    """The catalogue of $21/$22 reads for every E70 module: titles, requests, BMW result names."""
    global _MODULE_READS
    if _MODULE_READS is None:
        with open(MODULE_READS_FILE, encoding="utf-8") as fh:
            _MODULE_READS = json.load(fh)
    return _MODULE_READS


def run_module_read(link, sgbd: str, job: str, capture_dir: str = CAPTURE_DIR) -> dict:
    """Send one read from the catalogue. Only $21/$22 requests listed there can go out."""
    for m in module_reads()["modules"]:
        if m["sgbd"] != sgbd:
            continue
        for j in m["jobs"]:
            if j["job"] != job:
                continue
            req = bytes.fromhex(j["req"])
            if not ((req[0] == 0x22 and len(req) == 3) or (req[0] == 0x21 and len(req) == 2)):
                raise ReadError("Not a read: %s" % j["req"])
            addr = int(m["address"], 16)
            out = {"sgbd": sgbd, "job": job, "title": j["title"], "address": m["address"],
                   "request": j["req"], "results": j["results"], "time": time.strftime("%Y-%m-%d %H:%M:%S")}
            try:
                resp = link.kwp(addr, req, 2.0)
                out["reply"] = resp.hex(" ").upper()
                out["data"] = read_data(req, resp).hex(" ").upper()
                out["ok"] = True
            except (ReadError, TimeoutError) as e:
                out["ok"], out["error"] = False, str(e) or "no answer"
            os.makedirs(capture_dir, exist_ok=True)
            name = "%s-%s-%s.json" % (time.strftime("%Y%m%d-%H%M%S"), sgbd, job.lower())
            with open(os.path.join(capture_dir, name), "w") as fh:
                json.dump(out, fh, indent=2)
            return out
    raise ReadError("Unknown reading %s/%s" % (sgbd, job))
