import json
import os
import socket
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wrenchlight import bmwjobs, dtc, probe, telegram as tg  # noqa: E402
from wrenchlight.diag import Diagnostics  # noqa: E402
from wrenchlight import checkup, links, systems  # noqa: E402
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

    def test_module_note_wins(self):
        notes = {"2A82": "any module", "12:2A82": "engine only"}
        self.assertEqual(dtc.parse_kwp_faults(bytes([0x58, 1, 0x2A, 0x82, 0x60]), notes, 0x12)[0].description, "engine only")
        self.assertEqual(dtc.parse_kwp_faults(bytes([0x58, 1, 0x2A, 0x82, 0x60]), notes, 0x72)[0].description, "any module")


class ReportTests(unittest.TestCase):
    """Saved whole-car scans, opened later without the car or the internet."""

    def setUp(self):
        from wrenchlight import reports, server
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for mod, attr, val in ((reports, "DIR", os.path.join(self.tmp.name, "scans")),
                               (dtc, "NOTES_PATH", os.path.join(self.tmp.name, "notes.json"))):
            self.addCleanup(setattr, mod, attr, getattr(mod, attr))
            setattr(mod, attr, val)
        server.LICENCE = _Licensed()
        self.addCleanup(setattr, server, "LICENCE", None)
        server.STATE.disconnect()
        self.port = free_port()
        httpd = server.serve(self.port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.shutdown)

    def call(self, path, body=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_scan_save_open_offline(self):
        from wrenchlight import server
        sent = []
        self.assertEqual(self.call("/api/connect", {"mode": "simulator"})[0], 200)
        link = server.STATE.link
        orig = link.kwp
        link.kwp = lambda a, p, *x, **k: (sent.append(p[0]), orig(a, p, *x, **k))[1]
        # what the whole-car check does: identify, read every fault memory, generic codes, save
        mods = self.call("/api/scan", {})[1]["modules"]
        report = {"connection": "simulator", "modules": [], "missing": [], "obd": {"faults": self.call("/api/obd-faults")[1]["faults"]}}
        for m in mods:
            report["modules"].append(dict(m, answered=True, faults=self.call("/api/faults?addr=" + m["address"])[1]["faults"]))
        self.assertTrue(set(sent) <= {0x1A, 0x18}, "only identify and read-faults are sent: %r" % sent)
        code, saved = self.call("/api/reports/save", {"report": report})
        self.assertEqual(code, 200)
        self.assertGreater(saved["faults"], 0)
        # later, with no car: list, open, add a note, delete
        self.call("/api/disconnect", {})
        lst = self.call("/api/reports")[1]["reports"]
        self.assertEqual([r["id"] for r in lst], [saved["id"]])
        r = self.call("/api/report?id=" + saved["id"])[1]
        self.assertEqual(r["app_version"], __import__("wrenchlight").__version__)
        self.assertEqual(len(r["modules"]), len(mods))
        self.assertEqual(self.call("/api/report?id=../licence")[0], 400)
        self.assertEqual(self.call("/api/notes", {"key": "12:2a82", "text": "VANOS solenoid"})[1]["notes"], {"12:2A82": "VANOS solenoid"})
        self.assertEqual(self.call("/api/notes", {"key": "../x", "text": "no"})[0], 400)
        self.assertEqual(self.call("/api/notes", {"key": "12:2A82", "text": ""})[1]["notes"], {})
        self.assertEqual(self.call("/api/reports/save", {"report": {"nope": 1}})[0], 400)
        self.assertEqual(self.call("/api/reports/delete", {"id": saved["id"]})[0], 200)
        self.assertEqual(self.call("/api/reports")[1]["reports"], [])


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


class ServiceTests(unittest.TestCase):
    def setUp(self):
        from wrenchlight import service
        self.service = service
        self.tmp = tempfile.mkdtemp()
        self.link = SimLink()
        self.runner = service.Runner(Diagnostics(self.link), backup_dir=self.tmp)

    def test_permit_is_narrow_and_flashing_never_allowed(self):
        self.assertEqual(self.link.kwp(0x12, b"\x14\xff\xff", permit=frozenset({0x14}))[0], 0x54)
        with self.assertRaises(GuardError):
            self.link.kwp(0x12, b"\x2e\x00", permit=frozenset({0x14}))
        with self.assertRaises(GuardError):
            self.link.kwp(0x12, b"\x34\x00", permit=frozenset({0x34}))

    def test_needs_check_and_confirmation(self):
        with self.assertRaisesRegex(self.service.ServiceError, "check first"):
            self.runner.run("clear-all-faults", "clear-all-faults")
        self.assertTrue(self.runner.check("clear-all-faults")["ok"])
        with self.assertRaisesRegex(self.service.ServiceError, "confirmation"):
            self.runner.run("clear-all-faults", "yes")

    def test_clear_all_with_backup(self):
        diag = self.runner.diag
        self.assertTrue(diag.read_faults(0x12))
        self.runner.check("clear-all-faults")
        r = self.runner.run("clear-all-faults", "clear-all-faults")
        self.assertTrue(r["ok"], r)
        self.assertEqual(diag.read_faults(0x12), [])
        self.assertTrue(os.path.exists(r["backup"]))
        with self.assertRaisesRegex(self.service.ServiceError, "check first"):
            self.runner.run("clear-all-faults", "clear-all-faults")  # each run needs a new check

    def test_battery_history_and_registration_proof(self):
        import dataclasses
        from wrenchlight import battery
        with tempfile.TemporaryDirectory() as d:
            h = battery.history(self.link, fitted_km=175000, capture_dir=d)
            self.assertEqual(len(os.listdir(d)), 1)
        self.assertEqual(h["pm1"]["confidence"], "confirmed")
        self.assertEqual(h["pm1"]["registrations"][0]["km"], 121050)
        self.assertEqual(h["pm2"]["registered_capacity_ah"], 80)
        self.assertTrue(any("NOT registered" in f["text"] for f in h["findings"]))
        # Without Carl's OK the trial can't send anything (he approved it 2026-12-13).
        self.assertIn("battery-register", self.service.TRIAL_APPROVED)
        old = self.service.TRIAL_APPROVED
        self.service.TRIAL_APPROVED = old - {"battery-register"}
        try:
            self.runner.check("battery-register")
            with self.assertRaisesRegex(self.service.ServiceError, "isn't available"):
                self.runner.run("battery-register", "battery-register")
        finally:
            self.service.TRIAL_APPROVED = old
        try:
            self.runner.check("battery-register")
            r = self.runner.run("battery-register", "battery-register")
        finally:
            self.service.TRIAL_APPROVED = old
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["proof"]["proven"], r["proof"])
        self.assertEqual(r["history"]["pm1"]["registrations"][0]["km"], r["history"]["pm1"]["km_now"])

    def test_pm1_decoder_refuses_garbage(self):
        from wrenchlight import battery
        self.assertEqual(battery.decode_pm1(bytes(range(60)))["confidence"], "none")
        self.assertEqual(battery.verdict({"confidence": "none"}, {})[0]["level"], "info")

    def test_new_trials_need_carls_ok(self):
        for k in ("dme-fuel-pump", "kombi-gauge-test", "window-init-front", "dme-valvetronic-learn", "dme-adaptations-reset"):
            f = self.service.BY_KEY[k]
            self.assertEqual(f.status, "trial", k)
            self.assertTrue(f.steps, k)
        for f in self.service.FUNCTIONS:  # every switch-on is followed by a hand-back that always runs
            for i, st in enumerate(f.steps):
                if st.request[:1] == b"\x30" and st.request[2:3] == b"\x07" and f.system == "engine":
                    self.assertTrue(f.steps[i + 1].always and f.steps[i + 1].request == st.request[:2] + b"\x00", f.key)

    def test_demo_catalogue_matches(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "demo", "mock-api.js")).read()
        line = next(x for x in src.splitlines() if x.strip().startswith("const SERVICE = "))
        demo = json.loads(line.strip()[len("const SERVICE = "):].rstrip(";"))
        self.assertEqual(demo, [f.to_dict() for f in self.service.FUNCTIONS],
                         "demo/mock-api.js SERVICE is stale; regenerate it from wrenchlight/service.py")

    def test_demo_readings_match(self):
        from wrenchlight import bmwjobs
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "demo", "mock-api.js")).read()
        line = next(x for x in src.splitlines() if x.strip().startswith("const READINGS = "))
        self.assertEqual(json.loads(line.strip()[len("const READINGS = "):].rstrip(";")), bmwjobs.readings())

    def test_approved_reads_only_read(self):
        from wrenchlight import bmwjobs
        self.assertTrue(bmwjobs.APPROVED_READS)
        for k in bmwjobs.APPROVED_READS:
            self.assertIn(bmwjobs.BY_KEY[k].request[0], (0x21, 0x22), k)
        self.assertNotIn("dme-battery-register", bmwjobs.APPROVED_READS)
        with tempfile.TemporaryDirectory() as d:
            r = bmwjobs.run_read(self.runner.diag.link, "dme-battery-pm1", d)  # simulator: synthetic
            self.assertIn("ok", r)
            self.assertEqual(len(os.listdir(d)), 1)
        with self.assertRaises(bmwjobs.ReadError):
            bmwjobs.run_read(self.runner.diag.link, "dme-battery-register")

    def test_unproven_never_runs(self):
        import dataclasses
        f = dataclasses.replace(self.service.BY_KEY["clear-all-faults"], key="t", status="unproven")
        self.service.BY_KEY["t"] = f
        try:
            self.runner.check("t")
            with self.assertRaisesRegex(self.service.ServiceError, "isn't available"):
                self.runner.run("t", "t")
        finally:
            del self.service.BY_KEY["t"]

    def test_trial_window_needs_approval(self):
        import dataclasses
        self.assertEqual(self.service.BY_KEY["window-driver-open"].status, "ready")
        f = dataclasses.replace(self.service.BY_KEY["window-driver-open"], status="trial")
        self.service.BY_KEY["window-driver-open"] = f
        self.assertEqual(f.steps[0].request, bytes.fromhex("30 0A 07 01 0A 00 00 00"))
        self.assertEqual(self.service.BY_KEY["window-driver-close"].steps[0].request,
                         bytes.fromhex("30 0A 07 03 0A 00 00 00"))
        self.assertEqual(self.service.BY_KEY["window-passenger-open"].steps[0].request,
                         bytes.fromhex("30 0A 07 00 00 01 0A 00"))
        old = self.service.TRIAL_APPROVED
        try:
            self.service.TRIAL_APPROVED = frozenset()
            self.assertFalse(self.runner.check("window-driver-open")["runnable"])
            with self.assertRaisesRegex(self.service.ServiceError, "isn't available"):
                self.runner.run("window-driver-open", "window-driver-open")
            self.service.TRIAL_APPROVED = frozenset({"window-driver-open"})
            with tempfile.TemporaryDirectory() as d:
                self.runner.backup_dir = d
                self.assertTrue(self.runner.check("window-driver-open")["runnable"])
                r = self.runner.run("window-driver-open", "window-driver-open")
                # The simulator doesn't know $30, so it refuses; what matters is the exchange is kept.
                self.assertIn("answer", r["results"][0])
                self.assertEqual(r["after"][0]["request"], "30 0A 01")
                self.assertTrue(any(n.endswith("-trial.json") for n in os.listdir(d)))
        finally:
            self.service.TRIAL_APPROVED = old
            self.service.BY_KEY["window-driver-open"] = dataclasses.replace(f, status="ready")

    def test_car_backup_reads_only(self):
        from wrenchlight import backup
        link = self.runner.diag.link
        sent, real = [], link.kwp
        def spy(addr, req, *a, **k):
            sent.append(req[0])
            return real(addr, req, *a, **k)
        link.kwp = spy
        pace, backup.PACE = backup.PACE, 0  # the pacing is for the real adapter; the simulated car doesn't need it
        try:
            with tempfile.TemporaryDirectory() as d:
                r = backup.back_up(self.runner.diag, out_dir=d)
                self.assertGreater(r["modules"], 0)
                data = json.load(open(r["path"]))
                self.assertEqual(data["kind"], "wrenchlight-car-backup")
        finally:
            link.kwp = real
            backup.PACE = pace
        self.assertTrue(set(sent) <= {0x1A, 0x21, 0x22}, set(sent))

    def test_reads_survive_a_dropped_connection(self):
        from wrenchlight import links
        class Flaky(links.Link):
            def __init__(self):
                super().__init__()
                self.drops, self.reopened, self.sent = 1, 0, []
            def _kwp(self, target, payload, timeout):
                self.sent.append(payload)
                if self.drops:
                    self.drops -= 1
                    raise BrokenPipeError(32, "Broken pipe")
                return bytes([payload[0] + 0x40]) + payload[1:]
            def _reopen(self):
                self.reopened += 1
                return True
        f = Flaky()
        self.assertEqual(f.kwp(0x12, bytes.fromhex("22 40 22")), bytes.fromhex("62 40 22"))
        self.assertEqual(f.reopened, 1)
        f.drops = 1  # a write is never repeated by itself
        with self.assertRaises(OSError):
            f.kwp(0x72, bytes.fromhex("30 0A 07 01 0A 00 00 00"), permit=frozenset({0x30}))
        self.assertEqual(f.reopened, 1)

    def test_backup_reports_lost_connection(self):
        from wrenchlight import backup, links
        from wrenchlight.diag import Diagnostics
        class Dead(links.Link):
            def _kwp(self, target, payload, timeout):
                if payload[:2] == b"\x1a\x80":
                    return bytes.fromhex("5A 80 01")
                raise BrokenPipeError(32, "Broken pipe")
        d = Diagnostics(Dead())
        with tempfile.TemporaryDirectory() as out:
            old = backup.PACE
            backup.PACE = 0
            try:
                r = backup.back_up(d, out_dir=out)
            finally:
                backup.PACE = old
        self.assertFalse(r["complete"])
        self.assertIn("Lost the connection", r["problem"])
        self.assertTrue(r["missing"])

    def test_planned_functions_refuse(self):
        self.runner.check("cbs-reset-oil")
        with self.assertRaisesRegex(self.service.ServiceError, "isn't available"):
            self.runner.run("cbs-reset-oil", "cbs-reset-oil")


