import app.wrenchlight.core.*;
import java.io.*;
import java.util.*;
import org.json.*;

/** Desktop checks for the Android engine. Args: bmwFastPort elmPort indexHtml httpPort */
public class JvmTest {
    static int fails = 0;
    static void check(boolean c, String what) { System.out.println((c ? "PASS " : "FAIL ") + what); if (!c) fails++; }

    static void flow(String name, Link l, boolean obd) throws Exception {
        Diag d = new Diag(l, new HashMap<String, String>());
        JSONArray mods = d.scan(false, null);
        Set<String> a = new HashSet<String>();
        String dmeIdent = "";
        for (int i = 0; i < mods.length(); i++) { a.add(mods.getJSONObject(i).getString("address"));
            if (mods.getJSONObject(i).getString("address").equals("12")) dmeIdent = mods.getJSONObject(i).getString("ident_text"); }
        check(a.containsAll(Arrays.asList("12", "18", "29", "40")) && a.size() == (name.equals("sim") ? 7 : 9), name + " scan finds every simulated module " + a);
        check(dmeIdent.contains("7568412"), name + " DME ident");
        JSONArray f = d.readFaults(0x12);
        check(f.length() == 2 && f.getJSONObject(0).getString("code").equals("2A82"), name + " DME faults " + f);
        d.clearFaults(0x72);
        check(d.readFaults(0x72).length() == 0, name + " clear FRM faults");
        if (obd) {
            JSONArray o = d.obdFaults();
            check(o.length() == 2 && o.getJSONObject(0).getString("code").equals("P0171"), name + " OBD codes " + o);
            JSONArray all = d.live(true).getJSONArray("values");
            boolean hasOil = false, hasCat = false;
            for (int i = 0; i < all.length(); i++) { String k = all.getJSONObject(i).getString("key");
                if (k.equals("oil")) hasOil = true; if (k.equals("cat_b1")) hasCat = true; }
            check(hasOil && !hasCat, name + " live shows only supported values");
            JSONArray mis = d.misfires().getJSONArray("cylinders");
            int cyl5 = -1;
            for (int i = 0; i < mis.length(); i++) if (mis.getJSONObject(i).getInt("cylinder") == 5) cyl5 = mis.getJSONObject(i).getInt("recent");
            check(mis.length() == 8 && cyl5 == 7, name + " misfires per cylinder " + mis);
        }
        JSONObject lr = d.live(false);
        JSONArray live = lr.getJSONArray("values");
        double rpm = -1, volts = -1;
        for (int i = 0; i < live.length(); i++) { JSONObject v = live.getJSONObject(i);
            if (v.getString("key").equals("rpm")) rpm = v.getDouble("value");
            if (v.getString("key").equals("volts")) volts = v.getDouble("value"); }
        check(rpm >= 600 && rpm <= 2600 && volts == (obd ? 13.93 : 13.94) && lr.getString("source").equals(obd ? "obd" : "dme"),
              name + " live (" + lr.getString("source") + ") rpm=" + rpm + " volts=" + volts);
        boolean blocked = false;
        try { l.kwp(0x12, Hex.bytes(0x2E, 0x00), 500, false); } catch (Link.GuardException e) { blocked = true; }
        check(blocked, name + " guard blocks write service");
        blocked = false;
        try { l.kwp(0x12, Hex.bytes(0x14, 0xFF, 0xFF), 500, false); } catch (Link.GuardException e) { blocked = true; }
        check(blocked, name + " guard blocks unconfirmed clear");
        l.close();
    }

    static final String DEV = "0123456789abcdef0123456789abcdef", KEY = "WRENCH-ABCD-1234-EFGH";

    static String b64(byte[] b) {
        String a = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
        StringBuilder o = new StringBuilder();
        int buf = 0, bits = 0;
        for (byte x : b) { buf = (buf << 8) | (x & 0xFF); bits += 8; while (bits >= 6) { bits -= 6; o.append(a.charAt((buf >> bits) & 63)); } }
        if (bits > 0) o.append(a.charAt((buf << (6 - bits)) & 63));
        return o.toString();
    }

