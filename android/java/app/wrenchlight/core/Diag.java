package app.wrenchlight.core;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

public final class Diag {
    public interface Progress { void update(int done, int total); }

    public static class DiagException extends IOException {
        DiagException(String m) { super(m); }
    }

    private final Link link;
    private final Map<String, String> notes;

    public Diag(Link link, Map<String, String> notes) { this.link = link; this.notes = notes; }

    private static String nrc(int c) {
        switch (c) {
            case 0x10: return "general reject";
            case 0x11: return "service not supported";
            case 0x12: return "sub-function not supported";
            case 0x21: return "busy, repeat request";
            case 0x22: return "conditions not correct";
            case 0x31: return "request out of range";
            case 0x33: return "security access denied";
            default: return "unknown";
        }
    }

    private static byte[] check(byte[] r, int sid) throws DiagException {
        if (r.length > 0 && (r[0] & 0xFF) == 0x7F) {
            int c = r.length > 2 ? r[2] & 0xFF : 0;
            throw new DiagException(String.format("Module refused 0x%02X: %s (NRC %02X)", sid, nrc(c), c));
        }
        if (r.length == 0 || (r[0] & 0xFF) != sid + 0x40) throw new DiagException("Unexpected answer: " + Hex.of(r));
        return r;
    }

    public JSONObject identify(int a, long timeoutMs) throws IOException, JSONException {
        byte[] r;
        try {
            r = link.kwp(a, Hex.bytes(0x1A, 0x80), timeoutMs, false);
        } catch (Link.LinkTimeout e) {
            return null;
        }
        String[] m = Modules.E70.get(a);
        JSONObject o = new JSONObject();
        o.put("address", String.format("%02X", a));
        o.put("short", m != null ? m[0] : "?");
        o.put("name", m != null ? m[1] : "Unknown module");
        o.put("known", m != null);
        if (r.length > 0 && (r[0] & 0xFF) == 0x5A) {
            byte[] body = Hex.slice(r, 2, r.length);
            o.put("ident_hex", Hex.of(body));
            o.put("ident_text", Hex.printable(body));
        } else {
            o.put("ident_hex", Hex.of(r));
            o.put("ident_text", "");
        }
        return o;
    }

    public JSONArray scan(boolean full, Progress p) throws IOException, JSONException {
        List<Integer> addrs = new ArrayList<Integer>();
        if (full) { for (int a = 0; a < 0x100; a++) addrs.add(a); } else addrs.addAll(Modules.E70.keySet());
        addrs.remove(Integer.valueOf(0xF1)); addrs.remove(Integer.valueOf(0x33));
        addrs.remove(Integer.valueOf(0xDF)); addrs.remove(Integer.valueOf(0xEF));
        JSONArray found = new JSONArray();
        for (int i = 0; i < addrs.size(); i++) {
            if (p != null) p.update(i + 1, addrs.size());
            JSONObject o = identify(addrs.get(i), full ? 350 : 600);
            if (o != null) found.put(o);
        }
        return found;
    }

    public JSONArray readFaults(int a) throws IOException, JSONException {
        return Dtc.parseKwp(check(link.kwp(a, Hex.bytes(0x18, 0x02, 0xFF, 0xFF), 2000, false), 0x18), notes, a);
    }

    public void clearFaults(int a) throws IOException {
        check(link.kwp(a, Hex.bytes(0x14, 0xFF, 0xFF), 3000, true), 0x14);
    }

    public JSONArray obdFaults() throws IOException, JSONException {
        return Dtc.parseMode03(link.obd(Hex.bytes(0x03), 1500), notes);
    }

    private java.util.Set<Integer> supported;

    /** PIDs the engine computer says it supports, or null if it won't say. */
    public synchronized java.util.Set<Integer> supportedPids() throws IOException {
        if (supported == null) {
            java.util.Set<Integer> found = new java.util.HashSet<Integer>();
            for (int base : LiveData.SUPPORT_PIDS) {
                if (base != 0 && !found.contains(base)) break;
                try { for (byte[] r : link.obd(Hex.bytes(0x01, base), 800)) found.addAll(LiveData.parseSupport(r)); }
                catch (Link.LinkTimeout e) { break; }
            }
            supported = found;
        }
        return supported.isEmpty() ? null : supported;
    }

    private String source;

    /** "obd" if the engine computer answers standard OBD through this adapter, else "dme" (BMW's own values). */
    public synchronized String liveSource() throws IOException {
        if (source == null) {
            java.util.Set<Integer> sup = null;
            try { sup = supportedPids(); } catch (IOException e) { sup = null; }
            source = sup != null ? "obd" : "dme";
        }
        return source;
    }

    /** {"values": [...], "source", "errors"}. */
    public JSONObject live(boolean everything) throws IOException, JSONException {
        if (liveSource().equals("obd")) {
            JSONArray rows = liveObd(everything);
            for (int i = 0; i < rows.length(); i++) if (!rows.getJSONObject(i).isNull("value")) {
                JSONObject r = new JSONObject(); r.put("values", rows); r.put("source", "obd"); r.put("errors", new JSONObject()); return r;
            }
            source = "dme";
        }
        return Dme.live(link, everything);
    }

    private JSONArray liveObd(boolean everything) throws IOException, JSONException {
        JSONArray out = new JSONArray();
        java.util.Set<Integer> sup = supportedPids();
        for (LiveData.Pid p : LiveData.PIDS) {
            if (!everything && !LiveData.isDefault(p.key)) continue;
            if (sup != null && !sup.contains(p.pid)) continue;
            Double v = null;
            try {
                for (byte[] r : link.obd(Hex.bytes(0x01, p.pid), 800)) { v = LiveData.decode(p, r); if (v != null) break; }
            } catch (Link.LinkTimeout ignored) {}
            JSONObject o = new JSONObject();
            o.put("key", p.key); o.put("name", p.name); o.put("unit", p.unit);
            o.put("value", v == null ? JSONObject.NULL : v); o.put("lo", p.lo); o.put("hi", p.hi);
            out.put(o);
        }
        return out;
    }

    /** Per-cylinder misfire counts from the engine computer's misfire monitor (OBD Mode 06). */
    public JSONObject misfires() throws IOException, JSONException {
        JSONArray cyls = new JSONArray();
        for (int cyl = 1; cyl <= 8; cyl++) {
            int mid = 0xA1 + cyl;
            Integer recent = null, avg = null;
            try {
                for (byte[] r : link.obd(Hex.bytes(0x06, mid), 1000))
                    for (int[] rec : LiveData.parseMode06(r)) {
                        if (rec[0] != mid) continue;
                        if (rec[1] == LiveData.TID_RECENT) recent = rec[2];
                        else if (rec[1] == LiveData.TID_EWMA) avg = rec[2];
                    }
            } catch (Link.LinkTimeout ignored) {}
            if (recent == null && avg == null) continue;
            JSONObject o = new JSONObject();
            o.put("cylinder", cyl);
            o.put("recent", recent == null ? JSONObject.NULL : recent);
            o.put("average", avg == null ? JSONObject.NULL : avg);
            cyls.put(o);
        }
        JSONObject res = new JSONObject();
        res.put("cylinders", cyls);
        if (cyls.length() == 0) res.put("note", "The engine computer didn't report misfire counts. "
            + "Some cars only report them over CAN, or only after a full drive cycle.");
        return res;
    }
}
