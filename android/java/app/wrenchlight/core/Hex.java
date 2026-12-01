package app.wrenchlight.core;

public final class Hex {
    private Hex() {}

    public static String of(byte[] b) { return of(b, 0, b.length, " "); }

    public static String of(byte[] b, int off, int len, String sep) {
        StringBuilder s = new StringBuilder();
        for (int i = off; i < off + len; i++) {
            if (i > off) s.append(sep);
            s.append(String.format("%02X", b[i] & 0xFF));
        }
        return s.toString();
    }

    public static byte[] parse(String h) {
        h = h.replace(" ", "");
        byte[] b = new byte[h.length() / 2];
        for (int i = 0; i < b.length; i++) b[i] = (byte) Integer.parseInt(h.substring(2 * i, 2 * i + 2), 16);
        return b;
    }

    public static byte[] bytes(int... v) {
        byte[] b = new byte[v.length];
        for (int i = 0; i < v.length; i++) b[i] = (byte) v[i];
        return b;
    }

    public static byte[] slice(byte[] b, int from, int to) {
        to = Math.min(to, b.length);
        if (from >= to) return new byte[0];
        byte[] r = new byte[to - from];
        System.arraycopy(b, from, r, 0, r.length);
        return r;
    }

    public static byte[] concat(byte[] a, byte[] b) {
        byte[] r = new byte[a.length + b.length];
        System.arraycopy(a, 0, r, 0, a.length);
        System.arraycopy(b, 0, r, a.length, b.length);
        return r;
    }

    public static String printable(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) { int c = x & 0xFF; s.append(c >= 32 && c < 127 ? (char) c : '.'); }
        return s.toString();
    }
}
