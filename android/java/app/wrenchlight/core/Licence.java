package app.wrenchlight.core;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigInteger;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.KeyFactory;
import java.security.MessageDigest;
import java.security.PublicKey;
import java.security.Signature;
import java.security.spec.RSAPublicKeySpec;
import org.json.JSONObject;

/**
 * Licence keys, same scheme as the Mac version (wrenchlight/licence.py): the key is activated once online
 * through the Wrenchlight site, which returns a pass signed with the seller's private key. The pass is checked
 * offline here, so the app works on the adapter's WiFi. A fresh pass is fetched when the old one is over a week old.
 */
public final class Licence {
    public static String baseUrl = "https://wrenchlight.tekwagon.com";
    public static String buyUrl = "https://buy.polar.sh/polar_cl_JcQhNTosU0MEFBA8BPvrAFzjnFg9h2DcmGzat4MRNe4";
    static final long REFRESH_AFTER = 7L * 86400;
    static final BigInteger PUB_N = new BigInteger("ac9e9e67d5b5e05d5cbcd01aaa63165bf5ce28a1c7e675d83b1db71ffbef2d5ce9b86efedb4d8d5df9deaba61f55c785f39842170bc9514ed6caf81af4336f13f1155887acb18d1266a3a9c379491dfc7f3b42c3095e91e9ebf93b5caa1c4da9bb639c2d724cc33584b94bf4338b164e5b1e94ab85176add25abf18fbaf8e2de05f663cb2bc95e1a8dc6ca2fdd4498af17840969f9143dad2bd3422a412b8ea0042730391c68f0a3bb09f974e4fc797ba137eb436862aaf466238da44609a25ef79afa1ec68ce2c6e9575a77e24516a5306027ff8e72322f2f34619ca4d587ff5d4400b030aed541b571a6286f54a35d8dec6c6dc56e9eb39854a085dcf53d9f", 16);
    static final BigInteger PUB_E = BigInteger.valueOf(65537);

    public static final class LicenceException extends Exception {
        public final boolean revoked;
        LicenceException(String m) { this(m, false); }
        LicenceException(String m, boolean revoked) { super(m); this.revoked = revoked; }
    }

    private final File file;
    private final String device;
    private final PublicKey pub;
    private JSONObject data;

    public Licence(File file, String device) { this(file, device, PUB_N); }

