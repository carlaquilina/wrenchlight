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

    public List<byte[]> handleObd(byte[] p) {
        List<byte[]> out = new ArrayList<byte[]>();
        int mode = p[0] & 0xFF;
        if (mode == 0x03) { out.add(Hex.bytes(0x43, 2, 0x01, 0x71, 0x03, 0x03)); return out; }
        if (mode != 0x01 || p.length < 2) return out;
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
            default: return out;
        }
        out.add(Hex.concat(Hex.bytes(0x41, pid), v));
        return out;
    }
}
