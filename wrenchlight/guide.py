"""One-button connect for the car, with a plain-English checklist.

Steps: find the adapter on WiFi, check the adapter answers, check the car answers.
The last settings that worked are remembered, so the next connect is instant.
"""
from __future__ import annotations

import json
import os
import socket

from . import probe as probe_mod

SETTINGS = os.path.expanduser("~/Wrenchlight/settings.json")

WIFI = "Find the THOR adapter on WiFi"
ADAPTER = "Adapter answers"
CAR = "Car answers"

NO_WIFI = ("Can't find the adapter. Check that this device is joined to the THOR's WiFi network, "
           "and that the adapter is plugged in (its light should be on). On a Mac, if it is joined but "
           "this still fails, set a manual IP: System Settings, Wi-Fi, Details, TCP/IP, "
           "Configure IPv4: Manually, IP 192.168.4.100, subnet mask 255.255.255.0.")
UNKNOWN_ADAPTER = ("Something on this network answered, but not like the THOR adapter. Check that this device is on "
                   "the THOR's WiFi (not your home WiFi) and the ignition is on, then try again. If it still fails, "
                   "send the report file to Claude: %s")
NO_CAR = ("The adapter is working, but the car didn't answer. Turn the ignition on (the engine can stay off), "
          "wait a few seconds, then press Connect again.")


def load_settings(path: str = SETTINGS) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            s = json.load(f)
        return s if s.get("mode") in ("bmw-fast", "elm327") and s.get("host") and s.get("port") else None
    except (OSError, ValueError):
        return None


def save_settings(s: dict, path: str = SETTINGS) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({k: s[k] for k in ("mode", "host", "port")}, f)


def _reachable(host: str, port: int, timeout: float = 0.8) -> bool:
    try:
        socket.create_connection((host, port), timeout=timeout).close()
        return True
    except OSError:
        return False


def auto_connect(state, log=lambda s: None, settings_path: str = SETTINGS, probe_fn=None) -> dict:
    """state: the server State (has connect/disconnect/diag). Returns {"ok", "steps", "settings"?}."""
    probe_fn = probe_fn or (lambda: probe_mod.probe(log=log))
    steps = [{"label": WIFI, "state": "todo"}, {"label": ADAPTER, "state": "todo"}, {"label": CAR, "state": "todo"}]

    def fail(i: int, msg: str) -> dict:
        steps[i]["state"], steps[i]["msg"] = "fail", msg
        return {"ok": False, "steps": steps}

    chosen = load_settings(settings_path)
    if chosen and not _reachable(chosen["host"], int(chosen["port"])):
        chosen = None
    if not chosen:
        r = probe_fn()
        if not r["found"]:
            return fail(0, NO_WIFI)
        steps[0]["state"] = "done"
        if not r["best"]:
            return fail(1, UNKNOWN_ADAPTER % r["report"])
        chosen = {"mode": r["best"]["kind"], "host": r["best"]["host"], "port": r["best"]["port"]}
    steps[0]["state"] = "done"

    try:
        state.connect(chosen["mode"], chosen["host"], int(chosen["port"]))
    except Exception as e:  # noqa: BLE001
        return fail(1, "Couldn't open the adapter (%s). Unplug it for a few seconds, plug it back in, and try again." % e)
    steps[1]["state"] = "done"
    steps[1]["msg"] = "%s at %s:%s" % ("BMW direct" if chosen["mode"] == "bmw-fast" else "ELM327 style",
                                       chosen["host"], chosen["port"])

    ident = None
    try:
        ident = state.diag.identify(0x12, timeout=1.5)
    except Exception:  # noqa: BLE001
        ident = None
    if not ident:
        state.disconnect()
        return fail(2, NO_CAR)
    steps[2]["state"] = "done"
    steps[2]["msg"] = "Engine computer (DME) answered"
    save_settings(chosen, settings_path)
    return {"ok": True, "steps": steps, "settings": chosen}
