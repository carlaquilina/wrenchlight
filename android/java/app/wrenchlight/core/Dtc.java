package app.wrenchlight.core;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

public final class Dtc {
    private Dtc() {}

    static final Map<String, String> SAE = new HashMap<String, String>();
    private static final String[] STORAGE = {"No fault stored", "Stored, not present now", "Present, maturing", "Present now"};

    static {
        String[][] t = {
            {"P0101", "Mass air flow sensor range/performance"}, {"P0128", "Coolant below thermostat regulating temperature"},
            {"P0171", "System too lean (bank 1)"}, {"P0172", "System too rich (bank 1)"},
            {"P0174", "System too lean (bank 2)"}, {"P0175", "System too rich (bank 2)"},
            {"P0300", "Random/multiple cylinder misfire"}, {"P0301", "Cylinder 1 misfire"}, {"P0302", "Cylinder 2 misfire"},
            {"P0303", "Cylinder 3 misfire"}, {"P0304", "Cylinder 4 misfire"}, {"P0305", "Cylinder 5 misfire"},
            {"P0306", "Cylinder 6 misfire"}, {"P0307", "Cylinder 7 misfire"}, {"P0308", "Cylinder 8 misfire"},
            {"P0420", "Catalyst efficiency below threshold (bank 1)"}, {"P0430", "Catalyst efficiency below threshold (bank 2)"},
            {"P0440", "Evaporative emission system malfunction"}, {"P0442", "Evaporative system small leak"},
            {"P0455", "Evaporative system large leak"}, {"P0456", "Evaporative system very small leak"},
            {"P0500", "Vehicle speed sensor"}, {"P0505", "Idle control system"},
        };
        for (String[] r : t) SAE.put(r[0], r[1]);
    }

    static JSONObject fault(String code, Integer status, String kind, String desc) throws JSONException {
        JSONObject o = new JSONObject();
        o.put("code", code);
        o.put("status", status == null ? JSONObject.NULL : String.format("%02X", status));
        o.put("kind", kind);
        o.put("description", desc == null ? "" : desc);
        JSONArray flags = new JSONArray();
        if (status != null) {
            flags.put(STORAGE[(status >> 5) & 3]);
            if ((status & 0x80) != 0) flags.put("Warning lamp requested");
            if ((status & 0x10) != 0) flags.put("Test not complete since clear");
        }
        o.put("flags", flags);
        return o;
    }

    public static JSONArray parseKwp(byte[] r, Map<String, String> notes) throws JSONException {
        if (r.length == 0 || (r[0] & 0xFF) != 0x58) throw new IllegalArgumentException("not a fault memory response: " + Hex.of(r));
        int count = r.length > 1 ? r[1] & 0xFF : 0;
        JSONArray a = new JSONArray();
        for (int i = 0; i < count && 2 + 3 * i + 2 < r.length; i++) {
            int o = 2 + 3 * i;
            String code = String.format("%02X%02X", r[o] & 0xFF, r[o + 1] & 0xFF);
            a.put(fault(code, r[o + 2] & 0xFF, "bmw", notes.get(code)));
        }
        return a;
    }

    public static String obdCode(int hi, int lo) {
        return String.format("%c%d%X%02X", "PCBU".charAt((hi >> 6) & 3), (hi >> 4) & 3, hi & 0xF, lo);
    }

    public static JSONArray parseMode03(Iterable<byte[]> payloads) throws JSONException {
        Map<String, JSONObject> seen = new LinkedHashMap<String, JSONObject>();
        for (byte[] p : payloads) {
            if (p.length == 0 || (p[0] & 0xFF) != 0x43) continue;
            byte[] body = Hex.slice(p, 1, p.length);
            if (body.length % 2 == 1) body = Hex.slice(body, 1, body.length);
            for (int i = 0; i + 1 < body.length; i += 2) {
                int hi = body[i] & 0xFF, lo = body[i + 1] & 0xFF;
                if (hi == 0 && lo == 0) continue;
                String c = obdCode(hi, lo);
                if (!seen.containsKey(c)) seen.put(c, fault(c, null, "obd", SAE.get(c)));
            }
        }
        JSONArray a = new JSONArray();
        for (JSONObject o : seen.values()) a.put(o);
        return a;
    }
}
