package app.wrenchlight;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.util.Base64;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.KeyFactory;
import java.security.MessageDigest;
import java.security.PublicKey;
import java.security.Signature;
import java.security.spec.X509EncodedKeySpec;
import org.json.JSONObject;

/**
 * Checks the website for a newer signed build. Android never lets an app install itself
 * silently, so when one is downloaded and verified it asks once: "Install now?". Android's own
 * installer then shows its confirmation, and only accepts a build signed with our key.
 */
final class Updater {
    static final String MANIFEST = "https://wrenchlight.tekwagon.com/updates/latest.json";
    // licensing/update-public.pem
    private static final String PUBLIC_KEY = "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAsRAiGDkhbuBleaYzQzU1l8WeqUZJcblaWvvHBCy42+IzIApWZAyzmMGzmA4t5Hlj2JKixZAQbLJ7oH6BEFFbMGwsbpqwe+06wqWAKm2pt//RkX4ru4j5k0LQQoYQbjg/Ply4Yg0cx3p97cBJdxNAvkrHaLIFeZYlSpkAXtjNsVSwvR1BMsFWhQVN+HwznENplrfRBSABesrTD4gqm5VCHkyYkp0bCvyFbru0/XXNXQ1uMuYYRMDftFXA3WLlw2l1picit4fd8vcdt3GoeBEcFafzseO+HXkNnkodJyrhFz4Miuqu1ZfuW/qItbdQBOx7BGe9JN84NW/Xzt5DxBl9TQIDAQAB";

    interface Busy { boolean busy(); }

    static void checkInBackground(final Activity a, final Busy busy) {
        Thread t = new Thread(new Runnable() { public void run() {
            try {
                final String version = check(a);
                if (version == null) return;
                a.runOnUiThread(new Runnable() { public void run() { offer(a, version, busy); } });
            } catch (Throwable e) {
                android.util.Log.i("Wrenchlight", "update check: " + e);
            }
        }});
        t.setDaemon(true);
        t.start();
    }

    /** Downloads and verifies a newer build; returns its version, or null when up to date. */
    static String check(Activity a) throws Exception {
        byte[] body = get(MANIFEST, 10000);
        byte[] sig = Base64.decode(new String(get(MANIFEST + ".sig", 10000), "UTF-8").trim(), Base64.DEFAULT);
        PublicKey key = KeyFactory.getInstance("RSA").generatePublic(new X509EncodedKeySpec(Base64.decode(PUBLIC_KEY, Base64.DEFAULT)));
        Signature v = Signature.getInstance("SHA256withRSA");
        v.initVerify(key);
        v.update(body);
        if (!v.verify(sig)) throw new SecurityException("update manifest signature is wrong");
        JSONObject m = new JSONObject(new String(body, "UTF-8"));
        String version = m.getString("version");
        String current = a.getPackageManager().getPackageInfo(a.getPackageName(), 0).versionName;
        if (!newer(version, current)) return null;
        JSONObject apk = m.getJSONObject("android");
        File f = ApkProvider.file(a);
        if (f.exists()) {  // already downloaded on an earlier check: don't fetch it again
            PackageInfo have = a.getPackageManager().getPackageArchiveInfo(f.getPath(), 0);
            if (have != null && version.equals(have.versionName) && apk.getString("sha256").equalsIgnoreCase(sha256(f))) return version;
        }
        download(apk.getString("url"), f, apk.getString("sha256"));
        PackageInfo info = a.getPackageManager().getPackageArchiveInfo(f.getPath(), 0);
        if (info == null || !a.getPackageName().equals(info.packageName) || !version.equals(info.versionName)) {
            f.delete();
            throw new SecurityException("downloaded file isn't the announced Wrenchlight build");
        }
        return version;
    }

    private static volatile String declined, showing;

    static void offer(final Activity a, final String version, final Busy busy) {
        if (a.isFinishing()) return;
        if (busy.busy()) return;  // never interrupt a diagnosis; the next check asks again
        if (version.equals(declined) || version.equals(showing)) return;  // "Later" waits until the next start
        showing = version;
        AlertDialog d = new AlertDialog.Builder(a)
            .setTitle("Update Wrenchlight")
            .setMessage("Version " + version + " is ready. Install it now? Wrenchlight will restart.")
            .setPositiveButton("Install", new DialogInterface.OnClickListener() {
                public void onClick(DialogInterface d, int w) { install(a); } })
            .setNegativeButton("Later", new DialogInterface.OnClickListener() {
                public void onClick(DialogInterface d, int w) { declined = version; } })
            .create();
        d.setOnDismissListener(new DialogInterface.OnDismissListener() {
            public void onDismiss(DialogInterface x) { showing = null; } });
        d.show();
    }

    static void install(Activity a) {
        Intent i = new Intent(Intent.ACTION_INSTALL_PACKAGE);
        i.setData(ApkProvider.URI);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        a.startActivity(i);
    }

    static boolean newer(String a, String b) {
        String[] x = a.split("\\."), y = b.split("\\.");
        for (int i = 0; i < Math.max(x.length, y.length); i++) {
            int l = i < x.length ? num(x[i]) : 0, r = i < y.length ? num(y[i]) : 0;
            if (l != r) return l > r;
        }
        return false;
    }

    private static int num(String s) { try { return Integer.parseInt(s.replaceAll("[^0-9].*", "")); } catch (Exception e) { return 0; } }

    private static HttpURLConnection open(String url, int timeout) throws Exception {
        if (!url.startsWith("https://")) throw new SecurityException("updates only over https");
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(timeout);
        c.setReadTimeout(timeout * 3);
        if (c.getResponseCode() != 200) throw new java.io.IOException("HTTP " + c.getResponseCode() + " for " + url);
        return c;
    }

    private static byte[] get(String url, int timeout) throws Exception {
        HttpURLConnection c = open(url, timeout);
        try (InputStream in = c.getInputStream()) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            for (int n; (n = in.read(buf)) > 0;) out.write(buf, 0, n);
            return out.toByteArray();
        } finally { c.disconnect(); }
    }

    private static void download(String url, File f, String sha256) throws Exception {
        HttpURLConnection c = open(url, 15000);
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(f)) {
            byte[] buf = new byte[65536];
            for (int n; (n = in.read(buf)) > 0;) { out.write(buf, 0, n); md.update(buf, 0, n); }
        } finally { c.disconnect(); }
        StringBuilder hex = new StringBuilder();
        for (byte b : md.digest()) hex.append(String.format("%02x", b));
        if (!hex.toString().equalsIgnoreCase(sha256)) { f.delete(); throw new SecurityException("download checksum mismatch"); }
    }

    private static String sha256(File f) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        try (InputStream in = new java.io.FileInputStream(f)) {
            byte[] buf = new byte[65536];
            for (int n; (n = in.read(buf)) > 0;) md.update(buf, 0, n);
        }
        StringBuilder hex = new StringBuilder();
        for (byte b : md.digest()) hex.append(String.format("%02x", b));
        return hex.toString();
    }
}
