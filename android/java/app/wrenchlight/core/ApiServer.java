package app.wrenchlight.core;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URLDecoder;
import java.text.SimpleDateFormat;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Serves the same screens and JSON API as the Mac version, on 127.0.0.1 only. */
public final class ApiServer {
    public interface Assets { InputStream open(String name) throws IOException; }

    public static final String VERSION = "0.3.0";
    private final Assets assets;
    private final File dataDir;
    private ServerSocket server;
    private volatile Link link;
    private volatile Diag diag;
    private final ArrayDeque<JSONObject> log = new ArrayDeque<JSONObject>();
    private int seq;
    private volatile int scanDone, scanTotal;

    public final Link.Log logger = new Link.Log() {
        public void add(String d, String t) { addLog(d, t); }
    };

    public final Licence licence;
    public String deviceName = "Android";

    public ApiServer(Assets assets, File dataDir, Licence licence) {
        this.assets = assets; this.dataDir = dataDir; this.licence = licence;
    }

    public int start(int port) throws IOException {
        server = new ServerSocket(port, 16, InetAddress.getByName("127.0.0.1"));
        Thread t = new Thread(new Runnable() {
            public void run() {
                while (!server.isClosed()) {
                    try {
                        final Socket c = server.accept();
                        Thread h = new Thread(new Runnable() { public void run() { handle(c); } });
                        h.setDaemon(true);
                        h.start();
                    } catch (IOException e) {
                        if (server.isClosed()) return;
                    }
                }
            }
        }, "wrenchlight-http");
        t.setDaemon(true);
        t.start();
        return server.getLocalPort();
    }

    public void stop() {
        try { if (server != null) server.close(); } catch (IOException ignored) {}
        disconnect();
    }

    synchronized void addLog(String d, String text) {
        try {
            JSONObject e = new JSONObject();
            e.put("n", ++seq);
            e.put("t", new SimpleDateFormat("HH:mm:ss", Locale.US).format(new Date()));
            e.put("d", d);
            e.put("text", text);
            log.addLast(e);
            while (log.size() > 600) log.removeFirst();
        } catch (JSONException ignored) {}
    }

    private synchronized JSONArray logAfter(int after) throws JSONException {
        JSONArray a = new JSONArray();
        for (Iterator<JSONObject> it = log.iterator(); it.hasNext();) {
            JSONObject e = it.next();
            if (e.getInt("n") > after) a.put(e);
        }
        return a;
    }

    private JSONObject status() throws JSONException {
        JSONObject o = new JSONObject();
        Link l = link;
        o.put("connected", l != null);
        o.put("mode", l == null ? JSONObject.NULL : l.name());
        o.put("version", VERSION);
        return o;
    }

    private void disconnect() {
        Link l = link;
        if (l != null) { l.close(); addLog("info", "Disconnected"); }
        link = null; diag = null;
    }

    private Map<String, String> loadNotes() {
        Map<String, String> m = new HashMap<String, String>();
        try {
            File f = new File(dataDir, "notes.json");
            if (!f.exists()) return m;
            InputStream in = new FileInputStream(f);
            JSONObject o = new JSONObject(new String(readAll(in), "UTF-8"));
            in.close();
            for (Iterator<?> it = o.keys(); it.hasNext();) { String k = (String) it.next(); m.put(k, o.optString(k)); }
        } catch (Exception ignored) {}
        return m;
    }

    private Diag needDiag() throws IOException {
        Diag d = diag;
        if (d == null) throw new IOException("Not connected");
        return d;
    }

