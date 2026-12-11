package app.wrenchlight.core;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.Date;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Saved fault scans and the user's notes on codes; same files and rules as wrenchlight/reports.py. */
public final class Reports {
    public static class ReportException extends IOException {
        ReportException(String m) { super(m); }
    }

    static final Pattern ID = Pattern.compile("^scan-\\d{8}-\\d{6}(-\\d+)?$");
    static final Pattern NOTE_KEY = Pattern.compile("^(?:[0-9A-F]{2}:)?(?:[0-9A-F]{4}|[PCBU][0-3][0-9A-F]{3})$");
    static final int MAX_BYTES = 2000000;

    private final File dir, notesFile;
    private final String version;

    public Reports(File dataDir, String version) {
        this.dir = new File(dataDir, "scans");
        this.notesFile = new File(dataDir, "notes.json");
        this.version = version;
    }

    private File file(String id) throws ReportException {
        if (id == null || !ID.matcher(id).matches()) throw new ReportException("Unknown report");
        return new File(dir, id + ".json");
    }

    private static void write(File f, String text) throws IOException {
        File tmp = new File(f.getPath() + ".tmp");
        FileOutputStream o = new FileOutputStream(tmp);
        try { o.write(text.getBytes("UTF-8")); } finally { o.close(); }
        if (!tmp.renameTo(f)) throw new IOException("Couldn't save " + f.getName());
    }

    private static String read(File f) throws IOException {
        InputStream in = new FileInputStream(f);
        try { return new String(Licence.readAll(in), "UTF-8"); } finally { in.close(); }
    }

    static JSONObject summary(JSONObject r) throws JSONException {
        JSONArray mods = r.optJSONArray("modules");
        int answered = 0, withFaults = 0, faults = 0;
        if (mods != null) for (int i = 0; i < mods.length(); i++) {
            JSONObject m = mods.optJSONObject(i);
            if (m == null) continue;
            if (m.optBoolean("answered", true)) answered++;
            JSONArray f = m.optJSONArray("faults");
            if (f != null && f.length() > 0) { withFaults++; faults += f.length(); }
        }
        JSONObject obd = r.optJSONObject("obd");
        if (obd != null && obd.optJSONArray("faults") != null) faults += obd.optJSONArray("faults").length();
        JSONObject s = new JSONObject();
        s.put("id", r.opt("id")); s.put("created", r.opt("created")); s.put("created_ts", r.opt("created_ts"));
        s.put("modules", answered); s.put("with_faults", withFaults); s.put("faults", faults);
        s.put("connection", r.opt("connection"));
        return s;
    }

    public synchronized JSONObject save(Object report) throws IOException, JSONException {
        if (!(report instanceof JSONObject) || ((JSONObject) report).optJSONArray("modules") == null)
            throw new ReportException("Not a scan report");
        JSONObject r = new JSONObject(report.toString());
        if (r.toString().length() > MAX_BYTES) throw new ReportException("Report too large");
        dir.mkdirs();
        Date now = new Date();
        String base = new SimpleDateFormat("'scan-'yyyyMMdd-HHmmss", Locale.US).format(now), id = base;
        for (int i = 2; new File(dir, id + ".json").exists(); i++) id = base + "-" + i;
        r.put("id", id);
        r.put("created_ts", now.getTime() / 1000);
        r.put("created", new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssZ", Locale.US).format(now));
        r.put("app_version", version);
        write(new File(dir, id + ".json"), r.toString(1));
        return summary(r);
    }

    public JSONObject load(String id) throws IOException, JSONException {
        File f = file(id);
        if (!f.exists()) throw new ReportException("That report isn't on this device any more");
        return new JSONObject(read(f));
    }

    public JSONArray list() {
        List<JSONObject> out = new ArrayList<JSONObject>();
        String[] names = dir.list();
        if (names != null) for (String n : names) {
            if (!n.endsWith(".json") || !ID.matcher(n.substring(0, n.length() - 5)).matches()) continue;
            try { out.add(summary(load(n.substring(0, n.length() - 5)))); } catch (Exception ignored) {}
        }
        Collections.sort(out, new Comparator<JSONObject>() {
            public int compare(JSONObject a, JSONObject b) {
                return Long.compare(b.optLong("created_ts"), a.optLong("created_ts"));
            }
        });
        JSONArray a = new JSONArray();
        for (JSONObject o : out) a.put(o);
        return a;
    }

    public void delete(String id) throws IOException {
        File f = file(id);
        if (f.exists() && !f.delete()) throw new IOException("Couldn't delete the report");
    }

    /** Loads notes.json into the given map (the same map the engine reads descriptions from). */
    public void loadNotes(Map<String, String> into) {
        try {
            if (!notesFile.exists()) return;
            JSONObject o = new JSONObject(read(notesFile));
            for (Iterator<?> it = o.keys(); it.hasNext();) { String k = (String) it.next(); into.put(k, o.optString(k)); }
        } catch (Exception ignored) {}
    }

    public static JSONObject toJson(Map<String, String> notes) throws JSONException {
        JSONObject o = new JSONObject();
        for (Map.Entry<String, String> e : notes.entrySet()) o.put(e.getKey(), e.getValue());
        return o;
    }

    public synchronized JSONObject setNote(Map<String, String> notes, String key, String text) throws IOException, JSONException {
        key = key == null ? "" : key.trim().toUpperCase(Locale.US);
        if (!NOTE_KEY.matcher(key).matches()) throw new ReportException("Not a fault code");
        text = text == null ? "" : text.trim();
        if (text.length() > 2000) text = text.substring(0, 2000);
        if (text.length() > 0) notes.put(key, text); else notes.remove(key);
        notesFile.getParentFile().mkdirs();
        JSONObject o = toJson(notes);
        write(notesFile, o.toString(1));
        return o;
    }
}
