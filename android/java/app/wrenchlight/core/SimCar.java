package app.wrenchlight.core;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** A simulated E70 4.8i, matching the Mac version's simulator. */
public final class SimCar {
    static final class Ecu {
        final String part;
        final List<int[]> faults = new ArrayList<int[]>();
        Ecu(String part, int... codeStatus) {
            this.part = part;
            for (int i = 0; i + 1 < codeStatus.length; i += 2) faults.add(new int[]{codeStatus[i], codeStatus[i + 1]});
        }
    }

    private final long t0 = System.nanoTime();
    private final Map<Integer, Ecu> ecus = new LinkedHashMap<Integer, Ecu>();

    public SimCar() {
        ecus.put(0x12, new Ecu("7568412", 0x2A82, 0x60, 0x29E0, 0x20));
        ecus.put(0x18, new Ecu("7572633"));
        ecus.put(0x29, new Ecu("6780120", 0x5E20, 0x20));
        ecus.put(0x40, new Ecu("6943835"));
        ecus.put(0x60, new Ecu("9187066"));
        ecus.put(0x72, new Ecu("6981467", 0xA6B4, 0x60));
        ecus.put(0x78, new Ecu("9195470"));
    }

    public synchronized byte[] handleKwp(int target, byte[] p) {
        Ecu e = ecus.get(target);
        if (e == null || p.length == 0) return null;
        int sid = p[0] & 0xFF;
        if (sid == 0x1A) return Hex.concat(Hex.concat(Hex.bytes(0x5A, 0x80), ("0000" + e.part).getBytes()), Hex.bytes(1, 2, 3));
        if (sid == 0x3E) return Hex.bytes(0x7E);
        if (sid == 0x18) {
            byte[] r = new byte[2 + 3 * e.faults.size()];
            r[0] = 0x58; r[1] = (byte) e.faults.size();
            int i = 2;
            for (int[] f : e.faults) { r[i++] = (byte) (f[0] >> 8); r[i++] = (byte) f[0]; r[i++] = (byte) f[1]; }
            return r;
        }
        if (sid == 0x14) { e.faults.clear(); return Hex.bytes(0x54, p.length > 1 ? p[1] : 0, p.length > 2 ? p[2] : 0); }
        return Hex.bytes(0x7F, sid, 0x11);
    }

    static final int[] SUPPORTED = {0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x11, 0x15, 0x19,
        0x1F, 0x20, 0x24, 0x28, 0x2F, 0x30, 0x31, 0x40, 0x42, 0x46, 0x49, 0x5C};

    public List<byte[]> handleObd(byte[] p) {
        List<byte[]> out = new ArrayList<byte[]>();
        int mode = p[0] & 0xFF;
        if (mode == 0x03) { out.add(Hex.bytes(0x43, 2, 0x01, 0x71, 0x03, 0x03)); return out; }
        if (mode == 0x06 && p.length >= 2 && (p[1] & 0xFF) >= 0xA2 && (p[1] & 0xFF) <= 0xA9) {
            int mid = p[1] & 0xFF, cyl = mid - 0xA1;
            int recent = cyl == 5 ? 7 : cyl == 8 ? 1 : 0, avg = cyl == 5 ? 4 : cyl == 3 ? 1 : 0;
            out.add(Hex.bytes(0x46, mid, 0x0B, 0x24, avg >> 8, avg & 0xFF, 0, 0, 0xFF, 0xFF,
                mid, 0x0C, 0x24, recent >> 8, recent & 0xFF, 0, 0, 0xFF, 0xFF));
            return out;
        }
        if (mode != 0x01 || p.length < 2) return out;
        int q = p[1] & 0xFF;
        if (q == 0x00 || q == 0x20 || q == 0x40) {
            long bits = 0;
            for (int s : SUPPORTED) if (s > q && s <= q + 32) bits |= 1L << (32 - (s - q));
            out.add(Hex.bytes(0x41, q, (int) (bits >> 24) & 0xFF, (int) (bits >> 16) & 0xFF, (int) (bits >> 8) & 0xFF, (int) bits & 0xFF));
            return out;
        }
        double t = (System.nanoTime() - t0) / 1e9;
        double rpm = 700 + 1800 * (0.5 + 0.5 * Math.sin(t / 3));
        int tp = (int) (20 + 60 * (0.5 + 0.5 * Math.sin(t / 3)));
        int pid = p[1] & 0xFF;
        byte[] v;
        switch (pid) {
            case 0x0C: { int r = (int) (rpm * 4); v = Hex.bytes(r >> 8, r & 0xFF); break; }
            case 0x05: v = Hex.bytes((int) (Math.min(92, 20 + t * 2) + 40)); break;
            case 0x0F: v = Hex.bytes(65); break;
            case 0x0D: v = Hex.bytes((int) Math.max(0, (rpm - 800) / 30)); break;
            case 0x04: case 0x11: v = Hex.bytes(tp); break;
            case 0x10: { int m = (int) (rpm / 4 * 100 / 10); v = Hex.bytes(m >> 8, m & 0xFF); break; }
            case 0x0E: v = Hex.bytes(152); break;
            case 0x06: v = Hex.bytes(130); break;
            case 0x07: v = Hex.bytes(138); break;
            case 0x08: v = Hex.bytes(126); break;
            case 0x09: v = Hex.bytes(131); break;
            case 0x42: v = Hex.bytes(0x36, 0x6E); break;
            case 0x5C: v = Hex.bytes((int) (Math.min(105, 20 + t * 1.5) + 40)); break;
            case 0x46: v = Hex.bytes(58); break;
            case 0x2F: v = Hex.bytes(140); break;
            case 0x49: v = Hex.bytes(tp / 2); break;
            case 0x24: v = Hex.bytes(0x80, 0, 0, 0); break;
            case 0x28: v = Hex.bytes(0x7F, 0, 0, 0); break;
            case 0x15: v = Hex.bytes(140, 0xFF); break;
            case 0x19: v = Hex.bytes(150, 0xFF); break;
            case 0x1F: v = Hex.bytes(0, ((int) t) & 0xFF); break;
            case 0x31: v = Hex.bytes(0x01, 0xF4); break;
            case 0x30: v = Hex.bytes(12); break;
            default: return out;
        }
        out.add(Hex.concat(Hex.bytes(0x41, pid), v));
        return out;
    }
}
