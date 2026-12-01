import json
import os
import socket
import sys
import tempfile
import threading
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wrenchlight import dtc, probe, telegram as tg  # noqa: E402
from wrenchlight.diag import Diagnostics  # noqa: E402
from wrenchlight.links import BmwFastTcpLink, ElmTcpLink, GuardError, SimLink  # noqa: E402
from wrenchlight.simulator import SimServer  # noqa: E402


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class TelegramTests(unittest.TestCase):
    def test_roundtrip(self):
        raw = tg.encode(0x12, b"\x1a\x80")
        self.assertEqual(raw.hex(), "8212f11a80" + "%02x" % (sum(raw[:-1]) & 0xFF))
        t, n = tg.decode(raw)
        self.assertEqual((t.target, t.source, t.data, n), (0x12, 0xF1, b"\x1a\x80", len(raw)))

    def test_long(self):
        data = bytes(range(100))
        t, _ = tg.decode(tg.encode(0x12, data))
        self.assertEqual(t.data, data)

    def test_stream_resync(self):
        d = tg.StreamDecoder()
        raw = tg.encode(0x12, b"\x1a\x80")
        out = d.feed(b"\x00\x41" + raw[:3])
        out += d.feed(raw[3:])
        self.assertEqual(len(out), 1)


class DtcTests(unittest.TestCase):
    def test_kwp(self):
        f = dtc.parse_kwp_faults(bytes([0x58, 1, 0x2A, 0x82, 0x60]), notes={"2A82": "VANOS"})
        self.assertEqual(f[0].code, "2A82")
        self.assertIn("Present now", f[0].flags)
        self.assertEqual(f[0].description, "VANOS")

    def test_obd(self):
        f = dtc.parse_obd_mode03([bytes([0x43, 2, 0x01, 0x71, 0x03, 0x03])])
        self.assertEqual([x.code for x in f], ["P0171", "P0303"])


class GuardTests(unittest.TestCase):
    def test_blocks_writes(self):
        link = SimLink()
        for sid in (0x2E, 0x3B, 0x31, 0x27, 0x34, 0x10, 0x11):
            with self.assertRaises(GuardError):
                link.kwp(0x12, bytes([sid, 0x00]))
        with self.assertRaises(GuardError):
            link.kwp(0x12, bytes([0x14, 0xFF, 0xFF]))  # clear without permission
        with self.assertRaises(GuardError):
            link.obd(bytes([0x04]))


class FlowMixin:
    def run_flow(self, link):
        d = Diagnostics(link)
        mods = d.scan()
        addrs = {m["address"] for m in mods}
        self.assertTrue({"12", "18", "29", "40"} <= addrs, addrs)
        dme = next(m for m in mods if m["address"] == "12")
        self.assertIn("7568412", dme["ident_text"])
        faults = d.read_faults(0x12)
        self.assertEqual([f["code"] for f in faults], ["2A82", "29E0"])
        d.clear_faults(0x72)
        self.assertEqual(d.read_faults(0x72), [])
        self.assertEqual([f["code"] for f in d.obd_faults()], ["P0171", "P0303"])
        live = {v["key"]: v["value"] for v in d.live()}
        self.assertTrue(600 <= live["rpm"] <= 2600, live)
        self.assertEqual(live["volts"], 13.93)


class SimFlow(FlowMixin, unittest.TestCase):
    def test(self):
        self.run_flow(SimLink())


class BmwFastTcpFlow(FlowMixin, unittest.TestCase):
    def test(self):
        port = free_port()
        SimServer(port, "bmw-fast").start_background()
        link = BmwFastTcpLink("127.0.0.1", port)
        try:
            self.run_flow(link)
        finally:
            link.close()


class ElmTcpFlow(FlowMixin, unittest.TestCase):
    def test(self):
        port = free_port()
        SimServer(port, "elm327").start_background()
        link = ElmTcpLink("127.0.0.1", port)
        try:
            self.assertIn("ELM327", link.version)
            self.run_flow(link)
        finally:
            link.close()


class ProbeTests(unittest.TestCase):
    def test_detects_both(self):
        pb, pe = free_port(), free_port()
        SimServer(pb, "bmw-fast").start_background()
        SimServer(pe, "elm327").start_background()
        with tempfile.TemporaryDirectory() as d:
            probe.REPORT_DIR = d
            r = probe.probe(["127.0.0.1"], [pb], log=lambda s: None)
            self.assertEqual(r["best"]["kind"], "bmw-fast")
            r = probe.probe(["127.0.0.1"], [pe], log=lambda s: None)
            self.assertEqual(r["best"]["kind"], "elm327")
            self.assertTrue(os.path.exists(r["report"]))


class ServerTests(unittest.TestCase):
    def test_api(self):
        from wrenchlight.server import serve
        port = free_port()
        httpd = serve(port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % port

        def call(path, body=None):
            req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())

        self.assertIn(b"Wrenchlight", urllib.request.urlopen(base + "/").read())
        self.assertEqual(call("/api/connect", {"mode": "simulator"})[1]["connected"], True)
        self.assertEqual(len(call("/api/scan", {})[1]["modules"]), 7)
        self.assertEqual(call("/api/clear", {"addr": "12"})[0], 400)
        self.assertEqual(call("/api/clear", {"addr": "12", "confirm": "CLEAR"})[0], 200)
        self.assertEqual(call("/api/faults?addr=12")[1]["faults"], [])
        self.assertEqual(call("/api/live")[0], 200)
        httpd.shutdown()


if __name__ == "__main__":
    unittest.main()
