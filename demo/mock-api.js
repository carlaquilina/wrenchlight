// Browser-only stand-in for the Wrenchlight engine, so the screens can be tried
// without installing anything. It answers the same API with a simulated E70.
(function () {
  const TESTER = 0xF1;
  const hex = b => b.map(x => x.toString(16).toUpperCase().padStart(2, "0")).join(" ");
  const tel = (t, s, d) => { const h = [0x80 | d.length, t, s, ...d]; return hex([...h, h.reduce((a, b) => a + b, 0) & 0xFF]); };
  const MODS = {0x00:["JBE","Junction box electronics"],0x01:["ACSM","Airbag / crash safety module"],0x02:["SZL","Steering column switch cluster"],
    0x12:["DME","Engine control (Bosch ME9.2, N62)"],0x18:["EGS","Automatic transmission (ZF 6HP)"],0x19:["VTG","Transfer case (xDrive)"],
    0x1C:["LDM","Longitudinal dynamics management"],0x29:["DSC","Dynamic stability control / ABS"],0x2E:["EDC","Electronic damper control"],
    0x38:["EHC","Rear air suspension"],0x40:["CAS","Car access system"],0x56:["FZD","Roof function centre"],0x5D:["KBM","Body basic module"],
    0x60:["KOMBI","Instrument cluster"],0x63:["CCC/CIC","Head unit / navigation"],0x64:["PDC","Park distance control"],0x6D:["SM","Seat module"],
    0x71:["AHM","Trailer module"],0x72:["FRM","Footwell module (lights)"],0x73:["CID","Central information display"],0x78:["IHKA","Climate control"],0xA0:["CIC","Car information computer"]};
  const ecus = {0x12:{part:"7568412",f:[[0x2A82,0x60],[0x29E0,0x20]]},0x18:{part:"7572633",f:[]},0x29:{part:"6780120",f:[[0x5E20,0x20]]},
    0x40:{part:"6943835",f:[]},0x60:{part:"9187066",f:[]},0x72:{part:"6981467",f:[[0xA6B4,0x60]]},0x78:{part:"9195470",f:[]}};
  const STORAGE = ["No fault stored","Stored, not present now","Present, maturing","Present now"];
  const SAE = {P0171:"System too lean (bank 1)",P0303:"Cylinder 3 misfire"};
  const t0 = Date.now();
  let connected = false, seq = 0, prog = {done: 0, total: 0};
  const log = [];
  const addLog = (d, text) => { log.push({n: ++seq, t: new Date().toTimeString().slice(0, 8), d, text}); if (log.length > 600) log.shift(); };

  function kwp(t, p) {
    addLog("tx", tel(t, TESTER, p));
    const e = ecus[t];
    if (!e) return null;
    let r;
    if (p[0] === 0x1A) r = [0x5A, 0x80, ..."0000".split("").map(c => c.charCodeAt(0)), ...e.part.split("").map(c => c.charCodeAt(0)), 1, 2, 3];
    else if (p[0] === 0x18) r = [0x58, e.f.length, ...e.f.flatMap(([c, s]) => [c >> 8, c & 0xFF, s])];
    else if (p[0] === 0x14) { e.f = []; r = [0x54, 0xFF, 0xFF]; }
    addLog("rx", tel(TESTER, t, r));
    return r;
  }
  function live(all) {
    const t = (Date.now() - t0) / 1000, w = 0.5 + 0.5 * Math.sin(t / 3), rpm = 700 + 1800 * w, tp = 20 + 60 * w;
    const v = {rpm: rpm / 4 * 4, coolant: Math.min(92, 20 + t * 2), iat: 25, speed: Math.max(0, Math.floor((rpm - 800) / 30)), load: tp, throttle: tp,
      maf: rpm / 4 * 100 / 10 / 100, timing: 12, stft1: 1.56, ltft1: 7.81, stft2: -1.56, ltft2: 2.34, volts: 13.93,
      oil: Math.min(105, 20 + t * 1.5), ambient: 18, fuel: 54.9, pedal: tp / 2, lambda_b1: 1, lambda_b2: 0.99, o2_b1s2: 0.7, o2_b2s2: 0.75,
      runtime: Math.floor(t), dist_clear: 500, warmups: 12};
    const defs = [["rpm","Engine speed","rpm",0,7000],["coolant","Coolant temp","°C",-40,130],["iat","Intake air temp","°C",-40,80],["speed","Vehicle speed","km/h",0,250],
      ["load","Calculated load","%",0,100],["throttle","Throttle position","%",0,100],["maf","Mass air flow","g/s",0,300],["timing","Ignition advance","°",-20,50],
      ["stft1","Short fuel trim B1","%",-25,25],["ltft1","Long fuel trim B1","%",-25,25],["stft2","Short fuel trim B2","%",-25,25],["ltft2","Long fuel trim B2","%",-25,25],["volts","Module voltage","V",10,16],["oil","Oil temp","°C",-40,150]].concat(all ? [
      ["ambient","Outside air temp","°C",-40,50],["fuel","Fuel level","%",0,100],["pedal","Accelerator pedal","%",0,100],
      ["lambda_b1","Lambda bank 1 (front)","λ",0.7,1.3],["lambda_b2","Lambda bank 2 (front)","λ",0.7,1.3],["o2_b1s2","O2 bank 1 (rear)","V",0,1.1],
      ["o2_b2s2","O2 bank 2 (rear)","V",0,1.1],["runtime","Time since engine start","s",0,3600],["dist_clear","Distance since codes cleared","km",0,10000],
      ["warmups","Warm-ups since codes cleared","",0,255]] : []);
    addLog("tx", "OBD 01 (" + defs.length + " values)"); 
    return defs.map(([key, name, unit, lo, hi]) => ({key, name, unit, lo, hi, value: Math.round(v[key] * 100) / 100}));
  }
  const ok = o => ({ok: true, status: 200, json: async () => o});
  const err = (code, m) => { addLog("error", m); return {ok: false, status: code, statusText: m, json: async () => ({error: m})}; };
  const status = () => ({connected, mode: connected ? "simulator" : null, version: "0.6.0 demo"});
  const wait = ms => new Promise(r => setTimeout(r, ms));

  window.fetch = async function (path, opts) {
    const u = new URL(path, "https://demo.local/"), b = opts && opts.body ? JSON.parse(opts.body) : {};
    const p = u.pathname;
    if (p === "/api/licence") return ok({licensed: true, demo: true, buy_url: "https://buy.polar.sh/polar_cl_JcQhNTosU0MEFBA8BPvrAFzjnFg9h2DcmGzat4MRNe4"});
    if (p === "/api/status") return ok(status());
    if (p === "/api/log") { const a = +u.searchParams.get("after") || 0; return ok(log.filter(e => e.n > a)); }
    if (p === "/api/scan-progress") return ok(prog);
    if (p === "/api/connect") {
      if (b.mode !== "simulator") return err(502, "This online demo can't reach a real adapter. Install the app on your Mac or Android unit for that, or pick Simulator.");
      connected = true; addLog("info", "Connected: simulator"); return ok(status());
    }
    if (p === "/api/autoconnect") { await wait(900); connected = true; addLog("info", "Connected: simulator (demo)");
      return ok({ok: true, status: status(), steps: [
        {label: "Find the THOR adapter on WiFi", state: "done", msg: "Demo: using a simulated adapter"},
        {label: "Adapter answers", state: "done", msg: "Simulated"},
        {label: "Car answers", state: "done", msg: "Simulated E70 engine computer answered"}]}); }
    if (p === "/api/disconnect") { connected = false; addLog("info", "Disconnected"); return ok(status()); }
    if (p === "/api/probe") { await wait(600); return ok({lines: ["The probe looks for the THOR adapter on your WiFi.", "It only works in the installed app, not in this online demo."], best: null, report: "(not saved in the demo)"}); }
    if (p === "/api/readings") return ok({readings: READINGS});
    if (p === "/api/reports") return ok({reports: reports.map(summary)});
    if (p === "/api/report") { const r = reports.find(x => x.id === u.searchParams.get("id")); return r ? ok(r) : err(400, "Unknown report"); }
    if (p === "/api/reports/save") { const now = new Date(), r = Object.assign({}, b.report, {id: "scan-" + now.toISOString().replace(/\D/g, "").slice(0, 8) + "-" + now.toTimeString().slice(0, 8).replace(/:/g, "") + "-" + (reports.length + 1),
        created_ts: Math.floor(now / 1000), created: now.toISOString(), app_version: "0.6.0 demo"}); reports.unshift(r); addLog("info", "Scan report saved: " + r.id); return ok(summary(r)); }
    if (p === "/api/reports/delete") { reports = reports.filter(x => x.id !== b.id); return ok({ok: true}); }
    if (p === "/api/notes") { if (b && "key" in b) { if (String(b.text).trim()) notes[b.key] = String(b.text).trim(); else delete notes[b.key]; } return ok({notes}); }
    if (!connected) return err(502, "Not connected");
    if (p === "/api/scan") {
      const addrs = b.full ? [...Array(256).keys()].filter(a => ![0xF1, 0x33, 0xDF, 0xEF].includes(a)) : Object.keys(MODS).map(Number);
      const found = [];
      for (let i = 0; i < addrs.length; i++) {
        prog = {done: i + 1, total: addrs.length};
        await wait(b.full ? 8 : 60);
        const r = kwp(addrs[i], [0x1A, 0x80]);
        if (!r) continue;
        const m = MODS[addrs[i]] || ["?", "Unknown module"], body = r.slice(2);
        found.push({address: addrs[i].toString(16).toUpperCase().padStart(2, "0"), short: m[0], name: m[1], known: !!MODS[addrs[i]],
          ident_hex: hex(body), ident_text: body.map(c => c >= 32 && c < 127 ? String.fromCharCode(c) : ".").join("")});
      }
      return ok({modules: found});
    }
    if (p === "/api/faults") {
      await wait(250);
      const r = kwp(parseInt(u.searchParams.get("addr"), 16), [0x18, 0x02, 0xFF, 0xFF]);
      if (!r) return err(504, "no answer from 0x" + u.searchParams.get("addr"));
      const out = [];
      for (let i = 0; i < r[1]; i++) {
        const [hi, lo, st] = r.slice(2 + 3 * i, 5 + 3 * i), flags = [STORAGE[(st >> 5) & 3]];
        if (st & 0x80) flags.push("Warning lamp requested");
        out.push({code: (hi * 256 + lo).toString(16).toUpperCase().padStart(4, "0"), status: st.toString(16).toUpperCase(), kind: "bmw", description: "", flags});
      }
      return ok({faults: out});
    }
    if (p === "/api/obd-faults") { await wait(250); addLog("tx", "OBD 03"); addLog("rx", "OBD 43 02 01 71 03 03");
      return ok({faults: ["P0171", "P0303"].map(c => ({code: c, status: null, kind: "obd", description: SAE[c], flags: []}))}); }
    if (p === "/api/clear") {
      if (b.confirm !== "CLEAR") return err(400, "Clearing needs confirmation");
      addLog("info", "User confirmed clearing faults in module " + b.addr);
      kwp(parseInt(b.addr, 16), [0x14, 0xFF, 0xFF]); return ok({ok: true});
    }
    if (p === "/api/live") { await wait(120); return ok({values: live(u.searchParams.get("all") === "1")}); }
    if (p === "/api/misfires") { await wait(400); addLog("tx", "OBD 06 A2-A9 (misfire monitor)");
      const m = {1: [0, 0], 2: [0, 0], 3: [0, 1], 4: [0, 0], 5: [7, 4], 6: [0, 0], 7: [0, 0], 8: [1, 0]};
      return ok({cylinders: Object.entries(m).map(([c, [recent, average]]) => ({cylinder: +c, recent, average}))}); }
    if (p === "/api/service") return ok({functions: SERVICE});
    if (p === "/api/readings/read") { await wait(300);
      const r = READINGS.find(x => x.key === b.key); addLog("tx", "(demo) " + r.request);
      return ok(Object.assign({}, r, {ok: false, error: "the online demo has no real car to read from"})); }
    if (p === "/api/service/check") { await wait(500);
      if (b.key !== "clear-all-faults") return ok({ok: true, runnable: false, modules: [], message: "The car answered, but this function isn't available yet."});
      return ok({ok: true, runnable: true, message: "Ready.", modules: Object.keys(ecus).map(a => ({address: (+a).toString(16).toUpperCase().padStart(2, "0"), short: (MODS[a] || ["?"])[0]}))}); }
    if (p === "/api/service/run") { await wait(900);
      addLog("info", "User confirmed " + b.key + "; backup saved");
      const res = Object.keys(ecus).map(a => { kwp(+a, [0x14, 0xFF, 0xFF]); return {module: (MODS[a] || ["?"])[0] + " (0x" + (+a).toString(16).toUpperCase().padStart(2, "0") + ")", ok: true}; });
      return ok({ok: true, results: res, backup: "~/Wrenchlight/backups/demo-clear-all-faults.json"}); }
    if (p === "/api/share") {
      if (b && "on" in b) share = b.on ? {on: true, pin: "482913", urls: ["http://192.168.1.23:8766/"]} : {on: false, pin: "", urls: []};
      return ok(share); }
    return err(404, "not found");
  };
  // Generated from wrenchlight/service.py (tests check they match).
  const SERVICE = [{"key": "clear-all-faults", "group": "service", "title": "Clear all fault memories", "summary": "Erases the stored fault codes in every module that answers. Faults that are still present come back. Read and save the faults first if you want a record.", "risk": "low", "before": ["Ignition on, engine off"], "status": "ready", "module": "all"}, {"key": "cbs-reset-oil", "group": "service", "title": "Reset the engine oil service", "summary": "Resets the engine oil service after an oil change. On the E70 the engine computer keeps this item, not the instrument cluster.", "risk": "low", "before": ["Ignition on, engine off"], "status": "planned", "module": "DME (0x12)"}, {"key": "cbs-reset-brakes", "group": "service", "title": "Reset the brake pad service", "summary": "Resets the front or rear brake pad service after new pads and wear sensor. On the E70 the stability control (DSC) keeps these items.", "risk": "low", "before": ["Ignition on, engine off"], "status": "planned", "module": "DSC (0x29)"}, {"key": "cbs-reset-microfilter", "group": "service", "title": "Reset the microfilter service", "summary": "Resets the cabin microfilter service after a new filter. On the E70 the climate control keeps it.", "risk": "low", "before": ["Ignition on, engine off"], "status": "planned", "module": "IHKA (0x78)"}, {"key": "cbs-reset-cluster", "group": "service", "title": "Reset brake fluid or vehicle check", "summary": "Resets the items the instrument cluster keeps itself: brake fluid, vehicle check and the statutory inspections.", "risk": "low", "before": ["Ignition on, engine off"], "status": "planned", "module": "KOMBI (0x60)"}, {"key": "battery-history", "group": "service", "title": "Battery registration history", "summary": "Shows the mileage of the last five battery registrations the engine computer remembers, so you can see whether a replacement was registered. Read-only.", "risk": "low", "before": ["Ignition on, engine off"], "status": "planned", "module": "DME (0x12)"}, {"key": "battery-register", "group": "service", "title": "Register a new battery", "summary": "Tells the engine computer a new battery is fitted so it charges it correctly. Do this every time the battery is replaced.", "risk": "low", "before": ["Ignition on, engine off", "The new battery is the same type and size as the old one"], "status": "planned", "module": "DME (0x12)"}, {"key": "emf-values", "group": "component", "title": "Parking brake: live values", "summary": "Shows what the electric parking brake module sees: motor current, clamping force, switch and position. Read-only.", "risk": "low", "before": ["Ignition on, engine off"], "status": "planned", "module": "EMF (0x2A)"}, {"key": "emf-release-apply", "group": "component", "title": "Parking brake: release and apply", "summary": "Commands the parking brake motor to release or apply while you watch the values, to find a sticking caliper, a weak motor or a bad switch.", "risk": "medium", "before": ["Ignition on, engine off", "The car is on level ground, in P, with the wheels chocked"], "status": "planned", "module": "EMF (0x2A)"}, {"key": "egs-adapt-reset", "group": "adaptation", "title": "Reset gearbox adaptations", "summary": "Clears the shift adaptations the ZF 6HP has learned. Useful after a fluid change. Shifts can feel firm for the first drives while it relearns.", "risk": "medium", "before": ["Ignition on, engine off", "The car is parked, in P, with the handbrake on"], "status": "planned", "module": "EGS (0x18)"}, {"key": "valvetronic-learn", "group": "adaptation", "title": "Valvetronic stop learning", "summary": "Relearns the end stops of the N62 Valvetronic motors, needed after replacing a motor, sensor or eccentric shaft. The motors move during the test.", "risk": "medium", "before": ["Ignition on, engine off", "A battery charger is connected (the battery must not drop below 12.5 V)"], "status": "planned", "module": "DME (0x12)"}, {"key": "throttle-adapt-reset", "group": "adaptation", "title": "Reset throttle adaptation", "summary": "Clears the learned throttle values, for example after cleaning the throttle body.", "risk": "medium", "before": ["Ignition on, engine off"], "status": "planned", "module": "DME (0x12)"}, {"key": "fuel-trim-reset", "group": "adaptation", "title": "Reset fuel trim adaptations", "summary": "Clears the learned fuel mixture corrections, for example after fixing a vacuum leak.", "risk": "medium", "before": ["Ignition on, engine off"], "status": "planned", "module": "DME (0x12)"}, {"key": "ehc-ride-height", "group": "adaptation", "title": "Calibrate rear ride height", "summary": "Calibrates the rear air suspension height sensors. Needs the car on level ground and a tape measure.", "risk": "medium", "before": ["The car is on level ground, doors closed", "Ignition on, engine off", "A battery charger is connected (the battery must not drop below 12.5 V)"], "status": "planned", "module": "EHC (0x38)"}, {"key": "window-init", "group": "adaptation", "title": "Initialise windows", "summary": "Teaches the windows their end positions again so one-touch and anti-trap work, after a battery disconnect or a regulator change.", "risk": "low", "before": ["Ignition on, engine off", "All doors closed"], "status": "planned", "module": "JBE (0x00)"}, {"key": "coding-backup", "group": "coding", "title": "Back up module coding", "summary": "Reads and saves the coding of every module, so any later change can be put back. Read-only: nothing in the car changes.", "risk": "low", "before": ["Ignition on, engine off", "A battery charger is connected (the battery must not drop below 12.5 V)"], "status": "planned", "module": "all"}, {"key": "ahl-off", "group": "coding", "title": "Turn off adaptive headlights", "summary": "Codes the light module to stop using the swivelling (adaptive) headlights, which clears a nagging adaptive-light fault. It won't fix a headlight that is out because of a dead bulb, ballast or headlight control unit. Can be put back from the backup.", "risk": "high", "before": ["Ignition on, engine off", "A battery charger is connected (the battery must not drop below 12.5 V)", "A coding backup was made today"], "status": "planned", "module": "FRM (0x72)"}, {"key": "coding-change", "group": "coding", "title": "Change coding options", "summary": "Turns features on or off, such as lights, comfort opening and the hidden menus. Always backs up first.", "risk": "high", "before": ["Ignition on, engine off", "A battery charger is connected (the battery must not drop below 12.5 V)", "A coding backup was made today"], "status": "planned", "module": "all"}];
  // Generated from wrenchlight/bmwjobs.py (tests check they match).
  const READINGS = [{"key": "dme-battery-pm1", "sgbd": "n62_tue2", "address": "12", "job": "STATUS_SYSTEMCHECK_PM_INFO_1", "request": "22 40 22", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB job description '0x224022'", "what": "Power management field 1, includes the km at the last 5 battery replacements", "results": ["STAT_BATTERIETAUSCH_LETZTER_WERT .. _FUENFTLETZTER_WERT: 0-655350 km", "STAT_KM_STAND_AKTUELL_WERT: 0-655350 km", "STAT_BATTERIELADUNG_GESAMT_WERT / ENTLADUNG: 0-19088 Ah"], "tested_on": "", "read_only": true}, {"key": "dme-battery-pm2", "sgbd": "n62_tue2", "address": "12", "job": "STATUS_SYSTEMCHECK_PM_INFO_2", "request": "22 40 23", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB job description '0x224023'", "what": "Power management field 2: registered capacity, state of health, state of charge", "results": ["STAT_BATTERIE_KAPAZITAET_WERT: 0-255 Ah", "STAT_SOH_WERT: -50..49.6 %", "STAT_SOC_FIT_WERT: 0-100 %", "STAT_KALIBRIER_EVENT_CNT_WERT: 0-255"], "tested_on": "", "read_only": true}, {"key": "dme-battery-bze", "sgbd": "n62_tue2", "address": "12", "job": "_STATUS_BZEINFO", "request": "22 40 1A", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB job description '0x22401A'", "what": "Battery condition detection: capacity loss over the last 5 starts", "results": ["STAT_QV_OUT_M_WERT: 0-99.6 %", "STAT_QV_OUT_1..5_WERT: Ah"], "tested_on": "", "read_only": true}, {"key": "dme-ubatt", "sgbd": "n62_tue2", "address": "12", "job": "STATUS_UBATT", "request": "22 40 00", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB job description '0x224000'", "what": "Battery voltage seen by the DME", "results": [], "tested_on": "", "read_only": true}, {"key": "dme-ibs", "sgbd": "n62_tue2", "address": "12", "job": "STATUS_MESSWERTE_IBS", "request": "22 40 2B", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB job description '0x22402B'", "what": "Battery sensor: temperature, voltage, current", "results": [], "tested_on": "", "read_only": true}, {"key": "emf-force-reached", "sgbd": "emf_70", "address": "2A", "job": "STATUS_FESTELLKRAFT_LESEN", "request": "22 00 01", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB job description '$22 ... $0001 F_ERREICHT'", "what": "Clamping force reached", "results": ["STAT_F_ERREICHT_WERT: 0-65535 N"], "tested_on": "", "read_only": true}, {"key": "emf-force-release", "sgbd": "emf_70", "address": "2A", "job": "STATUS_LETZTE_LOESEKRAFT", "request": "22 00 14", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB '$22 ... $0014 F_LOESE'", "what": "Last release force", "results": ["STAT_LETZTE_LOESEKRAFT_WERT: 0-65535 N"], "tested_on": "", "read_only": true}, {"key": "emf-force-apply", "sgbd": "emf_70", "address": "2A", "job": "STATUS_LETZTE_ANZUGSKRAFT", "request": "22 00 15", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB '$22 ... $0015 F_ANZ'", "what": "Last apply force", "results": ["STAT_LETZTE_ANZUGSKRAFT_WERT: 0-65535 N"], "tested_on": "", "read_only": true}, {"key": "emf-force-now", "sgbd": "emf_70", "address": "2A", "job": "STATUS_AKTUELLE_ISTKRAFT", "request": "22 00 16", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB '$22 ... $0016 F_IST'", "what": "Current force", "results": ["STAT_AKTUELLE_ISTKRAFT_WERT: 0-65535 N"], "tested_on": "", "read_only": true}, {"key": "emf-count-apply-button", "sgbd": "emf_70", "address": "2A", "job": "STATUS_BETAETIGUNGSZAEHLER_ANZ", "request": "22 00 17", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB '$22 ... $0017'", "what": "Button presses, apply direction", "results": [], "tested_on": "", "read_only": true}, {"key": "emf-count-release-button", "sgbd": "emf_70", "address": "2A", "job": "STATUS_BETAETIGUNGSZAEHLER_LOES", "request": "22 00 18", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB '$22 ... $0018'", "what": "Button presses, release direction", "results": [], "tested_on": "", "read_only": true}, {"key": "emf-count-applies", "sgbd": "emf_70", "address": "2A", "job": "STATUS_ANZAHL_FESTSTELLVORGAENGE", "request": "22 00 19", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB '$22 ... $0019'", "what": "Number of applications", "results": ["STAT_ANZAHL_FESTSTELLVORGAENGE_WERT: 0-4294967295"], "tested_on": "", "read_only": true}, {"key": "emf-count-emergency", "sgbd": "emf_70", "address": "2A", "job": "STATUS_ANZAHL_NOTENTRIEGELUNGEN", "request": "22 00 20", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB '$22 ... $0020'", "what": "Emergency releases", "results": [], "tested_on": "", "read_only": true}, {"key": "emf-count-degraded", "sgbd": "emf_70", "address": "2A", "job": "STATUS_ANZAHL_DEGRADED_MODI", "request": "22 00 21", "evidence": "Derived from the target SGBD or source code; not verified on a real target car", "source": "BMWDB '$22 ... $0021'", "what": "Times the brake ran in a degraded mode", "results": [], "tested_on": "", "read_only": true}];
  let share = {on: false, pin: "", urls: []};
  let reports = [], notes = {};
  const summary = r => { const f = r.modules.reduce((a, m) => a + (m.faults || []).length, 0) + ((r.obd && r.obd.faults) || []).length;
    return {id: r.id, created: r.created, created_ts: r.created_ts, modules: r.modules.length, with_faults: r.modules.filter(m => (m.faults || []).length).length, faults: f, connection: r.connection}; };
  window.WL_DEMO = true;
})();