class EvidenceTests(unittest.TestCase):
    """Framing, reply matching and the job table in bmwjobs.py.

    Fixture provenance: M3C = Tool32 _TEL_AUFTRAG published for an MSS60 DME (forums.m3cutters.co.uk
    thread 240363; a different DME, and Tool32 shows no checksum). Everything else here is synthetic."""

    def test_module_reads_catalogue_is_reads_only_and_runs(self):
        cat = bmwjobs.module_reads()
        jobs = [(m, j) for m in cat["modules"] for j in m["jobs"]]
        self.assertGreater(len(jobs), 300)
        for m, j in jobs:
            req = bytes.fromhex(j["req"])
            self.assertIn(req[0], (0x21, 0x22), j["job"])
            self.assertNotRegex(j["job"], "ISN|SCHLUESSEL|TRANSPONDER|FLASH|EWS", j["job"])
            self.assertTrue(j["title"])
        tmp = tempfile.mkdtemp()
        r = bmwjobs.run_module_read(SimLink(), "n62_tue2", "STATUS_SYSTEMCHECK_PM_INFO_2", tmp)
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["reply"].startswith("62 40 23"))
        self.assertEqual(len(os.listdir(tmp)), 1)
        with self.assertRaises(bmwjobs.ReadError):
            bmwjobs.run_module_read(SimLink(), "n62_tue2", "STEUERN_BATTERIETAUSCH_REGISTRIEREN", tmp)

    def test_header_matches_tool32_capture(self):
        # M3C: "8A 12 F1 31 30 00 00 00 10 00 00 00 00" (no checksum shown by Tool32)
        payload = bytes.fromhex("31 30 00 00 00 10 00 00 00 00")
        frame = tg.encode(0x12, payload)
        self.assertEqual(frame[:-1], bytes.fromhex("8A 12 F1 31 30 00 00 00 10 00 00 00 00"))
        self.assertEqual(frame[-1], sum(frame[:-1]) & 0xFF)  # derived, not captured

    def test_sixteen_bit_length_form(self):  # synthetic
        data = bytes(range(70)) * 5  # 350 bytes
        body = bytes([0x80, 0xF1, 0x12, 0x00, 350 >> 8, 350 & 0xFF]) + data
        frame = body + bytes([tg.checksum(body)])
        t, used = tg.decode(frame + b"\x99")
        self.assertEqual((t.target, t.source, t.data, used), (0xF1, 0x12, data, len(frame)))
        self.assertEqual(tg.decode(frame[:5]), (None, 0))

    def test_answers(self):
        from wrenchlight.links import answers
        self.assertTrue(answers(bytes.fromhex("62 40 22 01"), 0x22))
        self.assertTrue(answers(bytes.fromhex("7F 22 31"), 0x22))
        self.assertFalse(answers(bytes.fromhex("5A 80 01"), 0x22))  # late ident reply
        self.assertFalse(answers(bytes.fromhex("7F 1A 11"), 0x22))
        self.assertFalse(answers(b"", 0x22))

    def test_stray_reply_is_skipped(self):  # synthetic exchange
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def serve():
            c, _ = srv.accept()
            c.recv(64)
            c.sendall(tg.encode(tg.TESTER, bytes.fromhex("5A 80 01 02"), 0x12)  # stale answer
                      + tg.encode(0x13, bytes.fromhex("62 40 22 09"), 0x12)       # not for the tester
                      + tg.encode(tg.TESTER, bytes.fromhex("62 40 22 07"), 0x12))
            c.recv(64)
            c.close()
        threading.Thread(target=serve, daemon=True).start()
        link = BmwFastTcpLink("127.0.0.1", port)
        try:
            self.assertEqual(link.kwp(0x12, bytes.fromhex("22 40 22"), 2.0), bytes.fromhex("62 40 22 07"))
        finally:
            link.close()
            srv.close()

    def test_read_data(self):
        from wrenchlight import bmwjobs
        req = bytes.fromhex("22 00 01")
        self.assertEqual(bmwjobs.read_data(req, bytes.fromhex("62 00 01 0B B8")), bytes.fromhex("0B B8"))
        with self.assertRaisesRegex(bmwjobs.ReadError, "NRC 31"):
            bmwjobs.read_data(req, bytes.fromhex("7F 22 31"))
        with self.assertRaisesRegex(bmwjobs.ReadError, "identifier 0014"):
            bmwjobs.read_data(req, bytes.fromhex("62 00 14 00 00"))
        lreq = bytes.fromhex("21 C0")
        self.assertEqual(bmwjobs.read_data(lreq, bytes.fromhex("61 C0 01 F4")), bytes.fromhex("01 F4"))
        with self.assertRaisesRegex(bmwjobs.ReadError, "NRC 12"):
            bmwjobs.read_data(lreq, bytes.fromhex("7F 21 12"))
        with self.assertRaisesRegex(bmwjobs.ReadError, "identifier C1"):
            bmwjobs.read_data(lreq, bytes.fromhex("61 C1 00"))
        with self.assertRaises(ValueError):
            bmwjobs.read_data(bytes.fromhex("30 11 07 01"), bytes.fromhex("70 11"))

    def test_system_screens_read_only_and_decode(self):
        from wrenchlight import links, systems
        for sysname, jobs in systems.SYSTEMS.items():
            for key, addr, req, dec, *_ in jobs:
                self.assertTrue(req[0] in (0x21, 0x22) or links.is_report_state(req)
                                or (addr == systems.OBD and req[0] == 0x01), key)

        class Fake:
            def kwp(self, addr, req, timeout=2.0):
                if req == bytes([0x21, 0xC0]):
                    return bytes.fromhex("61 C0 02 00 01 FC 30 C0 13 7E 13 8A")
                if req == bytes([0x22, 0x00, 0x16]):
                    return bytes.fromhex("62 00 16 FF D8")  # -40 N
                if req == bytes([0x30, 0x31, 0x01]):
                    return bytes.fromhex("70 31 01 00 44")
                if req == bytes([0x30, 0x30, 0x01]):
                    return bytes.fromhex("70 30 01 01")
                if req == bytes([0x30, 0x18, 0x01]):
                    return bytes.fromhex("70 18 01 C9")  # S1 closed, S2 short to GND, S3 open, S4 broken
                if req == bytes([0x30, 0x22, 0x01]):
                    return bytes.fromhex("70 22 01 13 88 00 00 09 C4 12 C0 13 88")
                return bytes([0x7F, req[0], 0x12])
        r = systems.live(Fake(), "air-suspension")
        self.assertEqual(r["values"]["left"]["value"], 512)
        self.assertEqual(r["values"]["right"]["value"], 508)
        self.assertEqual(r["values"]["battery"]["value"], 12480)
        r = systems.live(Fake(), "parking-brake")
        self.assertEqual(r["values"]["force"], {"value": -40, "unit": "N"})
        self.assertEqual(r["values"]["motor_current"]["value"], 6.8)
        self.assertEqual(r["values"]["button"]["value"], "pulled")
        self.assertIn("applies", r["errors"])
        self.assertEqual(r["values"]["s1_state"]["value"], "closed")
        self.assertEqual(r["values"]["s2_state"]["value"], "short to ground")
        self.assertEqual(r["values"]["s4_state"]["value"], "broken wire or short to battery")
        self.assertEqual(r["values"]["s1_mv"]["value"], 5000)
        self.assertNotIn("applies", systems.live(Fake(), "parking-brake", full=False)["errors"])

    def test_battery_screen_reads_obd_voltage_and_saves_tests(self):
        from wrenchlight import systems

        class Fake:
            def obd(self, req, timeout=1.0):
                return [bytes.fromhex("41 42 30 34")] if req[1] == 0x42 else [bytes.fromhex("41 0C 00 00")]

            def kwp(self, addr, req, timeout=2.0):
                return bytes([0x62]) + req[1:] + bytes.fromhex("01 02")
        r = systems.live(Fake(), "battery")
        self.assertEqual(r["values"]["volts"]["value"], 12.34)
        self.assertEqual(r["values"]["rpm"]["value"], 0)
        self.assertIn("ibs", r["raw"])
        with tempfile.TemporaryDirectory() as d:
            old, systems.BATTERY_TESTS = systems.BATTERY_TESTS, d
            try:
                out = systems.save_battery_test({"samples": [{"t": 1, "v": 12.3}]})
                self.assertTrue(os.path.exists(out["path"]))
                with self.assertRaises(ValueError):
                    systems.save_battery_test({"nope": 1})
            finally:
                systems.BATTERY_TESTS = old

    def test_system_controls_hand_back_and_stay_confirmed(self):
        from wrenchlight import service
        for k in ("ehc-deflate-left", "ehc-inflate-right", "ehc-hand-back", "emf-assembly-on", "window-passenger-open"):
            f = service.BY_KEY[k]
            self.assertIn(k, service.TRIAL_APPROVED)
            self.assertTrue(f.system)
            self.assertTrue(f.before, k)  # the safety list is always shown
        for k in ("ehc-deflate-left", "ehc-inflate-right"):
            steps = service.BY_KEY[k].steps
            backs = [s for s in steps if s.always]
            self.assertEqual(len(backs), 2, k)
            self.assertTrue(all(s.request[2] == 0x00 for s in backs))
        for f in service.FUNCTIONS:
            for st in f.steps:
                self.assertNotIn(st.request[0], (0x34, 0x35, 0x36, 0x37, 0x2E, 0x3B), f.key)

    def test_ehc_valve_jobs_never_approved(self):
        from wrenchlight import bmwjobs
        for k in bmwjobs.APPROVED_READS:
            self.assertNotIn(bmwjobs.BY_KEY[k].request[0], (0x2E, 0x30, 0x31, 0x3B, 0x3D), k)
        self.assertIn("ehc-heights", bmwjobs.APPROVED_READS)

    def test_job_table(self):
        from wrenchlight import bmwjobs, service
        labels = {bmwjobs.CAPTURED_TARGET, bmwjobs.REAL_OTHER, bmwjobs.SGBD_DERIVED, bmwjobs.SIMULATOR, bmwjobs.NO_SOURCE}
        for j in bmwjobs.JOBS:
            self.assertIn(j.evidence, labels, j.key)
            self.assertTrue(j.source, j.key)
            if j.request is None:
                self.assertNotEqual(j.evidence, bmwjobs.CAPTURED_TARGET, j.key)
        # Only standard commands and ones proven on Carl's E70 may be "ready".
        reg = bmwjobs.BY_KEY["dme-battery-register"]
        self.assertFalse(reg.read_only)
        self.assertEqual(reg.request, bytes.fromhex("31 30 00 10 00"))  # BMWDB n62_tue2 '0x3130001000'
        self.assertEqual(service.BY_KEY["battery-register"].status, "trial")
        self.assertEqual(service.BY_KEY["battery-register"].steps[0].request, reg.request)
        for f in service.FUNCTIONS:
            if f.status == "ready":
                self.assertIn(f.key, ("clear-all-faults", "window-driver-open", "window-driver-close"))
        # EMF and FRM addresses agree with the module list
        from wrenchlight import modules
        self.assertEqual(modules.BY_ADDRESS[bmwjobs.EMF].short, "EMF")
        self.assertEqual(modules.BY_ADDRESS[bmwjobs.FRM].short, "FRM")
        self.assertEqual(service.BY_KEY["emf-assembly-on"].module, 0x2A)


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
        r = d.live()
        live = {v["key"]: v["value"] for v in r["values"]}
        self.assertTrue(600 <= live["rpm"] <= 2600, live)
        if getattr(self, "obd", True):
            self.assertEqual([f["code"] for f in d.obd_faults()], ["P0171", "P0303"])
            self.assertEqual(r["source"], "obd")
            self.assertEqual(live["volts"], 13.93)
        else:  # like the THOR: no standard OBD, so the engine computer's own values stand in
            self.assertEqual(r["source"], "dme")
            self.assertEqual(live["volts"], 13.94)
            self.assertTrue(15 <= live["coolant"] <= 95, live)
            self.assertIn("oil", live)
            self.assertEqual(live["stft1"], 2.0)
            full = {v["key"]: v["value"] for v in d.live(everything=True)["values"]}
            self.assertEqual(full["battery_volts"], 12.62)
            self.assertEqual(full["battery_amps"], -2.4)


