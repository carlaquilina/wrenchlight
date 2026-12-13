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

from . import battery, modules
from .diag import DiagError, Diagnostics, _check

BACKUP_DIR = os.path.expanduser("~/Wrenchlight/backups")
ALL_MODULES = -1  # a step addressed to every module that answered the check


@dataclass(frozen=True)
class Step:
    module: int
    request: bytes
    timeout: float = 3.0
    what: str = ""
    wait: float = 0.0     # seconds to wait after this step (e.g. let a valve stay open)
    always: bool = False  # runs even if an earlier step failed (hand control back to the module)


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
    system: str = ""  # screen it belongs to: air-suspension, parking-brake, windows, engine, ...

    def to_dict(self) -> dict:
        return {"key": self.key, "group": self.group, "title": self.title, "summary": self.summary,
                "risk": self.risk, "before": list(self.before), "status": self.status, "system": self.system,
                "module": "all" if self.module == ALL_MODULES else modules.label(self.module)}


IGNITION = "Ignition on, engine off"
CHARGER = "A battery charger is connected (the battery must not drop below 12.5 V)"
PARKED = "The car is parked, in P, with the handbrake on"
CLEAR_WINDOW = "Nobody's hands or anything else are near the driver's window"

# Trial functions Carl has approved to send (see `status` above).
# Carl, 2026-12-11: "just give me the things that I can control and I will go through them one
# after each other" (he runs each himself; the check, confirmation and backup still come first).
TRIAL_APPROVED: frozenset[str] = frozenset({
    "window-driver-open", "window-driver-close", "window-passenger-open", "window-passenger-close",
    "ehc-deflate-left", "ehc-deflate-right", "ehc-inflate-left", "ehc-inflate-right", "ehc-hand-back",
    "emf-assembly-on", "emf-assembly-off",
    # Carl, 2026-12-13, decision card "Unlock the new controls in 0.8.0": "Unlock all of them".
    "battery-register", "dme-fuel-pump", "dme-ebox-fan", "dme-map-thermostat", "dme-leak-pump",
    "dme-leak-valve", "dme-mil-lamp", "dme-eml-lamp", "dme-valvetronic-learn", "dme-valvetronic-learn-stop",
    "dme-disa-learn", "dme-disa-learn-stop", "dme-leak-test", "dme-leak-test-stop", "dme-adaptations-reset",
    "kombi-gauge-test", "window-init-front"})

# FRM (frm_70) STEUERN_FENSTERHEBER: "$30 InputOutputControlByLocalIdentifier $07 ShortTermAdjustment
# $0A", arguments in order RICHTUNG_FH_FAT, ANSTEUER_ZEIT_FAT (x100 ms), RICHTUNG_FH_BFT,
# ANSTEUER_ZEIT_BFT, IM_PANIK_MODUS; table FH_RICHTUNG: 00 neutral, 01 open, 03 close.
# KWP2000 puts the local identifier before the control parameter: 30 0A 07 ...
# STATUS_FENSTERHEBER is the matching ReportCurrentState read: 30 0A 01.
# PROVEN 2026-12-11: Carl ran open and close on his E70 and both worked. This confirms the $30
# layout <LID> <control> <args in job order> on the FRM, the base for the other $30 jobs.
FRM, EHC, EMF = 0x72, 0x38, 0x2A
WINDOW_STATUS = bytes([0x30, 0x0A, 0x01])


EHC_PULSE = 3  # seconds per press
EHC_OUTPUTS = (0x11, 0x12, 0x13, 0x14)  # bag valve RL, bag valve RR, exhaust valve, compressor
PARKED_NO_HANDBRAKE = "The car is parked in P on level ground"


