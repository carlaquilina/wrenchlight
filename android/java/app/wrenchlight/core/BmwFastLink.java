package app.wrenchlight.core;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/** Adapter passes raw BMW-FAST telegrams over TCP. */
public final class BmwFastLink extends TcpLink {
    private final Telegram.Decoder dec = new Telegram.Decoder();
    private final byte[] buf = new byte[4096];

    public BmwFastLink(String host, int port, Log log) throws IOException { super(host, port, log); }

    public String name() { return "bmw-fast"; }

    private List<Telegram> collect(long deadline) throws IOException {
        int n = recv(buf, deadline);
        List<Telegram> t = n > 0 ? dec.feed(buf, n) : new ArrayList<Telegram>();
        for (Telegram x : t) log.add("rx", x.hex());
        return t;
    }

    protected byte[] doKwp(int target, byte[] p, long timeoutMs) throws IOException {
        byte[] raw = Telegram.encode(target, p);
        log.add("tx", Hex.of(raw));
        send(raw);
        long deadline = System.currentTimeMillis() + timeoutMs;
        while (System.currentTimeMillis() < deadline) {
            for (Telegram t : collect(deadline)) {
                if (t.source == Telegram.TESTER || t.source != target || t.target != Telegram.TESTER) continue;
                if (!answers(t.data, p[0] & 0xFF)) { log.add("info", String.format("ignored a stray reply from 0x%02X", target)); continue; }
                if (isPending(t.data, p[0] & 0xFF)) { deadline = System.currentTimeMillis() + 5000; continue; }
                return t.data;
            }
        }
        throw new LinkTimeout(String.format("no answer from 0x%02X", target));
    }

    /**
     * The THOR (and any BMW-FAST-to-D-CAN adapter) puts every telegram on CAN 0x6F1 with the target as
     * first byte, so a functional OBD request (0x33) reaches nobody. Ask the engine computer directly;
     * Diag falls back to BMW's own values when it doesn't answer OBD there either.
     */
    protected List<byte[]> doObd(byte[] p, long timeoutMs) throws IOException {
        byte[] raw = Telegram.encode(0x12, p);
        log.add("tx", Hex.of(raw));
        send(raw);
        List<byte[]> out = new ArrayList<byte[]>();
        long deadline = System.currentTimeMillis() + timeoutMs;
        while (System.currentTimeMillis() < deadline) {
            for (Telegram t : collect(deadline)) {
                if (t.source != 0x12 || t.target != Telegram.TESTER || t.data.length == 0) continue;
                if ((t.data[0] & 0xFF) == 0x7F) return out;
                if ((t.data[0] & 0xFF) == (p[0] & 0xFF) + 0x40) {
                    out.add(t.data);
                    deadline = Math.min(deadline, System.currentTimeMillis() + 150);
                }
            }
        }
        return out;
    }
}