class SimFlow(FlowMixin, unittest.TestCase):
    def test(self):
        self.run_flow(SimLink())


class BmwFastTcpFlow(FlowMixin, unittest.TestCase):
    obd = False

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


class ThorBehaviourTests(unittest.TestCase):
    """What Carl's THOR does that the old simulator didn't (2026-12-14)."""

    def test_silent_adapter_is_reconnected(self):
        class Silent(links.Link):
            name = "bmw-fast"

            def __init__(self):
                super().__init__()
                self.dead, self.reopened = True, 0

            def _kwp(self, target, payload, timeout):
                if self.dead:
                    raise TimeoutError("no answer")
                return bytes([payload[0] + 0x40]) + payload[1:]

            def _reopen(self):
                self.reopened += 1
                self.dead = False
                return True
        lk = Silent()
        for _ in range(2):
            with self.assertRaises(TimeoutError):
                lk.kwp(0x12, bytes([0x22, 0x40, 0x00]), 1.5)
        self.assertEqual(lk.kwp(0x12, bytes([0x22, 0x40, 0x00]), 1.5), bytes([0x62, 0x40, 0x00]))
        self.assertEqual(lk.reopened, 1)
        # a module scan (short timeouts) never triggers it
        lk2 = Silent()
        for _ in range(5):
            with self.assertRaises(TimeoutError):
                lk2.kwp(0x55, bytes([0x1A, 0x80]), 0.35)
        self.assertEqual(lk2.reopened, 0)
        # and a write is never repeated
        lk3 = Silent()
        lk3.silent = 5
        with self.assertRaises(TimeoutError):
            lk3.kwp(0x72, bytes([0x30, 0x0A, 0x07, 0x01]), 1.5, permit=frozenset({0x30}))
        self.assertEqual(lk3.reopened, 0)

    def test_battery_screen_without_obd(self):
        port = free_port()
        srv = SimServer(port, "bmw-fast")
        srv.start_background()
        link = BmwFastTcpLink("127.0.0.1", port)
        try:
            r = systems.live(link, "battery")
            self.assertEqual(r["values"]["volts"]["value"], 12.62)  # battery sensor (IBS), more precise
            self.assertIn("rpm", r["values"])
            self.assertFalse(link.obd_ok)
            r = systems.live(link, "battery")  # OBD isn't asked again on this connection
            self.assertNotIn("volts", r["errors"])
            self.assertEqual(systems.live(link, "air-suspension")["values"]["left"]["value"], 412)
        finally:
            link.close()
            srv.shutdown()

    def test_dme_layout(self):
        from wrenchlight import dme
        from wrenchlight.simulator import SimulatedE70
        ans = SimulatedE70()._dme_values()
        self.assertTrue(dme.byte_order(ans))
        v = dme.decode(ans, dme.MESSWERTE_FIELDS)
        self.assertEqual(v["volts"]["value"], 13.94)
        self.assertEqual(v["iat"]["value"], 24.75)
        self.assertAlmostEqual(v["pedal_v"]["value"], 0.74, delta=0.01)
        # swapped bytes: the pedal check spots it
        sw = bytearray(ans)
        sw[26], sw[27] = sw[27], sw[26]
        self.assertFalse(dme.byte_order(bytes(sw)))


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


