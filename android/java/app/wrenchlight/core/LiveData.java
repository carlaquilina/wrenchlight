package app.wrenchlight.core;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * Standard OBD-II (SAE J1979) values, same as wrenchlight/livedata.py: Mode 01 PIDs (only those the engine
 * computer says it supports) and the Mode 06 misfire monitor (counts per cylinder, CAN cars).
 */
public final class LiveData {
    public static final class Pid {
        public final int pid, nbytes; public final String key, name, unit; public final double lo, hi;
        Pid(int pid, String key, String name, String unit, int nbytes, double lo, double hi) {
            this.pid = pid; this.key = key; this.name = name; this.unit = unit; this.nbytes = nbytes; this.lo = lo; this.hi = hi;
        }
    }

    public static final Pid[] PIDS = {
        new Pid(0x0C, "rpm", "Engine speed", "rpm", 2, 0.0, 7000.0),
        new Pid(0x05, "coolant", "Coolant temp", "°C", 1, -40.0, 130.0),
        new Pid(0x0F, "iat", "Intake air temp", "°C", 1, -40.0, 80.0),
        new Pid(0x0D, "speed", "Vehicle speed", "km/h", 1, 0.0, 250.0),
        new Pid(0x04, "load", "Calculated load", "%", 1, 0.0, 100.0),
        new Pid(0x11, "throttle", "Throttle position", "%", 1, 0.0, 100.0),
        new Pid(0x10, "maf", "Mass air flow", "g/s", 2, 0.0, 300.0),
        new Pid(0x0E, "timing", "Ignition advance", "°", 1, -20.0, 50.0),
        new Pid(0x06, "stft1", "Short fuel trim B1", "%", 1, -25.0, 25.0),
        new Pid(0x07, "ltft1", "Long fuel trim B1", "%", 1, -25.0, 25.0),
        new Pid(0x08, "stft2", "Short fuel trim B2", "%", 1, -25.0, 25.0),
        new Pid(0x09, "ltft2", "Long fuel trim B2", "%", 1, -25.0, 25.0),
        new Pid(0x42, "volts", "Module voltage", "V", 2, 10.0, 16.0),
        new Pid(0x5C, "oil", "Oil temp", "°C", 1, -40.0, 150.0),
        new Pid(0x46, "ambient", "Outside air temp", "°C", 1, -40.0, 50.0),
        new Pid(0x2F, "fuel", "Fuel level", "%", 1, 0.0, 100.0),
        new Pid(0x49, "pedal", "Accelerator pedal", "%", 1, 0.0, 100.0),
        new Pid(0x43, "absload", "Absolute load", "%", 2, 0.0, 200.0),
        new Pid(0x44, "lambda_cmd", "Commanded lambda", "λ", 2, 0.7, 1.3),
        new Pid(0x24, "lambda_b1", "Lambda bank 1 (front)", "λ", 4, 0.7, 1.3),
        new Pid(0x28, "lambda_b2", "Lambda bank 2 (front)", "λ", 4, 0.7, 1.3),
        new Pid(0x15, "o2_b1s2", "O2 bank 1 (rear)", "V", 2, 0.0, 1.1),
        new Pid(0x19, "o2_b2s2", "O2 bank 2 (rear)", "V", 2, 0.0, 1.1),
        new Pid(0x3C, "cat_b1", "Catalyst temp bank 1", "°C", 2, 0.0, 900.0),
        new Pid(0x3E, "cat_b2", "Catalyst temp bank 2", "°C", 2, 0.0, 900.0),
        new Pid(0x33, "baro", "Barometric pressure", "kPa", 1, 70.0, 110.0),
        new Pid(0x1F, "runtime", "Time since engine start", "s", 2, 0.0, 3600.0),
        new Pid(0x31, "dist_clear", "Distance since codes cleared", "km", 2, 0.0, 10000.0),
        new Pid(0x21, "dist_mil", "Distance with warning lamp on", "km", 2, 0.0, 1000.0),
        new Pid(0x30, "warmups", "Warm-ups since codes cleared", "", 1, 0.0, 255.0),
    };

