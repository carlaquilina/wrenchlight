"""Work out how a WiFi adapter talks, using only read-only requests.

For each candidate address and port it:
  1. opens a TCP connection and records any greeting the adapter sends,
  2. sends "ATI" (harmless ELM327 identify) and looks for an ELM-style reply,
  3. on a fresh connection, sends a BMW-FAST "read identification" (1A 80)
     to the engine module (0x12) and checks for a valid answer.
Everything sent and received is written to a report file.
"""
from __future__ import annotations

import os
import socket
import time

from . import telegram as tg

DEFAULT_HOSTS = ["192.168.4.1", "192.168.0.10", "192.168.16.254"]
DEFAULT_PORTS = [35000, 23, 6801, 8080, 3000, 80, 1234, 2000, 5000, 6000, 8888, 9000, 10000]
REPORT_DIR = os.path.expanduser("~/Wrenchlight")


def _read_for(sock: socket.socket, seconds: float) -> bytes:
    end = time.monotonic() + seconds
    buf = b""
    while time.monotonic() < end:
        sock.settimeout(max(0.05, end - time.monotonic()))
        try:
            chunk = sock.recv(4096)
        except socket.timeout:
            break
        except OSError:
            break
        if not chunk:
            break
        buf += chunk
    return buf


def _open(host: str, port: int, timeout: float) -> socket.socket | None:
    try:
        return socket.create_connection((host, port), timeout=timeout)
    except OSError:
        return None


def probe(hosts: list[str] | None = None, ports: list[int] | None = None,
          connect_timeout: float = 0.8, log=print) -> dict:
    hosts = hosts or DEFAULT_HOSTS
    ports = ports or DEFAULT_PORTS
    lines: list[str] = ["Wrenchlight adapter probe  %s" % time.strftime("%Y-%m-%d %H:%M:%S")]
    found: list[dict] = []

    def note(s: str) -> None:
        lines.append(s)
        log(s)

    # Find open ports in parallel first, so a wrong WiFi fails in about a second, not half a minute.
    from concurrent.futures import ThreadPoolExecutor

    def is_open(hp):
        sock = _open(hp[0], hp[1], connect_timeout)
        if sock:
            sock.close()
        return hp, sock is not None

    pairs = [(h, p) for h in hosts for p in ports]
    with ThreadPoolExecutor(max_workers=min(32, len(pairs))) as ex:
        open_set = {hp for hp, ok in ex.map(is_open, pairs) if ok}

    for host in hosts:
        for port in ports:
            if (host, port) not in open_set:
                continue
            s = _open(host, port, connect_timeout)
            if not s:
                continue
            note("OPEN %s:%d" % (host, port))
            result = {"host": host, "port": port, "kind": "unknown"}
            greeting = _read_for(s, 0.6)
            note("  greeting: %r" % greeting)
            try:
                s.sendall(b"ATI\r")
                reply = _read_for(s, 1.2)
            except OSError as e:
                reply = b""
                note("  ATI send failed: %s" % e)
            note("  ATI reply: %r" % reply)
            s.close()
            if b"ELM" in reply.upper() or reply.strip().endswith(b">"):
                result["kind"] = "elm327"
                result["detail"] = reply.decode("ascii", "replace").strip()
                found.append(result)
                continue

            s = _open(host, port, connect_timeout)
            if not s:
                found.append(result)
                continue
            req = tg.encode(0x12, bytes([0x1A, 0x80]))
            note("  BMW-FAST ident to DME: %s" % req.hex(" ").upper())
            try:
                s.sendall(req)
                raw = _read_for(s, 2.0)
            except OSError as e:
                raw = b""
                note("  send failed: %s" % e)
            s.close()
            note("  raw reply: %s" % (raw.hex(" ").upper() or "(nothing)"))
            dec = tg.StreamDecoder()
            tels = dec.feed(raw)
            for t in tels:
                note("  telegram from %02X to %02X: %s" % (t.source, t.target, t.data.hex(" ").upper()))
            if any(t.source == 0x12 and t.target == tg.TESTER for t in tels):
                result["kind"] = "bmw-fast"
            elif tels:
                result["kind"] = "bmw-fast?"
            found.append(result)

    best = next((f for f in found if f["kind"] in ("bmw-fast", "elm327")), None)
    if not found:
        note("No open ports found. Is the Mac joined to the adapter's WiFi, and the ignition on?")
    elif best:
        note("RESULT: use mode %s at %s:%d" % (best["kind"], best["host"], best["port"]))
    else:
        note("RESULT: ports open but protocol not recognised. Please send this report.")

    os.makedirs(REPORT_DIR, exist_ok=True)
    path = os.path.join(REPORT_DIR, "probe-%s.txt" % time.strftime("%Y%m%d-%H%M%S"))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return {"found": found, "best": best, "report": path, "lines": lines}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", action="append")
    ap.add_argument("--port", type=int, action="append")
    a = ap.parse_args()
    r = probe(a.host, a.port)
    print("Report saved to", r["report"])