def _prime(bits):
    import random
    while True:
        n = random.getrandbits(bits) | (1 << (bits - 1)) | 1
        if all(pow(a, n - 1, n) == 1 for a in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)):
            return n


class TestSigner:
    """A throwaway RSA key that signs passes exactly like the site does."""

    def __init__(self):
        e = 65537
        while True:
            p, q = _prime(512), _prime(512)
            phi = (p - 1) * (q - 1)
            if p != q and phi % e:
                break
        self.n, self.e, self.d = p * q, e, pow(e, -1, phi)

    def sign_pass(self, payload):
        import base64
        import hashlib
        from wrenchlight import licence as L
        b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
        head = b64(json.dumps(payload).encode())
        k = (self.n.bit_length() + 7) // 8
        t = L._SHA256_PREFIX + hashlib.sha256(head.encode()).digest()
        em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
        sig = pow(int.from_bytes(em, "big"), self.d, self.n).to_bytes(k, "big")
        return head + "." + b64(sig)


class GuideTests(unittest.TestCase):
    def _state(self):
        from wrenchlight.server import State
        return State()

    def test_no_adapter(self):
        from wrenchlight import guide
        with tempfile.TemporaryDirectory() as d:
            r = guide.auto_connect(self._state(), settings_path=os.path.join(d, "s.json"),
                                   probe_fn=lambda: {"found": [], "best": None, "report": "x"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["steps"][0]["state"], "fail")
        self.assertIn("WiFi", r["steps"][0]["msg"])

    def test_connects_then_remembers(self):
        from wrenchlight import guide
        from wrenchlight.simulator import SimulatedE70
        port = free_port()
        srv = SimServer(port, "elm327")
        srv.start_background()
        try:
            with tempfile.TemporaryDirectory() as d:
                sp = os.path.join(d, "s.json")
                st = self._state()
                best = {"kind": "elm327", "host": "127.0.0.1", "port": port}
                r = guide.auto_connect(st, settings_path=sp, probe_fn=lambda: {"found": [best], "best": best, "report": "x"})
                self.assertTrue(r["ok"], r)
                self.assertEqual([x["state"] for x in r["steps"]], ["done"] * 3)
                st.disconnect()

                def no_probe():
                    raise AssertionError("should use the saved settings")
                self.assertTrue(guide.auto_connect(st, settings_path=sp, probe_fn=no_probe)["ok"])
                st.disconnect()
                # ignition off: the adapter answers but no module does
                srv.car.ecus.clear()
                r = guide.auto_connect(st, settings_path=sp, probe_fn=no_probe)
                self.assertFalse(r["ok"])
                self.assertEqual(r["steps"][2]["state"], "fail")
                self.assertIn("ignition", r["steps"][2]["msg"])
        finally:
            srv.shutdown()


class LiveDataTests(unittest.TestCase):
    def test_support_bitmap(self):
        from wrenchlight import livedata
        self.assertEqual(livedata.parse_support(bytes([0x41, 0x00, 0x80, 0x00, 0x00, 0x01])), {0x01, 0x20})

    def test_supported_only_and_misfires(self):
        d = Diagnostics(SimLink())
        keys = {v["key"] for v in d.live(everything=True)["values"]}
        self.assertIn("oil", keys)
        self.assertNotIn("cat_b1", keys)  # the simulated car doesn't report catalyst temps
        self.assertEqual({v["key"] for v in d.live()["values"]} - set(__import__("wrenchlight.livedata").livedata.DEFAULT_KEYS), set())
        m = {c["cylinder"]: c for c in d.misfires()["cylinders"]}
        self.assertEqual(len(m), 8)
        self.assertEqual((m[5]["recent"], m[5]["average"]), (7, 4))

    def test_misfires_over_elm(self):
        srv = SimServer(free_port(), "elm327")
        srv.start_background()
        link = ElmTcpLink("127.0.0.1", srv.server_address[1])
        try:
            m = {c["cylinder"]: c for c in Diagnostics(link).misfires()["cylinders"]}
            self.assertEqual(m[5]["recent"], 7)
        finally:
            link.close()
            srv.shutdown()

    def test_descriptions(self):
        self.assertIn("misfire", dtc.SAE_GENERIC["P0305"].lower())


class LicenceTests(unittest.TestCase):
    def setUp(self):
        import hashlib
        import time
        from wrenchlight import licence as L
        self.L, self.s = L, TestSigner()
        self.key, self.dev = "ABCD1234-EFGH-5678", "0123456789abcdef0123456789abcdef"
        self.kh = hashlib.sha256(self.key.encode()).hexdigest()[:32]
        self.now = time.time()
        self._n = L.PUB_N
        L.PUB_N = self.s.n
        L.rsa_verify.__defaults__ = (self.s.n, 65537)

    def tearDown(self):
        self.L.PUB_N = self._n
        self.L.rsa_verify.__defaults__ = (self._n, 65537)

    def make(self, **kw):
        p = {"v": 1, "k": self.kh, "d": self.dev, "i": "inst", "e": "", "iat": self.now, "exp": self.now + 1000}
        p.update(kw)
        return self.s.sign_pass(p)

    def test_good_pass(self):
        self.assertEqual(self.L.check_pass(self.make(), self.dev, self.key)["i"], "inst")

    def test_rejects(self):
        L = self.L
        bad = [
            (self.make(), "f" * 32, self.key),             # another device
            (self.make(), self.dev, "OTHER-KEY-0000"),     # another key
            (self.make(exp=self.now - 1), self.dev, self.key),  # expired
            ("garbage", self.dev, self.key),               # damaged
        ]
        tok = self.make()
        head, sig = tok.split(".")
        forged_head = head[:-2] + ("AA" if head[-2:] != "AA" else "BB")
        bad.append((forged_head + "." + sig, self.dev, self.key))  # edited payload
        for tok, dev, key in bad:
            with self.assertRaises(L.LicenceError):
                L.check_pass(tok, dev, key)

    def test_licence_file(self):
        with tempfile.TemporaryDirectory() as d:
            lic = self.L.Licence(os.path.join(d, "licence.json"))
            self.assertFalse(lic.licensed)
            lic.device = self.dev
            lic.data = {"key": self.key, "instance": "inst", "pass": self.make()}
            self.assertTrue(lic.licensed)
            self.assertEqual(lic.status()["key_hint"], "…5678")


class _Licensed:
    licensed = True


class ServerTests(unittest.TestCase):
    def test_unlicensed(self):
        from wrenchlight import server
        with tempfile.TemporaryDirectory() as d:
            server.LICENCE = server.Licence(os.path.join(d, "licence.json"))
            port = free_port()
            httpd = server.serve(port)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            base = "http://127.0.0.1:%d" % port
            try:
                with urllib.request.urlopen(base + "/api/licence") as r:
                    self.assertFalse(json.loads(r.read())["licensed"])
                for path in ("/api/status", "/api/live"):
                    with self.assertRaises(urllib.error.HTTPError) as cm:
                        urllib.request.urlopen(base + path)
                    self.assertEqual(cm.exception.code, 402)
                req = urllib.request.Request(base + "/api/connect", data=b'{"mode":"simulator"}',
                                             headers={"Content-Type": "application/json"})
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(req)
                self.assertEqual(cm.exception.code, 402)
                # the website may only ask whether the app is running
                req = urllib.request.Request(base + "/api/hello", headers={"Origin": "https://wrenchlight.tekwagon.com"})
                with urllib.request.urlopen(req) as r:
                    self.assertEqual(r.headers["Access-Control-Allow-Origin"], "https://wrenchlight.tekwagon.com")
                    self.assertEqual(json.loads(r.read())["app"], "wrenchlight")
                # other websites, plain-text form posts and rebinding tricks are refused
                for path, data, hdrs in [
                    ("/api/licence", None, {"Origin": "https://evil.example"}),
                    ("/api/clear", b'{"addr":"12","confirm":"CLEAR"}', {"Content-Type": "text/plain"}),
                    ("/api/clear", b'{"addr":"12","confirm":"CLEAR"}', {"Content-Type": "application/json", "Origin": "https://wrenchlight.tekwagon.com"}),
                    ("/api/hello", None, {"Host": "attacker.example:%d" % port}),
                ]:
                    with self.assertRaises(urllib.error.HTTPError) as cm:
                        urllib.request.urlopen(urllib.request.Request(base + path, data=data, headers=hdrs))
                    self.assertEqual(cm.exception.code, 403, path)
            finally:
                httpd.shutdown()
                server.LICENCE = None

    def test_api(self):
        from wrenchlight import server
        from wrenchlight.server import serve
        server.LICENCE = _Licensed()
        self.addCleanup(setattr, server, "LICENCE", None)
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
        self.assertEqual(len(call("/api/scan", {})[1]["modules"]), 9)
        # Car check: every row read-only, saved; tyres decoded from the simulated RDC; a session log on disk
        tmp = tempfile.mkdtemp()
        old_dir = checkup.CHECK_DIR
        checkup.CHECK_DIR = tmp
        try:
            code, r = call("/api/checkup", {})
        finally:
            checkup.CHECK_DIR = old_dir
        self.assertEqual(code, 200, r)
        self.assertEqual(r["total"], len(checkup.STEPS) + 1)
        self.assertGreaterEqual(r["ok"], len(checkup.STEPS) - 1)
        self.assertTrue(os.path.exists(r["saved"]))
        self.assertTrue(r["log_file"] and os.path.exists(r["log_file"]))
        self.assertIn("Car check", open(r["log_file"]).read())
        t = call("/api/system-live?system=tyres")[1]
        self.assertEqual(t["values"]["fl_pressure"]["value"], 2.45)
        self.assertEqual(t["values"]["rr_temp"]["value"], 17)
        self.assertEqual(t["values"]["rl_target"]["value"], 2.4)
        self.assertEqual(call("/api/clear", {"addr": "12"})[0], 400)
        self.assertEqual(call("/api/clear", {"addr": "12", "confirm": "CLEAR"})[0], 200)
        self.assertEqual(call("/api/faults?addr=12")[1]["faults"], [])
        self.assertEqual(call("/api/live")[0], 200)
        httpd.shutdown()


class ShareTests(unittest.TestCase):
    """Viewing from an iPad or phone on the same WiFi, behind a PIN."""

    def test_pin_and_cookie(self):
        from wrenchlight import server, share
        server.LICENCE = _Licensed()
        self.addCleanup(setattr, server, "LICENCE", None)
        port = free_port()
        sh = share.Share()
        sh.start(server.RemoteHandler, port)
        old, share.SHARE = share.SHARE, sh
        self.addCleanup(setattr, share, "SHARE", old)
        self.addCleanup(sh.stop)
        base = "http://127.0.0.1:%d" % port

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)

        def get(path, cookie=None, hdrs=None):
            h = dict(hdrs or {})
            if cookie:
                h["Cookie"] = cookie
            try:
                with opener.open(urllib.request.Request(base + path, headers=h)) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()

        def pin(value):
            req = urllib.request.Request(base + "/view/pin", data=("pin=%s" % value).encode())
            try:
                with opener.open(req) as r:
                    return r.status, r.headers, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.headers, e.read()

        st = sh.status()
        self.assertTrue(st["on"])
        self.assertEqual(len(st["pin"]), 6)
        # without the PIN, every page is the PIN page and the API stays shut
        code, body = get("/api/status")
        self.assertIn(b"6-digit PIN", body)
        code, _, body = pin("000000" if st["pin"] != "000000" else "111111")
        self.assertIn(b"PIN isn", body)
        code, headers, _ = pin(st["pin"])
        self.assertEqual(code, 303)
        cookie = headers["Set-Cookie"].split(";")[0]
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        code, body = get("/api/status", cookie)
        self.assertEqual(code, 200)
        self.assertIn("connected", json.loads(body))
        self.assertIn(b"Wrenchlight", get("/", cookie)[1])
        # viewers cannot switch sharing, see the PIN or touch the licence
        self.assertEqual(get("/api/share", cookie)[0], 403)
        # a name instead of an IP address (DNS rebinding) is refused
        self.assertEqual(get("/api/status", cookie, {"Host": "evil.example:%d" % port})[0], 403)
        # a made-up cookie gets the PIN page
        self.assertIn(b"6-digit PIN", get("/api/status", "wl_view=guess")[1])

    def test_lockout(self):
        from wrenchlight import share
        sh = share.Share()
        sh.pin, sh.httpd = "123456", object()  # pretend it is on
        for _ in range(5):
            self.assertIsNone(sh.try_pin("999999"))
        self.assertIsNone(sh.try_pin("123456"))  # locked for a minute even with the right PIN
        sh.locked_until = 0
        self.assertTrue(sh.try_pin("123456"))
        sh.httpd = None

    def test_share_switch(self):
        from wrenchlight import server, share
        server.LICENCE = _Licensed()
        self.addCleanup(setattr, server, "LICENCE", None)
        old_port = share.PORT
        share.PORT = free_port()
        self.addCleanup(setattr, share, "PORT", old_port)
        port = free_port()
        httpd = server.serve(port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.shutdown)
        self.addCleanup(share.SHARE.stop)

        def post(body):
            req = urllib.request.Request("http://127.0.0.1:%d/api/share" % port, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req) as r:
                return json.loads(r.read())
        on = post({"on": True})
        self.assertTrue(on["on"])
        self.assertRegex(on["pin"], r"^\d{6}$")
        off = post({"on": False})
        self.assertEqual(off, {"on": False, "pin": "", "urls": []})


if __name__ == "__main__":
    unittest.main()