    static String signPass(java.security.PrivateKey k, String key, String dev, long ttl) throws Exception {
        long now = System.currentTimeMillis() / 1000;
        JSONObject p = new JSONObject();
        p.put("v", 1); p.put("k", Licence.sha256Hex(key).substring(0, 32)); p.put("d", dev); p.put("i", "act-1");
        p.put("e", "buyer@example.com"); p.put("iat", now); p.put("exp", now + ttl);
        String head = b64(p.toString().getBytes("UTF-8"));
        java.security.Signature s = java.security.Signature.getInstance("SHA256withRSA");
        s.initSign(k); s.update(head.getBytes("UTF-8"));
        return head + "." + b64(s.sign());
    }

    static void licenceChecks(File tmp) throws Exception {
        java.security.KeyPairGenerator g = java.security.KeyPairGenerator.getInstance("RSA");
        g.initialize(2048);
        java.security.KeyPair kp = g.generateKeyPair();
        java.math.BigInteger mod = ((java.security.interfaces.RSAPublicKey) kp.getPublic()).getModulus();
        Licence l = new Licence(new File(tmp, "licence-x.json"), DEV, mod);
        long now = System.currentTimeMillis() / 1000;
        String good = signPass(kp.getPrivate(), KEY, DEV, 1000);
        check(l.checkPass(good, KEY, now).optString("i").equals("act-1"), "licence: good pass");
        String[][] bad = { {signPass(kp.getPrivate(), KEY, "f" + DEV.substring(1), 1000), KEY}, {good, "OTHER-KEY-0000"},
            {signPass(kp.getPrivate(), KEY, DEV, -5), KEY}, {"garbage", KEY},
            {good.substring(0, 5) + (good.charAt(5) == 'A' ? 'B' : 'A') + good.substring(6), KEY} };
        int rejected = 0;
        for (String[] b : bad) { try { l.checkPass(b[0], b[1], now); } catch (Licence.LicenceException e) { rejected++; } }
        check(rejected == bad.length, "licence: rejects bad passes");
        check(!new Licence(new File(tmp, "licence-x.json"), DEV).licensed(), "licence: unlicensed by default");
    }

    static int httpCode(int port, String path) throws Exception {
        java.net.HttpURLConnection c = (java.net.HttpURLConnection) new java.net.URL("http://127.0.0.1:" + port + path).openConnection();
        return c.getResponseCode();
    }

    static java.net.HttpURLConnection conn(int port, String path, String cookie) throws Exception {
        java.net.HttpURLConnection h = (java.net.HttpURLConnection) new java.net.URL("http://127.0.0.1:" + port + path).openConnection();
        h.setInstanceFollowRedirects(false);
        if (cookie != null) h.setRequestProperty("Cookie", cookie);
        return h;
    }

    static String text(java.net.HttpURLConnection h) throws Exception {
        InputStream in = h.getResponseCode() < 400 ? h.getInputStream() : h.getErrorStream();
        java.io.ByteArrayOutputStream o = new java.io.ByteArrayOutputStream();
        byte[] b = new byte[4096]; int n;
        while ((n = in.read(b)) > 0) o.write(b, 0, n);
        return o.toString("UTF-8");
    }

    static java.net.HttpURLConnection postPin(int port, String pin) throws Exception {
        java.net.HttpURLConnection h = conn(port, "/view/pin", null);
        h.setRequestMethod("POST"); h.setDoOutput(true);
        h.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
        h.getOutputStream().write(("pin=" + pin).getBytes("UTF-8"));
        return h;
    }

