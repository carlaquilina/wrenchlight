package app.wrenchlight.core;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Works out how the adapter talks, using only identify requests. Same steps as the Mac version. */
public final class Probe {
    public static final String[] HOSTS = {"192.168.4.1", "192.168.0.10", "192.168.16.254"};
    public static final int[] PORTS = {35000, 23, 6801, 8080, 3000, 80, 1234, 2000, 5000, 6000, 8888, 9000, 10000};

    private Probe() {}

    private static byte[] readFor(Socket s, long ms) {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        long end = System.currentTimeMillis() + ms;
        byte[] b = new byte[4096];
        try {
            InputStream in = s.getInputStream();
            while (System.currentTimeMillis() < end) {
                s.setSoTimeout((int) Math.max(50, end - System.currentTimeMillis()));
                int n;
                try { n = in.read(b); } catch (SocketTimeoutException e) { break; }
                if (n < 0) break;
                o.write(b, 0, n);
            }
        } catch (IOException ignored) {}
        return o.toByteArray();
    }

    private static Socket open(String h, int p, int t) {
        try { return Net.open(h, p, t); } catch (IOException e) { return null; }
    }

    private static String repr(byte[] b) {
        StringBuilder s = new StringBuilder("'");
        for (byte x : b) { int c = x & 0xFF; if (c >= 32 && c < 127) s.append((char) c); else s.append(String.format("\\x%02x", c)); }
        return s.append("'").toString();
    }

    public static JSONObject run(List<String> hosts, int[] ports, File reportDir, Link.Log log) throws JSONException {
        if (hosts == null || hosts.isEmpty()) { hosts = new ArrayList<String>(); for (String h : HOSTS) hosts.add(h); }
        if (ports == null) ports = PORTS;
        List<String> lines = new ArrayList<String>();
        lines.add("Wrenchlight adapter probe  " + new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(new Date()));
        JSONArray found = new JSONArray();
        JSONObject best = null;
        // Find open ports in parallel first, so a wrong WiFi fails in about a second, not half a minute.
        final java.util.Set<String> openSet = java.util.Collections.synchronizedSet(new java.util.HashSet<String>());
        java.util.concurrent.ExecutorService ex = java.util.concurrent.Executors.newFixedThreadPool(32);
        for (final String host : hosts) for (final int port : ports) ex.submit(new Runnable() { public void run() {
            Socket t = open(host, port, 800);
            if (t != null) { openSet.add(host + ":" + port); try { t.close(); } catch (IOException ignored) {} }
        }});
        ex.shutdown();
        try { ex.awaitTermination(10, java.util.concurrent.TimeUnit.SECONDS); } catch (InterruptedException ignored) {}
        for (String host : hosts) for (int port : ports) {
            if (!openSet.contains(host + ":" + port)) continue;
            Socket s = open(host, port, 800);
            if (s == null) continue;
            note(lines, log, "OPEN " + host + ":" + port);
            JSONObject r = new JSONObject();
            r.put("host", host); r.put("port", port); r.put("kind", "unknown");
            note(lines, log, "  greeting: " + repr(readFor(s, 600)));
            byte[] reply = new byte[0];
            try { s.getOutputStream().write("ATI\r".getBytes("US-ASCII")); reply = readFor(s, 1200); }
            catch (IOException e) { note(lines, log, "  ATI send failed: " + e.getMessage()); }
            note(lines, log, "  ATI reply: " + repr(reply));
            try { s.close(); } catch (IOException ignored) {}
            String rs = new String(reply).trim();
            if (rs.toUpperCase().contains("ELM") || rs.endsWith(">")) {
                r.put("kind", "elm327"); r.put("detail", rs); found.put(r);
                if (best == null) best = r;
                continue;
            }
            s = open(host, port, 800);
            if (s == null) { found.put(r); continue; }
            byte[] req = Telegram.encode(0x12, Hex.bytes(0x1A, 0x80));
            note(lines, log, "  BMW-FAST ident to DME: " + Hex.of(req));
            byte[] raw = new byte[0];
            try { s.getOutputStream().write(req); raw = readFor(s, 2000); }
            catch (IOException e) { note(lines, log, "  send failed: " + e.getMessage()); }
            try { s.close(); } catch (IOException ignored) {}
            note(lines, log, "  raw reply: " + (raw.length > 0 ? Hex.of(raw) : "(nothing)"));
            List<Telegram> tels = new Telegram.Decoder().feed(raw, raw.length);
            boolean ok = false;
            for (Telegram t : tels) {
                note(lines, log, String.format("  telegram from %02X to %02X: %s", t.source, t.target, Hex.of(t.data)));
                if (t.source == 0x12 && t.target == Telegram.TESTER) ok = true;
            }
            r.put("kind", ok ? "bmw-fast" : tels.isEmpty() ? "unknown" : "bmw-fast?");
            found.put(r);
            if (ok && best == null) best = r;
        }
        if (found.length() == 0) note(lines, log, "No open ports found. Is this device joined to the adapter's WiFi, and the ignition on?");
        else if (best != null) note(lines, log, "RESULT: use mode " + best.getString("kind") + " at " + best.getString("host") + ":" + best.getInt("port"));
        else note(lines, log, "RESULT: ports open but protocol not recognised. Please send this report.");

        String path = "";
        try {
            reportDir.mkdirs();
            File f = new File(reportDir, "probe-" + new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(new Date()) + ".txt");
            FileOutputStream o = new FileOutputStream(f);
            for (String l : lines) o.write((l + "\n").getBytes("UTF-8"));
            o.close();
            path = f.getAbsolutePath();
        } catch (IOException e) {
            path = "(could not save: " + e.getMessage() + ")";
        }
        JSONObject res = new JSONObject();
        res.put("found", found); res.put("best", best == null ? JSONObject.NULL : best);
        res.put("report", path); res.put("lines", new JSONArray(lines));
        return res;
    }

    private static void note(List<String> lines, Link.Log log, String s) { lines.add(s); log.add("probe", s); }
}