    /** Shown by default; the rest appear under "More values". */
    public static final String[] DEFAULT_KEYS = {"rpm", "coolant", "oil", "iat", "speed", "load", "throttle", "maf", "timing", "stft1", "ltft1", "stft2", "ltft2", "volts"};
    public static final int[] SUPPORT_PIDS = {0x00, 0x20, 0x40, 0x60};
    public static final int TID_EWMA = 0x0B, TID_RECENT = 0x0C;

    private LiveData() {}

    public static boolean isDefault(String key) {
        for (String k : DEFAULT_KEYS) if (k.equals(key)) return true;
        return false;
    }

    /** Returns the decoded value, or null if the payload is not an answer for this PID. */
    public static Double decode(Pid p, byte[] r) {
        if (r.length < 2 + p.nbytes || (r[0] & 0xFF) != 0x41 || (r[1] & 0xFF) != p.pid) return null;
        int a = r[2] & 0xFF, ab = p.nbytes >= 2 ? a * 256 + (r[3] & 0xFF) : a;
        double v;
        switch (p.pid) {
            case 0x0C: v = ab / 4.0; break;
            case 0x05: v = a - 40; break;
            case 0x0F: v = a - 40; break;
            case 0x0D: v = a; break;
            case 0x04: v = a * 100.0 / 255; break;
            case 0x11: v = a * 100.0 / 255; break;
            case 0x10: v = ab / 100.0; break;
            case 0x0E: v = a / 2.0 - 64; break;
            case 0x06: v = a * 100.0 / 128 - 100; break;
            case 0x07: v = a * 100.0 / 128 - 100; break;
            case 0x08: v = a * 100.0 / 128 - 100; break;
            case 0x09: v = a * 100.0 / 128 - 100; break;
            case 0x42: v = ab / 1000.0; break;
            case 0x5C: v = a - 40; break;
            case 0x46: v = a - 40; break;
            case 0x2F: v = a * 100.0 / 255; break;
            case 0x49: v = a * 100.0 / 255; break;
            case 0x43: v = ab * 100.0 / 255; break;
            case 0x44: v = ab * 2.0 / 65536; break;
            case 0x24: v = ab * 2.0 / 65536; break;
            case 0x28: v = ab * 2.0 / 65536; break;
            case 0x15: v = a / 200.0; break;
            case 0x19: v = a / 200.0; break;
            case 0x3C: v = ab / 10.0 - 40; break;
            case 0x3E: v = ab / 10.0 - 40; break;
            case 0x33: v = a; break;
            case 0x1F: v = ab; break;
            case 0x31: v = ab; break;
            case 0x21: v = ab; break;
            case 0x30: v = a; break;
            default: return null;
        }
        return Math.round(v * 100) / 100.0;
    }

    /** 41 base A B C D: the set of supported PIDs (bit 31 of ABCD is base+1). */
    public static Set<Integer> parseSupport(byte[] r) {
        Set<Integer> out = new HashSet<Integer>();
        if (r.length < 6 || (r[0] & 0xFF) != 0x41) return out;
        int base = r[1] & 0xFF;
        if (base != 0x00 && base != 0x20 && base != 0x40 && base != 0x60) return out;
        long bits = ((long) (r[2] & 0xFF) << 24) | ((r[3] & 0xFF) << 16) | ((r[4] & 0xFF) << 8) | (r[5] & 0xFF);
        for (int i = 0; i < 32; i++) if ((bits & (1L << (31 - i))) != 0) out.add(base + i + 1);
        return out;
    }

    /** CAN Mode 06: 46 then records of [MID TID UASID value(2) min(2) max(2)]; returns {mid, tid, value}. */
    public static List<int[]> parseMode06(byte[] r) {
        List<int[]> out = new ArrayList<int[]>();
        if (r.length < 1 || (r[0] & 0xFF) != 0x46) return out;
        for (int i = 1; i + 9 <= r.length; i += 9) out.add(new int[]{r[i] & 0xFF, r[i + 1] & 0xFF, (r[i + 3] & 0xFF) * 256 + (r[i + 4] & 0xFF)});
        return out;
    }
}