    static void shareChecks(ApiServer s, int port) throws Exception {
        java.net.ServerSocket free = new java.net.ServerSocket(0); s.sharePort = free.getLocalPort(); free.close();
        java.net.HttpURLConnection h = conn(port, "/api/share", null);
        h.setRequestMethod("POST"); h.setDoOutput(true); h.setRequestProperty("Content-Type", "application/json");
        h.getOutputStream().write("{\"on\":true}".getBytes("UTF-8"));
        JSONObject st = new JSONObject(text(h));
        String pin = st.getString("pin");
        check(st.getBoolean("on") && pin.matches("\\d{6}"), "sharing turns on with a PIN " + st);
        int vp = s.sharePort;
        check(text(conn(vp, "/api/status", null)).contains("6-digit PIN"), "viewer without PIN sees the PIN page");
        check(text(postPin(vp, pin.equals("000000") ? "111111" : "000000")).contains("PIN isn"), "wrong PIN is refused");
        h = postPin(vp, pin);
        String cookie = h.getHeaderField("Set-Cookie");
        check(h.getResponseCode() == 303 && cookie != null && cookie.contains("HttpOnly"), "right PIN sets a cookie");
        cookie = cookie.split(";")[0];
        h = conn(vp, "/api/status", cookie);
        check(h.getResponseCode() == 200 && text(h).contains("connected"), "viewer with cookie reads status");
        check(conn(vp, "/api/share", cookie).getResponseCode() == 403, "viewer cannot see or switch sharing");
        h = conn(vp, "/api/status", cookie); h.setRequestProperty("Host", "evil.example:" + vp);
        check(h.getResponseCode() == 403, "viewer by name (rebinding) refused");
        check(text(conn(vp, "/api/status", "wl_view=guess")).contains("6-digit PIN"), "made-up cookie gets the PIN page");
        for (int i = 0; i < 5; i++) text(postPin(vp, "999999"));
        check(postPin(vp, pin).getResponseCode() == 200, "five wrong PINs lock it");
        h = conn(port, "/api/share", null);
        h.setRequestMethod("POST"); h.setDoOutput(true); h.setRequestProperty("Content-Type", "application/json");
        h.getOutputStream().write("{\"on\":false}".getBytes("UTF-8"));
        check(!new JSONObject(text(h)).getBoolean("on"), "sharing turns off");
        boolean closed = false;
        for (int i = 0; i < 20 && !closed; i++) {  // the OS can take a moment to release the port
            try { java.net.Socket so = new java.net.Socket(); so.connect(new java.net.InetSocketAddress("127.0.0.1", vp), 500); so.close(); Thread.sleep(100); }
            catch (java.io.IOException e) { closed = true; }
        }
        check(closed, "viewer port closed after turning off");
    }

    static void reportChecks(File tmp) throws Exception {
        File d = new File(tmp, "reports-test");
        if (d.exists()) for (File f : new File(d, "scans").listFiles() == null ? new File[0] : new File(d, "scans").listFiles()) f.delete();
        d.mkdirs();
        Reports rp = new Reports(d, "9.9");
        JSONObject rep = new JSONObject("{\"modules\":[{\"address\":\"12\",\"short\":\"DME\",\"faults\":[{\"code\":\"2A82\"}]},{\"address\":\"60\",\"faults\":[]}],\"obd\":{\"faults\":[{\"code\":\"P0171\"}]}}");
        JSONObject s1 = rp.save(rep);
        check(s1.getInt("faults") == 2 && s1.getInt("with_faults") == 1 && s1.getInt("modules") == 2, "report summary " + s1);
        check(rp.list().length() == 1, "report listed");
        check(rp.load(s1.getString("id")).getString("app_version").equals("9.9"), "report reopens");
        boolean refused = false;
        try { rp.load("../licence"); } catch (Reports.ReportException e) { refused = true; }
        check(refused, "report id must be a scan id");
        java.util.Map<String, String> notes = new java.util.HashMap<String, String>();
        rp.setNote(notes, "12:2a82", "VANOS");
        java.util.Map<String, String> again = new java.util.HashMap<String, String>();
        new Reports(d, "9.9").loadNotes(again);
        check("VANOS".equals(again.get("12:2A82")), "note saved");
        check(Dtc.parseKwp(Hex.bytes(0x58, 1, 0x2A, 0x82, 0x60), again, 0x12).getJSONObject(0).getString("description").equals("VANOS"), "module note used");
        check(Dtc.parseKwp(Hex.bytes(0x58, 1, 0x2A, 0x82, 0x60), again, 0x72).getJSONObject(0).getString("description").equals(""), "note stays with its module");
        rp.delete(s1.getString("id"));
        check(rp.list().length() == 0, "report deleted");
    }

