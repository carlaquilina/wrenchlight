package app.wrenchlight.core;

/** Standard OBD-II Mode 01 values. */
public final class LiveData {
    public static final class Pid {
        public final int pid, nbytes; public final String key, name, unit; public final double lo, hi;
        Pid(int pid, String key, String name, String unit, int nbytes, double lo, double hi) {
            this.pid = pid; this.key = key; this.name = name; this.unit = unit; this.nbytes = nbytes; this.lo = lo; this.hi = hi;
        }
    }

    public static final Pid[] PIDS = {
        new Pid(0x0C, "rpm", "Engine speed", "rpm", 2, 0, 7000),
        new Pid(0x05, "coolant", "Coolant temp", "°C", 1, -40, 130),
        new Pid(0x0F, "iat", "Intake air temp", "°C", 1, -40, 80),
        new Pid(0x0D, "speed", "Vehicle speed", "km/h", 1, 0, 250),
        new Pid(0x04, "load", "Calculated load", "%", 1, 0, 100),
        new Pid(0x11, "throttle", "Throttle position", "%", 1, 0, 100),
        new Pid(0x10, "maf", "Mass air flow", "g/s", 2, 0, 300),
        new Pid(0x0E, "timing", "Ignition advance", "°", 1, -20, 50),
        new Pid(0x06, "stft1", "Short fuel trim B1", "%", 1, -25, 25),
        new Pid(0x07, "ltft1", "Long fuel trim B1", "%", 1, -25, 25),
        new Pid(0x08, "stft2", "Short fuel trim B2", "%", 1, -25, 25),
        new Pid(0x09, "ltft2", "Long fuel trim B2", "%", 1, -25, 25),
        new Pid(0x42, "volts", "Module voltage", "V", 2, 10, 16),
    };

    private LiveData() {}

    /** Returns the decoded value, or null if the payload is not an answer for this PID. */
    public static Double decode(Pid p, byte[] r) {
        if (r.length < 2 + p.nbytes || (r[0] & 0xFF) != 0x41 || (r[1] & 0xFF) != p.pid) return null;
        int a = r[2] & 0xFF, ab = p.nbytes == 2 ? a * 256 + (r[3] & 0xFF) : a;
        double v;
        switch (p.pid) {
            case 0x0C: v = ab / 4.0; break;
            case 0x05: case 0x0F: v = a - 40; break;
            case 0x0D: v = a; break;
            case 0x04: case 0x11: v = a * 100.0 / 255; break;
            case 0x10: v = ab / 100.0; break;
            case 0x0E: v = a / 2.0 - 64; break;
            case 0x06: case 0x07: case 0x08: case 0x09: v = a * 100.0 / 128 - 100; break;
            case 0x42: v = ab / 1000.0; break;
            default: return null;
        }
        return Math.round(v * 100) / 100.0;
    }
}
