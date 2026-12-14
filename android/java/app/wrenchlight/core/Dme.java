package app.wrenchlight.core;

import java.io.IOException;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Live engine values in BMW's own format from the engine computer (n62_tue2, 0x12), for adapters that
 * don't pass standard OBD on (the THOR in BMW-direct mode). Same layout as wrenchlight/dme.py:
 * n62_tue2 table BETRIEBSWTAB, BYTE counted from the first byte of the answer, value = raw * a + b.
 */
public final class Dme {
    static final int DME = 0x12;
    // key, name, unit, byte, type (2 u8, 3 s8, 5 u16, 7 s16), factor, offset, lo, hi, shown by default
    static final Object[][] FIELDS = {
        {"rpm", "Engine speed", "rpm", 10, 5, 0.25, 0.0, 0.0, 7000.0, true},
        {"coolant", "Coolant temp", "°C", 18, 2, 0.75, -48.0, -40.0, 130.0, true},
        {"iat", "Intake air temp", "°C", 17, 2, 0.75, -48.0, -40.0, 80.0, true},
        {"speed", "Vehicle speed", "km/h", 9, 2, 1.25, 0.0, 0.0, 250.0, true},
        {"throttle", "Throttle position", "%", 20, 2, 0.392156, 0.0, 0.0, 100.0, true},
        {"maf", "Mass air flow", "g/s", 21, 5, 0.1 / 3.6, 0.0, 0.0, 300.0, true},
        {"timing", "Ignition advance", "°", 19, 3, 0.75, 0.0, -20.0, 50.0, true},
        {"stft1", "Short fuel trim B1", "%", 5, 5, 0.000030517578125 * 100, -100.0, -25.0, 25.0, true},
        {"stft2", "Short fuel trim B2", "%", 7, 5, 0.000030517578125 * 100, -100.0, -25.0, 25.0, true},
        {"volts", "Battery voltage (engine computer)", "V", 25, 2, 0.0942, 0.0, 10.0, 16.0, true},
        {"radiator_out", "Radiator outlet temp", "°C", 28, 2, 0.75, -48.0, -40.0, 130.0, true},
        {"torque", "Engine torque (indicated)", "%", 23, 5, 0.0015259, 0.0, 0.0, 100.0, false},
        {"injection_ms", "Injection time", "ms", 3, 5, 0.008, 0.0, 0.0, 20.0, false},
        {"idle_target", "Idle target speed", "rpm", 12, 2, 10.0, 0.0, 0.0, 1500.0, false},
        {"cam_in", "Intake cam angle", "°CA", 13, 5, 0.1, 0.0, 0.0, 200.0, false},
        {"cam_ex", "Exhaust cam angle", "°CA", 15, 5, 0.1, 0.0, 0.0, 200.0, false},
        {"pedal_v", "Accelerator pedal sensor 1", "V", 26, 5, 0.0048828, 0.0, 0.0, 5.0, false},
        {"oil_level_short", "Oil level (short average)", "mm", 45, 2, 0.29296875, 0.0, 0.0, 75.0, false},
        {"oil_level_long", "Oil level (long average)", "mm", 46, 2, 0.29296875, 0.0, 0.0, 75.0, false},
    };

    static Integer raw(byte[] a, int pos, int type, boolean big) {
        int n = (type == 5 || type == 7) ? 2 : 1;
        if (pos + n > a.length) return null;
        int v = n == 1 ? (a[pos] & 0xFF) : big ? ((a[pos] & 0xFF) << 8 | (a[pos + 1] & 0xFF)) : ((a[pos + 1] & 0xFF) << 8 | (a[pos] & 0xFF));
        if (type == 3 && v >= 0x80) v -= 0x100;
        if (type == 7 && v >= 0x8000) v -= 0x10000;
        return v;
    }

    /** Big-endian unless only little-endian gives a plausible accelerator pedal voltage. */
    static boolean bigEndian(byte[] a) {
        Integer b = raw(a, 26, 5, true), l = raw(a, 26, 5, false);
        if (b == null) return true;
        boolean okB = b * 0.0048828 >= 0.15 && b * 0.0048828 <= 5, okL = l * 0.0048828 >= 0.15 && l * 0.0048828 <= 5;
        return okB || !okL;
    }

    /** {"values": [...], "source": "dme", "errors": {...}} like the Python engine. */
    public static JSONObject live(Link link, boolean everything) throws JSONException {
        JSONObject errors = new JSONObject();
        byte[] a = null;
        try {
            byte[] r = link.kwp(DME, Hex.bytes(0x22, 0x40, 0x00), 1500, false);
            if (r.length >= 30 && (r[0] & 0xFF) == 0x62 && (r[1] & 0xFF) == 0x40 && r[2] == 0) a = r;
            else errors.put("dme-4000", r.length > 0 && (r[0] & 0xFF) == 0x7F ? "refused" : "unexpected answer " + Hex.of(r));
        } catch (IOException e) {
            errors.put("dme-4000", e.getMessage() == null ? "no answer" : e.getMessage());
        }
        boolean big = a == null || bigEndian(a);
        JSONArray out = new JSONArray();
        for (Object[] f : FIELDS) {
            boolean dflt = (Boolean) f[9];
            if (!everything && !dflt) continue;
            Integer r = a == null ? null : raw(a, (Integer) f[3], (Integer) f[4], big);
            if (r == null && !dflt) continue;
            JSONObject o = new JSONObject();
            o.put("key", f[0]); o.put("name", f[1]); o.put("unit", f[2]);
            o.put("value", r == null ? JSONObject.NULL : Math.round((r * (Double) f[5] + (Double) f[6]) * 100) / 100.0);
            o.put("lo", f[7]); o.put("hi", f[8]);
            out.put(o);
        }
        JSONObject res = new JSONObject();
        res.put("values", out); res.put("source", "dme"); res.put("errors", errors);
        return res;
    }
}
