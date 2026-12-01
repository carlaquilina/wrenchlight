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

    protected List<byte[]> doObd(byte[] p, long timeoutMs) throws IOException {
        byte[] raw = Telegram.encode(OBD_FUNCTIONAL, p, Telegram.TESTER, true);
        log.add("tx", Hex.of(raw));
        send(raw);
        List<byte[]> out = new ArrayList<byte[]>();
        long deadline = System.currentTimeMillis() + timeoutMs;
        while (System.currentTimeMillis() < deadline) {
            for (Telegram t : collect(deadline)) {
                if (t.source != Telegram.TESTER && t.data.length > 0 && (t.data[0] & 0xFF) == (p[0] & 0xFF) + 0x40) {
                    out.add(t.data);
                    deadline = Math.min(deadline, System.currentTimeMillis() + 150);
                }
            }
        }
        return out;
    }
}
