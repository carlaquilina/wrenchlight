package app.wrenchlight.core;

import java.io.ByteArrayOutputStream;
import java.util.ArrayList;
import java.util.List;

/** BMW-FAST telegram framing: [fmt][target][source]([len])[data][checksum]. */
public final class Telegram {
    public static final int TESTER = 0xF1;
    public final int target, source;
    public final byte[] data;

    public Telegram(int target, int source, byte[] data) {
        this.target = target; this.source = source; this.data = data;
    }

    public static int checksum(byte[] b, int len) {
        int s = 0;
        for (int i = 0; i < len; i++) s += b[i] & 0xFF;
        return s & 0xFF;
    }

    public static byte[] encode(int target, byte[] data, int source, boolean functional) {
        int n = data.length;
        if (n == 0 || n > 0xFF) throw new IllegalArgumentException("bad telegram length " + n);
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        if (n <= 0x3F) {
            o.write((functional ? 0xC0 : 0x80) | n); o.write(target); o.write(source);
        } else {
            o.write(functional ? 0xC0 : 0x80); o.write(target); o.write(source); o.write(n);
        }
        o.write(data, 0, n);
        byte[] b = o.toByteArray();
        byte[] out = new byte[b.length + 1];
        System.arraycopy(b, 0, out, 0, b.length);
        out[b.length] = (byte) checksum(b, b.length);
        return out;
    }

    public static byte[] encode(int target, byte[] data) { return encode(target, data, TESTER, false); }

    public String hex() { return Hex.of(encode(target, data, source, false)); }

    /** Accumulates bytes and yields complete telegrams, resyncing on garbage. */
    public static final class Decoder {
        private byte[] buf = new byte[0];

        public List<Telegram> feed(byte[] chunk, int len) {
            byte[] nb = new byte[buf.length + len];
            System.arraycopy(buf, 0, nb, 0, buf.length);
            System.arraycopy(chunk, 0, nb, buf.length, len);
            buf = nb;
            List<Telegram> out = new ArrayList<Telegram>();
            int pos = 0;
            while (buf.length - pos >= 4) {
                int fmt = buf[pos] & 0xFF;
                if ((fmt & 0x80) == 0) { pos++; continue; }
                int n = fmt & 0x3F, hdr = 3;
                if (n == 0) {
                    n = buf[pos + 3] & 0xFF; hdr = 4;
                    if (n == 0) {  // 16-bit length form, as in EdiabasLib's TelLengthBmwFast
                        if (buf.length - pos < 6) break;
                        n = ((buf[pos + 4] & 0xFF) << 8) | (buf[pos + 5] & 0xFF); hdr = 6;
                        if (n == 0) { pos++; continue; }
                    }
                }
                int total = hdr + n + 1;
                if (buf.length - pos < total) break;
                byte[] frame = new byte[total];
                System.arraycopy(buf, pos, frame, 0, total);
                if (checksum(frame, total - 1) != (frame[total - 1] & 0xFF)) { pos++; continue; }
                byte[] d = new byte[n];
                System.arraycopy(frame, hdr, d, 0, n);
                out.add(new Telegram(frame[1] & 0xFF, frame[2] & 0xFF, d));
                pos += total;
            }
            byte[] rest = new byte[buf.length - pos];
            System.arraycopy(buf, pos, rest, 0, rest.length);
            buf = rest;
            return out;
        }
    }
}