    public static void main(String[] args) throws Exception {
        System.setProperty("sun.net.http.allowRestrictedHeaders", "true");
        int pb = Integer.parseInt(args[0]), pe = Integer.parseInt(args[1]);
        flow("sim", new SimLink(null), true);
        flow("bmw-fast", new BmwFastLink("127.0.0.1", pb, null), false);
        ElmLink e = new ElmLink("127.0.0.1", pe, null);
        check(e.version.contains("ELM327"), "elm version");
        flow("elm", e, true);
        File tmp = new File(System.getProperty("java.io.tmpdir"), "wl-test");
        JSONObject r = Probe.run(Arrays.asList("127.0.0.1"), new int[]{pb}, tmp, new Link.Log() { public void add(String d, String t) {} });
        check(r.getJSONObject("best").getString("kind").equals("bmw-fast"), "probe bmw-fast");
        r = Probe.run(Arrays.asList("127.0.0.1"), new int[]{pe}, tmp, new Link.Log() { public void add(String d, String t) {} });
        check(r.getJSONObject("best").getString("kind").equals("elm327"), "probe elm327");
        final String index = args[2];
        licenceChecks(tmp);
        // the API refuses everything but the licence screen until a valid pass is present
        java.security.KeyPairGenerator g = java.security.KeyPairGenerator.getInstance("RSA");
        g.initialize(2048);
        java.security.KeyPair kp = g.generateKeyPair();
        java.math.BigInteger mod = ((java.security.interfaces.RSAPublicKey) kp.getPublic()).getModulus();
        File lf = new File(tmp, "licence-api.json"); lf.delete();
        Licence lic = new Licence(lf, DEV, mod);
        ApiServer s = new ApiServer(new ApiServer.Assets() { public InputStream open(String n) throws IOException {
            return new FileInputStream(n.equals("pin.html") ? new File(new File(index).getParentFile(), "pin.html").getPath() : index); } }, tmp, lic);
        int port = s.start(Integer.parseInt(args[3]));
        check(httpCode(port, "/api/status") == 402, "unlicensed status is 402");
        check(httpCode(port, "/api/licence") == 200, "licence screen open");
        lic.setForTest(KEY, "act-1", signPass(kp.getPrivate(), KEY, DEV, 1000));
        check(httpCode(port, "/api/status") == 200, "licensed status is 200");
        java.net.HttpURLConnection h = (java.net.HttpURLConnection) new java.net.URL("http://127.0.0.1:" + port + "/api/hello").openConnection();
        h.setRequestProperty("Origin", "https://wrenchlight.tekwagon.com");
        check(h.getResponseCode() == 200 && "https://wrenchlight.tekwagon.com".equals(h.getHeaderField("Access-Control-Allow-Origin")), "website can see the app is running");
        h = (java.net.HttpURLConnection) new java.net.URL("http://127.0.0.1:" + port + "/api/status").openConnection();
        h.setRequestProperty("Origin", "https://evil.example");
        check(h.getResponseCode() == 403, "other websites are refused");
        h = (java.net.HttpURLConnection) new java.net.URL("http://127.0.0.1:" + port + "/api/clear").openConnection();
        h.setRequestMethod("POST"); h.setDoOutput(true); h.setRequestProperty("Content-Type", "text/plain");
        h.getOutputStream().write("{\"addr\":\"12\",\"confirm\":\"CLEAR\"}".getBytes("UTF-8"));
        check(h.getResponseCode() == 403, "plain-text form posts are refused");
        // guided connect: remembered settings pointing at the simulated ELM adapter
        java.io.FileOutputStream so = new java.io.FileOutputStream(new File(tmp, "settings.json"));
        so.write(("{\"mode\":\"elm327\",\"host\":\"127.0.0.1\",\"port\":" + args[1] + "}").getBytes("UTF-8")); so.close();
        JSONObject ac = s.autoConnect();
        check(ac.getBoolean("ok") && ac.getJSONArray("steps").getJSONObject(2).getString("state").equals("done"), "guided connect " + ac);
        shareChecks(s, port);
        reportChecks(tmp);
        System.out.println("HTTP on " + port + " fails=" + fails);
        if (args.length > 4) Thread.sleep(Long.parseLong(args[4]));
        System.exit(fails == 0 ? 0 : 1);
    }
}
