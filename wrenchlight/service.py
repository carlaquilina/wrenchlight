"""Service functions, adaptations and coding: everything that changes something in the car.

Safety rules, in order:
1. A function only runs after a read-only check in this connection found the module(s) it needs.
2. The person confirms on screen (the API needs the function's key back as `confirm`).
3. Before any change, what we can read is saved to ~/Wrenchlight/backups.
4. The link hands out only the services a function's own steps use (links.Link.kwp permit),
   and reprogramming services are never allowed at all.

`status` says how far each function has come:
  ready     - commands are standard and proven; runs after the check.
  unproven  - commands come from public sources but aren't proven on an E70. Never runs:
              Carl's rule (2026-12-01) is that nothing unproven is ever sent to a car.
  trial     - bytes taken from BMW's own job notes (SGBD job text and argument tables), not yet
              seen on a real E70. Runs only if Carl has approved that function as a trial
              (TRIAL_APPROVED), after the check and the on-screen confirmation, and the exchange is
              saved so it becomes evidence. Once it works on his car it becomes "ready".
  planned   - listed so people can see what's coming; can't run yet.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

from . import modules
from .diag import DiagError, Diagnostics, _check

BACKUP_DIR = os.path.expanduser("~/Wrenchlight/backups")
ALL_MODULES = -1  # a step addressed to every module that answered the check


@dataclass(frozen=True)
class Step:
    module: int
    request: bytes
    timeout: float = 3.0
    what: str = ""


@dataclass(frozen=True)
class Function:
    key: str
    group: str  # service | component | adaptation | coding
    title: str
    summary: str
    risk: str  # low | medium | high
    module: int  # address, or ALL_MODULES
    before: tuple[str, ...] = ()
    steps: tuple[Step, ...] = ()
    status: str = "planned"
    backup_reads: tuple[bytes, ...] = ()

    def to_dict(self) -> dict:
        return {"key": self.key, "group": self.group, "title": self.title, "summary": self.summary,
                "risk": self.risk, "before": list(self.before), "status": self.status,
                "module": "all" if self.module == ALL_MODULES else modules.label(self.module)}


IGNITION = "Ignition on, engine off"
CHARGER = "A battery charger is connected (the battery must not drop below 12.5 V)"
PARKED = "The car is parked, in P, with the handbrake on"
CLEAR_WINDOW = "Nobody's hands or anything else are near the driver's window"

# Trial functions Carl has approved to send (see `status` above).
TRIAL_APPROVED: frozenset[str] = frozenset({"window-driver-open", "window-driver-close"})  # Carl, 2026-12-11

# FRM (frm_70) STEUERN_FENSTERHEBER: "$30 InputOutputControlByLocalIdentifier $07 ShortTermAdjustment
# $0A", arguments in order RICHTUNG_FH_FAT, ANSTEUER_ZEIT_FAT (x100 ms), RICHTUNG_FH_BFT,
# ANSTEUER_ZEIT_BFT, IM_PANIK_MODUS; table FH_RICHTUNG: 00 neutral, 01 open, 03 close.
# KWP2000 puts the local identifier before the control parameter: 30 0A 07 ...
# STATUS_FENSTERHEBER is the matching ReportCurrentState read: 30 0A 01.
# PROVEN 2026-12-11: Carl ran open and close on his E70 and both worked. This confirms the $30
# layout <LID> <control> <args in job order> on the FRM, the base for the other $30 jobs.
FRM = 0x72
WINDOW_STATUS = bytes([0x30, 0x0A, 0x01])


def _window(direction: int, tenths: int = 10, passenger: bool = False) -> bytes:
    if passenger:  # RICHTUNG_FH_BFT, ANSTEUER_ZEIT_BFT are the job's 3rd and 4th arguments
        return bytes([0x30, 0x0A, 0x07, 0x00, 0x00, direction, tenths, 0x00])
    return bytes([0x30, 0x0A, 0x07, direction, tenths, 0x00, 0x00, 0x00])

FUNCTIONS: list[Function] = [
    # --- service -------------------------------------------------------
    Function("clear-all-faults", "service", "Clear all fault memories",
             "Erases the stored fault codes in every module that answers. Faults that are still "
             "present come back. Read and save the faults first if you want a record.",
             "low", ALL_MODULES, (IGNITION,),
             (Step(ALL_MODULES, bytes([0x14, 0xFF, 0xFF]), 3.0, "Clear fault memory"),), "ready"),
    # CBS on the E70: each item is kept by its own module (BMW's CBS_RESET job text in n62_tue2/komb70:
    # cluster items Brfl, ZKrz, Sic, Kfl, TUV, AU, Ueb; external items Oel, Br_v, Br_h, Filt...).
    # See bmwjobs.py. The $22/$2E identifiers aren't documented anywhere we have, so these stay planned.
    Function("cbs-reset-oil", "service", "Reset the engine oil service",
             "Resets the engine oil service after an oil change. On the E70 the engine computer keeps this "
             "item, not the instrument cluster.",
             "low", modules.DME, (IGNITION,)),
    Function("cbs-reset-brakes", "service", "Reset the brake pad service",
             "Resets the front or rear brake pad service after new pads and wear sensor. On the E70 the "
             "stability control (DSC) keeps these items.",
             "low", 0x29, (IGNITION,)),
    Function("cbs-reset-microfilter", "service", "Reset the microfilter service",
             "Resets the cabin microfilter service after a new filter. On the E70 the climate control keeps it.",
             "low", 0x78, (IGNITION,)),
    Function("cbs-reset-cluster", "service", "Reset brake fluid or vehicle check",
             "Resets the items the instrument cluster keeps itself: brake fluid, vehicle check and the "
             "statutory inspections.",
             "low", 0x60, (IGNITION,)),
    Function("battery-history", "service", "Battery registration history",
             "Shows the mileage of the last five battery registrations the engine computer remembers, "
             "so you can see whether a replacement was registered. Read-only.",
             "low", modules.DME, (IGNITION,)),
    Function("battery-register", "service", "Register a new battery",
             "Tells the engine computer a new battery is fitted so it charges it correctly. Do this "
             "every time the battery is replaced.",
             "low", modules.DME, (IGNITION, "The new battery is the same type and size as the old one")),
    # --- component tests ----------------------------------------------
    Function("emf-values", "component", "Parking brake: live values",
             "Shows what the electric parking brake module sees: motor current, clamping force, "
             "switch and position. Read-only.",
             "low", 0x2A, (IGNITION,)),
    Function("emf-release-apply", "component", "Parking brake: release and apply",
             "Commands the parking brake motor to release or apply while you watch the values, to "
             "find a sticking caliper, a weak motor or a bad switch.",
             "medium", 0x2A, (IGNITION, "The car is on level ground, in P, with the wheels chocked")),
    # --- adaptations ---------------------------------------------------
    Function("egs-adapt-reset", "adaptation", "Reset gearbox adaptations",
             "Clears the shift adaptations the ZF 6HP has learned. Useful after a fluid change. "
             "Shifts can feel firm for the first drives while it relearns.",
             "medium", 0x18, (IGNITION, PARKED)),
    Function("valvetronic-learn", "adaptation", "Valvetronic stop learning",
             "Relearns the end stops of the N62 Valvetronic motors, needed after replacing a motor, "
             "sensor or eccentric shaft. The motors move during the test.",
             "medium", modules.DME, (IGNITION, CHARGER)),
    Function("throttle-adapt-reset", "adaptation", "Reset throttle adaptation",
             "Clears the learned throttle values, for example after cleaning the throttle body.",
             "medium", modules.DME, (IGNITION,)),
    Function("fuel-trim-reset", "adaptation", "Reset fuel trim adaptations",
             "Clears the learned fuel mixture corrections, for example after fixing a vacuum leak.",
             "medium", modules.DME, (IGNITION,)),
    Function("ehc-ride-height", "adaptation", "Calibrate rear ride height",
             "Calibrates the rear air suspension height sensors. Needs the car on level ground and "
             "a tape measure.",
             "medium", 0x38, ("The car is on level ground, doors closed", IGNITION, CHARGER)),
    Function("window-init", "adaptation", "Initialise windows",
             "Teaches the windows their end positions again so one-touch and anti-trap work, after "
             "a battery disconnect or a regulator change.",
             "low", 0x00, (IGNITION, "All doors closed")),
    # --- component tests ----------------------------------------------
    # Carl (2026-12-11): start with simple commands like the driver's window to prove the write path.
    Function("window-driver-open", "component", "Driver's window: open for 1 second",
             "Moves the driver's window down for one second, with anti-trap protection on, then "
             "reads the window status. Proven on Carl's E70.",
             "low", FRM, (IGNITION, "All doors closed", CLEAR_WINDOW),
             (Step(FRM, _window(0x01), 3.0, "Driver's window down for 1 s"),), "ready",
             backup_reads=(WINDOW_STATUS,)),
    Function("window-driver-close", "component", "Driver's window: close for 1 second",
             "Moves the driver's window up for one second, with anti-trap protection on, then "
             "reads the window status.",
             "low", FRM, (IGNITION, "All doors closed", CLEAR_WINDOW),
             (Step(FRM, _window(0x03), 3.0, "Driver's window up for 1 s"),), "ready",
             backup_reads=(WINDOW_STATUS,)),
    Function("window-passenger-open", "component", "Passenger's window: open for 1 second",
             "Moves the front passenger's window down for one second, with anti-trap protection on, "
             "then reads the window status. Same BMW job as the driver's window.",
             "low", FRM, (IGNITION, "All doors closed", "Nobody's hands or anything else are near the passenger's window"),
             (Step(FRM, _window(0x01, passenger=True), 3.0, "Passenger's window down for 1 s"),), "trial",
             backup_reads=(WINDOW_STATUS,)),
    Function("window-passenger-close", "component", "Passenger's window: close for 1 second",
             "Moves the front passenger's window up for one second, with anti-trap protection on, "
             "then reads the window status.",
             "low", FRM, (IGNITION, "All doors closed", "Nobody's hands or anything else are near the passenger's window"),
             (Step(FRM, _window(0x03, passenger=True), 3.0, "Passenger's window up for 1 s"),), "trial",
             backup_reads=(WINDOW_STATUS,)),
    # Air suspension (ehc_70, 0x38), Carl's first pick after the window. STEUERN_DIGITALSIGNALE
    # ($30 <LID> $07 ShortTermAdjustment, args DIGITALWERT, ADJUSTMENT_TIME) on CTRL_BY_LOCAL_ID
    # 0x11 bag valve RL, 0x12 bag valve RR, 0x13 exhaust valve, 0x14 compressor; then
    # STEUERN_FREIGABE_ANSTEUERSIGNAL ($30 <LID> $00 ReturnControlToECU). Planned until the window
    # trial proves the $30 byte order and the ADJUSTMENT_TIME unit is known; heights from $21 C0.
    Function("ehc-deflate-left", "component", "Air suspension: let the left rear bag down",
             "Opens the left bag valve and the exhaust valve while you watch the left ride height, "
             "for a bag or line change. Stops the moment you let go, then hands levelling back.",
             "medium", 0x38, (PARKED, "The car is on a lift or on stands, wheels off the ground",
                              "Nobody is under the car")),
    Function("ehc-deflate-right", "component", "Air suspension: let the right rear bag down",
             "Same as the left, for the right rear bag.",
             "medium", 0x38, (PARKED, "The car is on a lift or on stands, wheels off the ground",
                              "Nobody is under the car")),
    Function("ehc-inflate-left", "component", "Air suspension: pump up the left rear bag",
             "Runs the compressor into the left bag while you watch the left ride height, after "
             "fitting a new bag. Stops when you let go or the height is back to normal.",
             "medium", 0x38, (PARKED, "Nobody is under the car", "The new bag and its line are fitted")),
    Function("ehc-inflate-right", "component", "Air suspension: pump up the right rear bag",
             "Same as the left, for the right rear bag.",
             "medium", 0x38, (PARKED, "Nobody is under the car", "The new bag and its line are fitted")),
    # --- coding --------------------------------------------------------
    Function("coding-backup", "coding", "Back up module coding",
             "Reads and saves the coding of every module, so any later change can be put back. "
             "Read-only: nothing in the car changes.",
             "low", ALL_MODULES, (IGNITION, CHARGER)),
    Function("ahl-off", "coding", "Turn off adaptive headlights",
             "Codes the light module to stop using the swivelling (adaptive) headlights, which clears "
             "a nagging adaptive-light fault. It won't fix a headlight that is out because of a dead "
             "bulb, ballast or headlight control unit. Can be put back from the backup.",
             "high", 0x72, (IGNITION, CHARGER, "A coding backup was made today")),
    Function("coding-change", "coding", "Change coding options",
             "Turns features on or off, such as lights, comfort opening and the hidden menus. "
             "Always backs up first.",
             "high", ALL_MODULES, (IGNITION, CHARGER, "A coding backup was made today")),
]

BY_KEY = {f.key: f for f in FUNCTIONS}


class ServiceError(RuntimeError):
    pass


def _save_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump(data, fh, indent=2)


@dataclass
class Runner:
    """Belongs to one connection; a new connection starts with nothing checked."""
    diag: Diagnostics
    log: object = None
    checked: dict = field(default_factory=dict)  # key -> list of module idents found
    backup_dir: str = BACKUP_DIR

    def _log(self, text: str) -> None:
        if self.log:
            self.log("info", text)

    def catalogue(self) -> list[dict]:
        out = []
        for f in FUNCTIONS:
            d = f.to_dict()
            d["checked"] = f.key in self.checked
            d["runnable"] = f.status == "ready" or (f.status == "trial" and f.key in TRIAL_APPROVED)
            out.append(d)
        return out

    def _targets(self, f: Function) -> list[dict]:
        if f.module == ALL_MODULES:
            return self.diag.scan()
        info = self.diag.identify(f.module, 1.0)
        return [info] if info else []

    def check(self, key: str) -> dict:
        """Read-only: are the modules this function needs there and answering?"""
        f = self._get(key)
        found = self._targets(f)
        if not found:
            self.checked.pop(key, None)
            return {"ok": False, "message": "%s didn't answer. Check the ignition is on and the "
                    "adapter is connected." % ("No module" if f.module == ALL_MODULES
                                               else modules.label(f.module))}
        self.checked[key] = found
        self._log("Check for %s passed: %s" % (key, ", ".join(m["short"] + " " + m["address"] for m in found)))
        runnable = f.status == "ready" or (f.status == "trial" and key in TRIAL_APPROVED)
        return {"ok": True, "modules": found, "runnable": runnable,
                "message": "Ready." if runnable else
                "The car answered, but this function isn't available yet."}

    def run(self, key: str, confirm: str) -> dict:
        f = self._get(key)
        allowed = f.status == "ready" or (f.status == "trial" and key in TRIAL_APPROVED)
        if not allowed or not f.steps:  # only proven or Carl-approved trial commands are sent
            raise ServiceError("%s isn't available yet." % f.title)
        if key not in self.checked:
            raise ServiceError("Run the check first.")
        if confirm != key:
            raise ServiceError("This needs your confirmation on screen.")
        found = self.checked[key]
        backup = self._backup(f, found)
        self._log("User confirmed %s; backup saved to %s" % (key, backup))
        results = []
        stop = False
        for step in f.steps:
            if stop:
                break
            targets = [int(m["address"], 16) for m in found] if step.module == ALL_MODULES else [step.module]
            permit = frozenset({step.request[0]})
            for addr in targets:
                r = {"module": modules.label(addr), "what": step.what}
                try:
                    ans = self.diag.link.kwp(addr, step.request, step.timeout, permit=permit)
                    r["answer"] = ans.hex(" ").upper()
                    _check(ans, step.request[0])
                    r["ok"] = True
                except (DiagError, TimeoutError) as e:
                    r["ok"], r["error"] = False, str(e) or "no answer"
                    if step.module != ALL_MODULES:
                        stop = True
                results.append(r)
        self.checked.pop(key, None)  # a second run needs a fresh check
        out = {"ok": all(r["ok"] for r in results), "results": results, "backup": backup}
        if f.status == "trial":  # keep the evidence: what was sent, what came back, status after
            time.sleep(1.2)
            out["after"] = self._reads(f, found)
            _save_json(os.path.join(self.backup_dir, "%s-%s-trial.json" % (time.strftime("%Y%m%d-%H%M%S"), key)),
                       {"function": key, "steps": [s.request.hex(" ").upper() for s in f.steps], **out})
        return out

    def _backup(self, f: Function, found: list[dict]) -> str:
        os.makedirs(self.backup_dir, exist_ok=True)
        data = {"function": f.key, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "modules": found,
                "reads": self._reads(f, found)}
        path = os.path.join(self.backup_dir, "%s-%s.json" % (time.strftime("%Y%m%d-%H%M%S"), f.key))
        _save_json(path, data)
        return path

    def _reads(self, f: Function, found: list[dict]) -> list[dict]:
        out = []
        for m in found:
            addr = int(m["address"], 16)
            for req in f.backup_reads:
                # $30 <id> 01 is ReportCurrentState: it only reports, so it may pass for a backup read.
                permit = frozenset({0x30}) if len(req) == 3 and req[0] == 0x30 and req[2] == 0x01 else None
                try:
                    out.append({"module": m["address"], "request": req.hex(" ").upper(),
                                "answer": self.diag.link.kwp(addr, req, 2.0, permit=permit).hex(" ").upper()})
                except Exception as e:  # noqa: BLE001 - a failed read is recorded, not fatal
                    out.append({"module": m["address"], "request": req.hex(" ").upper(), "error": str(e)})
        return out

    def _get(self, key: str) -> Function:
        if key not in BY_KEY:
            raise ServiceError("Unknown function %r" % key)
        return BY_KEY[key]
