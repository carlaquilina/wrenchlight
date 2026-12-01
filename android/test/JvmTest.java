import app.wrenchlight.core.*;
import java.io.*;
import java.util.*;
import org.json.*;

/** Desktop checks for the Android engine. Args: bmwFastPort elmPort indexHtml httpPort */
public class JvmTest {
    static int fails = 0;
    static void check(boolean c, String what) { System.out.println((c ? "PASS " : "FAIL ") + what); if (!c) fails++; }

    static void flow(String name, Link l) throws Exception {
        Diag d = new Diag(l, new HashMap<String, String>());
        JSONArray mods = d.scan(false, null);
        Set<String> a = new HashSet<String>();
        String dmeIdent = "";
        for (int i = 0; i < mods.length(); i++) { a.add(mods.getJSONObject(i).getString("address"));
            if (mods.getJSONObject(i).getString("address").equals("12")) dmeIdent = mods.getJSONObject(i).getString("ident_text"); }
        check(a.containsAll(Arrays.asList("12", "18", "29", "40")) && a.size() == 7, name + " scan finds 7 modules " + a);
        check(dmeIdent.contains("7568412"), name + " DME ident");
        JSONArray f = d.readFaults(0x12);
        check(f.length() == 2 && f.getJSONObject(0).getString("code").equals("2A82"), name + " DME faults " + f);
        d.clearFaults(0x72);
        check(d.readFaults(0x72).length() == 0, name + " clear FRM faults");
        JSONArray o = d.obdFaults();
        check(o.length() == 2 && o.getJSONObject(0).getString("code").equals("P0171"), name + " OBD codes " + o);
        JSONArray all = d.live(true);
        boolean hasOil = false, hasCat = false;
        for (int i = 0; i < all.length(); i++) { String k = all.getJSONObject(i).getString("key");
            if (k.equals("oil")) hasOil = true; if (k.equals("cat_b1")) hasCat = true; }
        check(hasOil && !hasCat, name + " live shows only supported values");
        JSONArray mis = d.misfires().getJSONArray("cylinders");
        int cyl5 = -1;
        for (int i = 0; i < mis.length(); i++) if (mis.getJSONObject(i).getInt("cylinder") == 5) cyl5 = mis.getJSONObject(i).getInt("recent");
        check(mis.length() == 8 && cyl5 == 7, name + " misfires per cylinder " + mis);
        JSONArray live = d.live(false);
        double rpm = -1, volts = -1;
        for (int i = 0; i < live.length(); i++) { JSONObject v = live.getJSONObject(i);
            if (v.getString("key").equals("rpm")) rpm = v.getDouble("value");
            if (v.getString("key").equals("volts")) volts = v.getDouble("value"); }
        check(rpm >= 600 && rpm <= 2600 && volts == 13.93, name + " live rpm=" + rpm + " volts=" + volts);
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

    public static void main(String[] args) throws Exception {
        System.setProperty("sun.net.http.allowRestrictedHeaders", "true");
        int pb = Integer.parseInt(args[0]), pe = Integer.parseInt(args[1]);
        flow("sim", new SimLink(null));
        flow("bmw-fast", new BmwFastLink("127.0.0.1", pb, null));
        ElmLink e = new ElmLink("127.0.0.1", pe, null);
        check(e.version.contains("ELM327"), "elm version");
        flow("elm", e);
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
        ApiServer s = new ApiServer(new ApiServer.Assets() { public InputStream open(String n) throws IOException { return new FileInputStream(index); } }, tmp, lic);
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
        System.out.println("HTTP on " + port + " fails=" + fails);
        if (args.length > 4) Thread.sleep(Long.parseLong(args[4]));
        System.exit(fails == 0 ? 0 : 1);
    }
}