def _ehc_pulse(act: str, side: str) -> tuple:
    bag = 0x11 if side == "left" else 0x12
    other = 0x13 if act == "deflate" else 0x14  # exhaust valve to let air out, compressor to pump
    on = lambda lid, what: Step(EHC, bytes([0x30, lid, 0x07, 0x01, 0x32]), 3.0, what)  # 0x32: 5 s if x100 ms
    back = lambda lid, what: Step(EHC, bytes([0x30, lid, 0x00]), 3.0, what, always=True)
    name = "exhaust valve" if act == "deflate" else "compressor"
    return (on(bag, "Open the %s bag valve" % side),
            Step(EHC, bytes([0x30, other, 0x07, 0x01, 0x32]), 3.0, "Switch on the " + name, wait=EHC_PULSE),
            back(other, "Hand back the " + name), back(bag, "Hand back the %s bag valve" % side))


def _window(direction: int, tenths: int = 10, passenger: bool = False) -> bytes:
    if passenger:  # RICHTUNG_FH_BFT, ANSTEUER_ZEIT_BFT are the job's 3rd and 4th arguments
        return bytes([0x30, 0x0A, 0x07, 0x00, 0x00, direction, tenths, 0x00])
    return bytes([0x30, 0x0A, 0x07, direction, tenths, 0x00, 0x00, 0x00])