    public Licence(File file, String device, BigInteger modulus) {
        this.file = file;
        this.device = device;
        try {
            pub = KeyFactory.getInstance("RSA").generatePublic(new RSAPublicKeySpec(modulus, PUB_E));
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
        try { data = new JSONObject(new String(readAll(new FileInputStream(file)), "UTF-8")); }
        catch (Exception e) { data = new JSONObject(); }
    }

    public String device() { return device; }

    /** Turns any stable per-device string (such as ANDROID_ID) into the 32-hex-digit id the site expects. */
    public static String deviceId(String raw) { return sha256Hex("wrenchlight:" + raw).substring(0, 32); }

    public static String sha256Hex(String s) {
        try {
            byte[] h = MessageDigest.getInstance("SHA-256").digest(s.getBytes("UTF-8"));
            StringBuilder b = new StringBuilder();
            for (byte x : h) b.append(String.format("%02x", x & 0xFF));
            return b.toString();
        } catch (Exception e) { throw new IllegalStateException(e); }
    }

    static byte[] b64d(String s) {
        String a = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        int buf = 0, bits = 0;
        for (char c : s.toCharArray()) {
            if (c == '+') c = '-'; else if (c == '/') c = '_'; else if (c == '=') break;
            int v = a.indexOf(c);
            if (v < 0) throw new IllegalArgumentException("bad base64");
            buf = (buf << 6) | v; bits += 6;
            if (bits >= 8) { bits -= 8; o.write((buf >> bits) & 0xFF); }
        }
        return o.toByteArray();
    }

    /** Returns the payload if the pass is genuine, for this device and key, and not expired. */
    public JSONObject checkPass(String token, String key, long nowSec) throws LicenceException {
        String head, sig;
        JSONObject p;
        try {
            int dot = token.indexOf('.');
            head = token.substring(0, dot); sig = token.substring(dot + 1);
            p = new JSONObject(new String(b64d(head), "UTF-8"));
        } catch (Exception e) { throw new LicenceException("The saved licence is damaged. Activate again."); }
        boolean ok;
        try {
            Signature v = Signature.getInstance("SHA256withRSA");
            v.initVerify(pub);
            v.update(head.getBytes("UTF-8"));
            ok = v.verify(b64d(sig));
        } catch (Exception e) { ok = false; }
        if (!ok) throw new LicenceException("The saved licence isn't genuine. Activate again.");
        if (!device.equals(p.optString("d"))) throw new LicenceException("This licence was activated on another device.");
        if (!sha256Hex(key.trim()).substring(0, 32).equals(p.optString("k"))) throw new LicenceException("The saved licence doesn't match the key.");
        if (nowSec > p.optLong("exp", 0)) throw new LicenceException("The licence needs a quick online check. Connect to the internet and open Wrenchlight.");
        return p;
    }

    public synchronized JSONObject status() {
        JSONObject o = new JSONObject();
        try {
            o.put("buy_url", buyUrl);
            if (data.optString("pass").length() == 0) {
                o.put("licensed", false); o.put("reason", "No licence key entered yet.");
                return o;
            }
            try {
                JSONObject p = checkPass(data.getString("pass"), data.optString("key"), now());
                String k = data.optString("key");
                o.put("licensed", true); o.put("email", p.optString("e")); o.put("expires", p.optLong("exp"));
                o.put("key_hint", "…" + k.substring(Math.max(0, k.length() - 4)));
            } catch (LicenceException e) {
                o.put("licensed", false); o.put("reason", e.getMessage());
            }
        } catch (Exception ignored) { /* JSON put on known keys cannot fail */ }
        return o;
    }

    public boolean licensed() { return status().optBoolean("licensed"); }

    public synchronized JSONObject activate(String key, String name) throws Exception {
        key = key.trim();
        JSONObject b = new JSONObject();
        b.put("key", key); b.put("device", device); b.put("name", name);
        JSONObject r = post("/api/activate", b, 12000);
        checkPass(r.getString("pass"), key, now());
        JSONObject d = new JSONObject();
        d.put("key", key); d.put("instance", r.getString("instance")); d.put("pass", r.getString("pass"));
        data = d; save();
        return status();
    }

    /** Best effort, silent when offline. */
    public synchronized void refresh(boolean force) {
        String pass = data.optString("pass");
        if (pass.length() == 0) return;
        long iat = 0;
        try { iat = new JSONObject(new String(b64d(pass.substring(0, pass.indexOf('.'))), "UTF-8")).optLong("iat"); }
        catch (Exception ignored) { /* treat as old */ }
        if (!force && now() - iat < REFRESH_AFTER) return;
        try {
            JSONObject b = new JSONObject();
            b.put("key", data.optString("key")); b.put("device", device); b.put("instance", data.optString("instance"));
            JSONObject r = post("/api/refresh", b, 6000);
            checkPass(r.getString("pass"), data.optString("key"), now());
            data.put("pass", r.getString("pass")); save();
        } catch (LicenceException e) {
            if (e.revoked) { data.remove("pass"); try { save(); } catch (IOException ignored) {} }
        } catch (Exception ignored) { /* offline */ }
    }

    public synchronized void deactivate() throws Exception {
        if (data.optString("key").length() > 0 && data.optString("instance").length() > 0) {
            JSONObject b = new JSONObject();
            b.put("key", data.optString("key")); b.put("instance", data.optString("instance"));
            post("/api/deactivate", b, 12000);
        }
        data = new JSONObject(); save();
    }

    /** For tests: install a pass directly. */
    public synchronized void setForTest(String key, String instance, String pass) throws Exception {
        data = new JSONObject(); data.put("key", key); data.put("instance", instance); data.put("pass", pass);
    }

    private static long now() { return System.currentTimeMillis() / 1000; }

    private void save() throws IOException {
        File dir = file.getParentFile();
        if (dir != null) dir.mkdirs();
        OutputStream o = new FileOutputStream(file);
        try { o.write(data.toString().getBytes("UTF-8")); } finally { o.close(); }
    }

    private static JSONObject post(String path, JSONObject body, int timeout) throws Exception {
        HttpURLConnection c;
        int code;
        byte[] reply;
        try {
            c = (HttpURLConnection) new URL(baseUrl + path).openConnection();
            c.setConnectTimeout(timeout); c.setReadTimeout(timeout);
            c.setRequestMethod("POST"); c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            OutputStream o = c.getOutputStream();
            o.write(body.toString().getBytes("UTF-8")); o.close();
            code = c.getResponseCode();
            InputStream in = code < 400 ? c.getInputStream() : c.getErrorStream();
            reply = in == null ? new byte[0] : readAll(in);
        } catch (IOException e) {
            throw new LicenceException("Can't reach the licence server. Activation needs internet once; "
                + "connect to a normal WiFi or mobile data and try again.");
        }
        JSONObject j;
        try { j = new JSONObject(new String(reply, "UTF-8")); } catch (Exception e) { j = new JSONObject(); }
        if (code >= 400) throw new LicenceException(j.optString("error", "The licence server said no (HTTP " + code + ")."), j.optBoolean("revoked"));
        return j;
    }

    static byte[] readAll(InputStream in) throws IOException {
        try {
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            byte[] b = new byte[4096];
            int n;
            while ((n = in.read(b)) > 0) o.write(b, 0, n);
            return o.toByteArray();
        } finally { in.close(); }
    }
}