    // ---- HTTP plumbing -----------------------------------------------------
    private static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        byte[] b = new byte[8192];
        int n;
        while ((n = in.read(b)) > 0) o.write(b, 0, n);
        return o.toByteArray();
    }

    private static String readLine(InputStream in) throws IOException {
        StringBuilder s = new StringBuilder();
        int c;
        while ((c = in.read()) >= 0) {
            if (c == '\n') break;
            if (c != '\r') s.append((char) c);
        }
        return s.toString();
    }

    static final String SITE_ORIGIN = "https://wrenchlight.tekwagon.com";

    private static void respond(OutputStream out, int code, String type, byte[] body) throws IOException {
        respond(out, code, type, body, "");
    }

    private static void respond(OutputStream out, int code, String type, byte[] body, String extra) throws IOException {
        String head = "HTTP/1.1 " + code + " " + (code == 200 ? "OK" : "Error") + "\r\n" + extra
            + "Content-Type: " + type + "\r\nContent-Length: " + body.length + "\r\n"
            + "Cache-Control: no-store\r\nConnection: close\r\n\r\n";
        out.write(head.getBytes("UTF-8"));
        out.write(body);
        out.flush();
    }

    private void handle(Socket c) {
        try {
            InputStream in = new BufferedInputStream(c.getInputStream());
            OutputStream out = c.getOutputStream();
            String[] req = readLine(in).split(" ");
            if (req.length < 2) { c.close(); return; }
            int len = 0;
            String h;
            String host = "", origin = null, ctype = "";
            while ((h = readLine(in)).length() > 0) {
                int i = h.indexOf(':');
                if (i <= 0) continue;
                String name = h.substring(0, i).trim(), val = h.substring(i + 1).trim();
                if (name.equalsIgnoreCase("Content-Length")) len = Integer.parseInt(val);
                else if (name.equalsIgnoreCase("Host")) host = val;
                else if (name.equalsIgnoreCase("Origin")) origin = val;
                else if (name.equalsIgnoreCase("Content-Type")) ctype = val;
            }
            byte[] body = new byte[len];
            int got = 0;
            while (got < len) { int n = in.read(body, got, len - got); if (n < 0) break; got += n; }
            String path = req[1], query = "";
            int q = path.indexOf('?');
            if (q >= 0) { query = path.substring(q + 1); path = path.substring(0, q); }
            Map<String, String> qs = new HashMap<String, String>();
            for (String kv : query.split("&")) {
                int e = kv.indexOf('=');
                if (e > 0) qs.put(kv.substring(0, e), URLDecoder.decode(kv.substring(e + 1), "UTF-8"));
            }
            // Block other websites and DNS-rebinding tricks; the website may only ask /api/hello.
            String hostName = host.lastIndexOf(':') > 0 ? host.substring(0, host.lastIndexOf(':')) : host;
            boolean localHost = hostName.equals("127.0.0.1") || hostName.equals("localhost");
            boolean siteHello = SITE_ORIGIN.equals(origin) && path.equals("/api/hello");
            boolean localOrigin = origin == null || origin.startsWith("http://127.0.0.1:") || origin.startsWith("http://localhost:");
            if (req[0].equals("OPTIONS")) {
                respond(out, siteHello ? 204 : 403, "text/plain", new byte[0], siteHello ? "Access-Control-Allow-Origin: " + SITE_ORIGIN
                    + "\r\nAccess-Control-Allow-Methods: GET\r\nAccess-Control-Allow-Private-Network: true\r\nAccess-Control-Allow-Local-Network: true\r\n" : "");
                c.close();
                return;
            }
            if (!localHost || !(localOrigin || (siteHello && req[0].equals("GET")))
                    || (req[0].equals("POST") && !ctype.contains("application/json"))) {
                respond(out, 403, "application/json", "{\"error\":\"forbidden\"}".getBytes("UTF-8"));
                c.close();
                return;
            }
            if (path.equals("/api/hello")) {
                JSONObject o = new JSONObject();
                o.put("app", "wrenchlight"); o.put("version", VERSION); o.put("licensed", licence.licensed());
                respond(out, 200, "application/json", o.toString().getBytes("UTF-8"),
                    siteHello ? "Access-Control-Allow-Origin: " + SITE_ORIGIN + "\r\nVary: Origin\r\n" : "");
                c.close();
                return;
            }
            if (path.equals("/") || path.equals("/index.html")) {
                InputStream a = assets.open("index.html");
                respond(out, 200, "text/html; charset=utf-8", readAll(a));
                a.close();
            } else {
                int[] code = {200};
                Object res;
                try {
                    JSONObject b = len > 0 ? new JSONObject(new String(body, "UTF-8")) : new JSONObject();
                    res = route(req[0], path, qs, b, code);
                } catch (Exception e) {
                    code[0] = e instanceof Link.GuardException ? 403 : e instanceof Link.LinkTimeout ? 504
                        : e instanceof Licence.LicenceException ? 400
                        : e instanceof Diag.DiagException ? 422 : 502;
                    String msg = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
                    addLog("error", e.getClass().getSimpleName() + ": " + msg);
                    JSONObject err = new JSONObject();
                    err.put("error", msg);
                    res = err;
                }
                respond(out, code[0], "application/json", res.toString().getBytes("UTF-8"));
            }
            c.close();
        } catch (Exception e) {
            try { c.close(); } catch (IOException ignored) {}
        }
    }

    private static JSONObject obj(String k, Object v) throws JSONException { JSONObject o = new JSONObject(); o.put(k, v); return o; }

    private void connectLink(String mode, String host, int port) throws Exception {
        disconnect();
        Link l;
        if (mode.equals("simulator")) l = new SimLink(logger);
        else if (mode.equals("bmw-fast")) l = new BmwFastLink(host, port, logger);
        else if (mode.equals("elm327")) l = new ElmLink(host, port, logger);
        else throw new IOException("unknown mode " + mode);
        link = l; diag = new Diag(l, loadNotes());
        addLog("info", "Connected: " + mode + (mode.equals("simulator") ? "" : " " + host + ":" + port));
    }

    static final String NO_WIFI = "Can't find the adapter. Check that this device is joined to the THOR's WiFi network, "
        + "and that the adapter is plugged in (its light should be on). If Android says the network has no internet, choose to stay connected.";
    static final String UNKNOWN_ADAPTER = "Something on this network answered, but not like the THOR adapter. Check that this device is on "
        + "the THOR's WiFi (not your home WiFi) and the ignition is on, then try again. If it still fails, send the report file to Claude: ";
    static final String NO_CAR = "The adapter is working, but the car didn't answer. Turn the ignition on (the engine can stay off), "
        + "wait a few seconds, then press Connect again.";

    /** One-button connect with a plain-English checklist, same as wrenchlight/guide.py. */
    public JSONObject autoConnect() throws Exception {
        String[] labels = {"Find the THOR adapter on WiFi", "Adapter answers", "Car answers"};
        JSONArray steps = new JSONArray();
        for (String l : labels) { JSONObject st = new JSONObject(); st.put("label", l); st.put("state", "todo"); steps.put(st); }
        JSONObject res = new JSONObject();
        res.put("ok", false); res.put("steps", steps);
        File sf = new File(dataDir, "settings.json");
        JSONObject chosen = null;
        try {
            JSONObject saved = new JSONObject(new String(Licence.readAll(new java.io.FileInputStream(sf)), "UTF-8"));
            Net.open(saved.getString("host"), saved.getInt("port"), 800).close();
            chosen = saved;
        } catch (Exception ignored) { chosen = null; }
        if (chosen == null) {
            JSONObject r = Probe.run(null, null, new File(dataDir, "reports"), logger);
            if (r.getJSONArray("found").length() == 0) { fail(steps, 0, NO_WIFI); return res; }
            steps.getJSONObject(0).put("state", "done");
            if (r.isNull("best")) { fail(steps, 1, UNKNOWN_ADAPTER + r.optString("report")); return res; }
            JSONObject best = r.getJSONObject("best");
            chosen = new JSONObject();
            chosen.put("mode", best.getString("kind")); chosen.put("host", best.getString("host")); chosen.put("port", best.getInt("port"));
        }
        steps.getJSONObject(0).put("state", "done");
        try { connectLink(chosen.getString("mode"), chosen.getString("host"), chosen.getInt("port")); }
        catch (Exception e) { fail(steps, 1, "Couldn't open the adapter (" + e.getMessage() + "). Unplug it for a few seconds, plug it back in, and try again."); return res; }
        steps.getJSONObject(1).put("state", "done");
        steps.getJSONObject(1).put("msg", (chosen.getString("mode").equals("bmw-fast") ? "BMW direct" : "ELM327 style") + " at " + chosen.getString("host") + ":" + chosen.getInt("port"));
        JSONObject ident = null;
        try { ident = diag.identify(0x12, 1500); } catch (Exception ignored) {}
        if (ident == null) { disconnect(); fail(steps, 2, NO_CAR); return res; }
        steps.getJSONObject(2).put("state", "done");
        steps.getJSONObject(2).put("msg", "Engine computer (DME) answered");
        java.io.FileOutputStream o = new java.io.FileOutputStream(sf);
        try { o.write(chosen.toString().getBytes("UTF-8")); } finally { o.close(); }
        res.put("ok", true); res.put("settings", chosen);
        return res;
    }

    private static void fail(JSONArray steps, int i, String msg) throws JSONException {
        steps.getJSONObject(i).put("state", "fail"); steps.getJSONObject(i).put("msg", msg);
    }

    private Object route(String method, String path, Map<String, String> q, JSONObject b, int[] code) throws Exception {
        if (path.equals("/api/licence")) return licence.status();
        if (path.equals("/api/licence/activate") && method.equals("POST")) return licence.activate(b.optString("key"), deviceName);
        if (path.equals("/api/licence/deactivate") && method.equals("POST")) { disconnect(); licence.deactivate(); return licence.status(); }
        if (!licence.licensed()) {
            code[0] = 402;
            return obj("error", "Wrenchlight needs a licence key. Open the Licence screen to enter one.");
        }
        if (method.equals("GET")) {
            if (path.equals("/api/status")) return status();
            if (path.equals("/api/log")) return logAfter(q.containsKey("after") ? Integer.parseInt(q.get("after")) : 0);
            if (path.equals("/api/faults")) return obj("faults", needDiag().readFaults(Integer.parseInt(q.get("addr"), 16)));
            if (path.equals("/api/obd-faults")) return obj("faults", needDiag().obdFaults());
            if (path.equals("/api/live")) return obj("values", needDiag().live("1".equals(q.get("all"))));
            if (path.equals("/api/misfires")) return needDiag().misfires();
            if (path.equals("/api/scan-progress")) { JSONObject o = obj("done", scanDone); o.put("total", scanTotal); return o; }
        } else {
            if (path.equals("/api/connect")) {
                connectLink(b.optString("mode", "simulator"), b.optString("host", ""), b.optInt("port", 0));
                return status();
            }
            if (path.equals("/api/autoconnect")) { JSONObject r = autoConnect(); r.put("status", status()); return r; }
            if (path.equals("/api/disconnect")) { disconnect(); return status(); }
            if (path.equals("/api/scan")) {
                scanDone = 0; scanTotal = 0;
                return obj("modules", needDiag().scan(b.optBoolean("full", false), new Diag.Progress() {
                    public void update(int d, int t) { scanDone = d; scanTotal = t; }
                }));
            }
            if (path.equals("/api/clear")) {
                if (!"CLEAR".equals(b.optString("confirm"))) { code[0] = 400; return obj("error", "Clearing needs confirmation"); }
                int a = Integer.parseInt(b.getString("addr"), 16);
                addLog("info", String.format("User confirmed clearing faults in module %02X", a));
                needDiag().clearFaults(a);
                return obj("ok", true);
            }
            if (path.equals("/api/probe")) {
                List<String> hosts = new ArrayList<String>();
                for (String h : b.optString("hosts", "").split(",")) if (h.trim().length() > 0) hosts.add(h.trim());
                return Probe.run(hosts, null, new File(dataDir, "reports"), logger);
            }
        }
        code[0] = 404;
        return obj("error", "not found");
    }
}