def _pulse(addr: int, lid: int, seconds: int, part: str) -> tuple:
    """$30 <LID> 07 FF switches an output on (ShortTermAdjustment); $30 <LID> 00 hands it back."""
    return (Step(addr, bytes([0x30, lid, 0x07, 0xFF]), 3.0, "Switch on the " + part, wait=seconds),
            Step(addr, bytes([0x30, lid, 0x00]), 3.0, "Hand the %s back" % part, always=True))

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
    # Battery registration (n62_tue2 STEUERN_BATTERIETAUSCH_REGISTRIEREN "0x3130001000"; routine
    # $30 = ADAP_SELEKTIV_LOESCHEN with only the battery bit set; see battery.py for the evidence).
    # The run reads the battery memory before and after, so a new entry at today's mileage proves it.
    Function("battery-register", "service", "Register a new battery",
             "Tells the engine computer a new battery is fitted, so it stops treating it as the old, "
             "worn one and charges it fully again. Do this every time the battery is replaced. "
             "The battery memory is read before and after, so you see the new entry appear.",
             "low", modules.DME, (IGNITION, "The engine is off", "The new battery is fitted and connected"),
             (Step(modules.DME, bytes([0x31, 0x30, 0x00, 0x10, 0x00]), 5.0, "Register the battery change"),),
             "trial", backup_reads=(bytes([0x22, 0x40, 0x22]), bytes([0x22, 0x40, 0x23])), system="battery"),
    # --- component tests ----------------------------------------------
    # --- adaptations ---------------------------------------------------
    Function("egs-adapt-reset", "adaptation", "Reset gearbox adaptations",
             "Clears the shift adaptations the ZF 6HP has learned. Useful after a fluid change. "
             "Shifts can feel firm for the first drives while it relearns.",
             "medium", 0x18, (IGNITION, PARKED)),
    Function("ehc-ride-height", "adaptation", "Calibrate rear ride height",
             "Calibrates the rear air suspension height sensors. Needs the car on level ground and "
             "a tape measure.",
             "medium", 0x38, ("The car is on level ground, doors closed", IGNITION, CHARGER), system="air-suspension"),
    # --- component tests ----------------------------------------------
    # Carl (2026-12-11): start with simple commands like the driver's window to prove the write path.
    Function("window-driver-open", "component", "Driver's window: open for 1 second",
             "Moves the driver's window down for one second, with anti-trap protection on, then "
             "reads the window status. Proven on Carl's E70.",
             "low", FRM, (IGNITION, "All doors closed", CLEAR_WINDOW),
             (Step(FRM, _window(0x01), 3.0, "Driver's window down for 1 s"),), "ready",
             backup_reads=(WINDOW_STATUS,), system="windows"),
    Function("window-driver-close", "component", "Driver's window: close for 1 second",
             "Moves the driver's window up for one second, with anti-trap protection on, then "
             "reads the window status.",
             "low", FRM, (IGNITION, "All doors closed", CLEAR_WINDOW),
             (Step(FRM, _window(0x03), 3.0, "Driver's window up for 1 s"),), "ready",
             backup_reads=(WINDOW_STATUS,), system="windows"),
    Function("window-passenger-open", "component", "Passenger's window: open for 1 second",
             "Moves the front passenger's window down for one second, with anti-trap protection on, "
             "then reads the window status. Same BMW job as the driver's window.",
             "low", FRM, (IGNITION, "All doors closed", "Nobody's hands or anything else are near the passenger's window"),
             (Step(FRM, _window(0x01, passenger=True), 3.0, "Passenger's window down for 1 s"),), "trial",
             backup_reads=(WINDOW_STATUS,), system="windows"),
    Function("window-passenger-close", "component", "Passenger's window: close for 1 second",
             "Moves the front passenger's window up for one second, with anti-trap protection on, "
             "then reads the window status.",
             "low", FRM, (IGNITION, "All doors closed", "Nobody's hands or anything else are near the passenger's window"),
             (Step(FRM, _window(0x03, passenger=True), 3.0, "Passenger's window up for 1 s"),), "trial",
             backup_reads=(WINDOW_STATUS,), system="windows"),
    # Air suspension (ehc_70, 0x38). STEUERN_DIGITALSIGNALE: $30 <LID> $07 ShortTermAdjustment,
    # args DIGITALWERT (1 = on), ADJUSTMENT_TIME; CTRL_BY_LOCAL_ID 0x11 bag valve RL, 0x12 bag valve RR,
    # 0x13 exhaust valve, 0x14 compressor. STEUERN_FREIGABE_ANSTEUERSIGNAL: $30 <LID> $00
    # ReturnControlToECU. Layout <LID> <ctrl> <args> proven by the window job on Carl's FRM.
    # Each press runs for EHC_PULSE seconds, then always hands every output back to the module.
    *[Function("ehc-%s-%s" % (act, side), "component",
               "%s the %s rear bag" % ("Let down" if act == "deflate" else "Pump up", side),
               ("Opens the %s bag valve and the exhaust valve for %d seconds, then hands control back."
                if act == "deflate" else
                "Runs the compressor into the %s bag for %d seconds, then hands control back.")
               % (side, EHC_PULSE),
               "medium", EHC,
               (PARKED, "Nobody is under the car") + (("The car is on a lift or on stands",) if act == "deflate" else ()),
               _ehc_pulse(act, side), "trial", system="air-suspension")
      for act in ("deflate", "inflate") for side in ("left", "right")],
    Function("ehc-hand-back", "component", "Hand levelling back to the module",
             "Ends any valve or compressor control and lets the air suspension level itself again.",
             "low", EHC, (PARKED,),
             tuple(Step(EHC, bytes([0x30, lid, 0x00]), 3.0, "Hand back output 0x%02X" % lid, always=True)
                   for lid in EHC_OUTPUTS), "trial", system="air-suspension"),
    # Parking brake (emf_70, 0x2A). BMW's module has no plain "apply" or "release" job; the
    # switch does that, and the screen shows the force live while you use it. What it does have:
    # STEUERN_MONTAGE_POS ($31 StartRoutineByLocalIdentifier $20) drives the actuator to its
    # assembly (fully released) position; STEUERN_MONTAGE_MODE ($31 $21, arg 1 = on, 0 = off)
    # keeps it there so it can't be applied while you work on cables or pads.
    Function("emf-assembly-on", "component", "Release fully for work (assembly mode on)",
             "Drives the parking brake to its fully released assembly position and keeps it there, "
             "so cables, shoes or the actuator can be worked on. The switch won't apply it until "
             "assembly mode is turned off.",
             "medium", EMF, (PARKED_NO_HANDBRAKE, "Wheels chocked"),
             (Step(EMF, bytes([0x31, 0x21, 0x01]), 3.0, "Assembly mode on"),
              Step(EMF, bytes([0x31, 0x20]), 10.0, "Drive to the assembly position")), "trial",
             system="parking-brake"),
    Function("emf-assembly-off", "component", "Finish work (assembly mode off)",
             "Turns assembly mode off so the parking brake works normally again. Pull the switch "
             "afterwards to apply it and watch the force.",
             "low", EMF, (PARKED_NO_HANDBRAKE, "Wheels chocked", "The work on the brake is finished"),
             (Step(EMF, bytes([0x31, 0x21, 0x00]), 3.0, "Assembly mode off"),), "trial",
             system="parking-brake"),
    # Engine computer (n62_tue2, 0x12). Every telegram below is written out in full in the job's
    # own header in BMW's SGBD ("0x30C607FF STEUERN_EKP ..."); only jobs that take no argument
    # are used, so no byte here is inferred. Each test switches the part on, waits, then always
    # sends the job's own _AUS telegram to hand the part back to the engine computer.
    *[Function("dme-%s" % key, "component", title, summary, "low", modules.DME, before,
               _pulse(modules.DME, lid, secs, part), "trial", system="engine")
      for key, lid, secs, title, part, summary, before in (
          ("fuel-pump", 0xC6, 10, "Run the fuel pump for 10 s", "fuel pump",
           "Runs the electric fuel pump with the engine off. Listen under the rear seat for its hum.",
           (IGNITION,)),
          ("ebox-fan", 0xD8, 10, "Run the E-box fan for 10 s", "E-box fan",
           "Runs the small fan that cools the engine computer's box. Listen for it near the bulkhead.",
           (IGNITION,)),
          ("map-thermostat", 0xC3, 10, "Heat the map thermostat for 10 s", "map thermostat heater",
           "Powers the electrically heated thermostat. A fault in it causes P0597-type codes and overheating or slow warm-up.",
           (IGNITION,)),
          ("leak-pump", 0xDA, 10, "Run the fuel tank leak pump for 10 s", "tank leak-check pump (DMTL)",
           "Runs the DMTL pump that pressure-tests the fuel tank for leaks. It sits near the rear axle.",
           (IGNITION,)),
          ("leak-valve", 0xDB, 10, "Switch the leak-check valve for 10 s", "tank leak-check valve (DMTL)",
           "Clicks the DMTL changeover valve. Listen at the pump near the rear axle.",
           (IGNITION,)),
          ("mil-lamp", 0xF1, 5, "Flash the check engine light for 5 s", "check engine light",
           "Flashes the yellow engine warning light, to prove the bulb or LED and its signal work.",
           (IGNITION,)),
          ("eml-lamp", 0xF3, 5, "Light the engine power warning for 5 s", "engine power warning light",
           "Lights the engine electronics (EML) warning, to prove the lamp and its signal work.",
           (IGNITION,)),
      )],
    *[Function("dme-%s" % key, "adaptation", title, summary, risk, modules.DME, before,
               steps, "trial", backup_reads=status, system="engine")
      for key, title, summary, risk, before, steps, status in (
          ("valvetronic-learn", "Learn the Valvetronic stops",
           "Moves both Valvetronic motors to their end stops and stores them. Needed after a Valvetronic motor, "
           "sensor or eccentric shaft is replaced. Takes about a minute; then press Finish.",
           "medium", (IGNITION, "The engine is off", CHARGER),
           (Step(modules.DME, bytes([0x31, 0x27, 0x06]), 5.0, "Start learning the Valvetronic stops"),),
           (bytes([0x21, 0x1B]),)),
          ("valvetronic-learn-stop", "Finish Valvetronic learning",
           "Ends the Valvetronic stop learning and reads its result.", "low", (IGNITION,),
           (Step(modules.DME, bytes([0x32, 0x27, 0x06]), 5.0, "End Valvetronic stop learning", always=True),),
           (bytes([0x21, 0x1B]),)),
          ("disa-learn", "Learn the intake flap (DISA) stops",
           "Teaches the intake manifold flap its end stops, after a DISA actuator is replaced.",
           "low", (IGNITION, "The engine is off"),
           (Step(modules.DME, bytes([0x31, 0xE6, 0x00]), 5.0, "Start learning the DISA stops"),),
           (bytes([0x21, 0x2A]),)),
          ("disa-learn-stop", "Finish intake flap learning", "Ends the DISA stop learning and reads its result.",
           "low", (IGNITION,), (Step(modules.DME, bytes([0x32, 0xE6, 0x00]), 5.0, "End DISA learning", always=True),),
           (bytes([0x21, 0x2A]),)),
          ("leak-test", "Fuel tank leak test",
           "Starts the engine computer's own tank leak test (DMTL). It takes a few minutes; read the result with Finish.",
           "low", (IGNITION, "The engine is off", "The fuel cap is closed"),
           (Step(modules.DME, bytes([0x31, 0xDA, 0x00]), 5.0, "Start the tank leak test"),), (bytes([0x21, 0x19]),)),
          ("leak-test-stop", "Finish the fuel tank leak test", "Ends the tank leak test and reads its result.",
           "low", (IGNITION,), (Step(modules.DME, bytes([0x32, 0xDA, 0x00]), 5.0, "End the leak test", always=True),),
           (bytes([0x21, 0x19]),)),
          ("adaptations-reset", "Reset engine adaptations",
           "Clears the engine computer's learned values (BMW: RAM_BACKUP, delete the stored adaptations), for "
           "example after fixing a vacuum leak, injector or sensor. Idle and mixture relearn over the next drives.",
           "medium", (IGNITION, "The engine is off"),
           (Step(modules.DME, bytes([0x31, 0xE9, 0x00]), 5.0, "Delete the stored engine adaptations"),), ()),
      )],
    # Instrument cluster (komb70, 0x60) STEUERN_SELBSTTEST_EIN: "$31, $23" with BYTE0 1 = one run;
    # STEUERN_SELBSTTEST_AUS "$31, $23, $00".
    Function("kombi-gauge-test", "component", "Gauge and warning light test",
             "Sweeps the needles and lights every warning lamp in the cluster once, to find a sticking gauge "
             "or a dead lamp.", "low", 0x60, (IGNITION,),
             (Step(0x60, bytes([0x31, 0x23, 0x01]), 3.0, "Start one cluster self-test", wait=12),
              Step(0x60, bytes([0x31, 0x23, 0x00]), 3.0, "End the self-test", always=True)),
             "trial", system="cluster"),
    # FRM (frm_70) STEUERN_FENSTERHEBER_EINLERNEN: "$30 ... $07 ShortTermAdjustment $19", argument
    # AUSWAHL_FENSTER 0x21 = driver and passenger side. Same $30 <LID> 07 <args> layout as the window
    # job proven on Carl's car.
    Function("window-init-front", "adaptation", "Initialise the front windows",
             "Teaches both front windows their end positions again, so one-touch and anti-trap work after a battery "
             "disconnect or a regulator change. The windows move on their own for up to 7 seconds.",
             "low", FRM, (IGNITION, "All doors closed", "Nobody's hands or anything else are near the front windows"),
             (Step(FRM, bytes([0x30, 0x19, 0x07, 0x21]), 3.0, "Initialise both front windows", wait=8),),
             "trial", backup_reads=(WINDOW_STATUS,), system="windows"),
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
        before = battery.history(self.diag.link) if key == "battery-register" else None
        backup = self._backup(f, found)
        self._log("User confirmed %s; backup saved to %s" % (key, backup))
        results = []
        stop = False
        for step in f.steps:
            if stop and not step.always:
                continue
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
            if step.wait and not stop:
                time.sleep(step.wait)
        self.checked.pop(key, None)  # a second run needs a fresh check
        out = {"ok": all(r["ok"] for r in results), "results": results, "backup": backup}
        if before is not None and out["ok"]:  # prove it: a new entry at today's mileage
            time.sleep(1.5)
            after = battery.history(self.diag.link)
            out["proof"] = battery.registered_now(before, after)
            out["history"] = after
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
