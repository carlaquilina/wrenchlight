package app.wrenchlight.core;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** ELM327-style adapter. BMW modules via ISO-TP with BMW extended addressing:
 *  tester sends on 0x6F1 with the module address as first byte, module answers on 0x600+addr. */
public final class ElmLink extends TcpLink {
    private static final Pattern HEX = Pattern.compile("^[0-9A-F]+$");
    private static final Pattern MULTI = Pattern.compile("^([0-9A-F]):([0-9A-F]+)$");
    private final byte[] buf = new byte[4096];
    private String mode = "";
    public String version = "";

    public ElmLink(String host, int port, Log log) throws IOException {
        super(host, port, log);
        for (String l : cmd("ATZ", 3000)) if (l.toUpperCase().contains("ELM")) { version = l; break; }
        for (String c : new String[]{"ATE0", "ATL0", "ATS0", "ATSP6", "ATST32"}) cmd(c, 2000);
    }

    public String name() { return "elm327"; }

    public List<String> cmd(String text, long timeoutMs) throws IOException {
        log.add("tx", text);
        send((text + "\r").getBytes("US-ASCII"));
        StringBuilder sb = new StringBuilder();
        long deadline = System.currentTimeMillis() + timeoutMs;
        while (sb.indexOf(">") < 0) {
            int n = recv(buf, deadline);
            if (n == 0) break;
            sb.append(new String(buf, 0, n, "US-ASCII"));
        }
        return lines(sb.toString().replace(">", ""));
    }

    private List<String> lines(String s) {
        List<String> out = new ArrayList<String>();
        for (String l : s.split("[\r\n]+")) {
            l = l.trim();
            if (l.length() > 0) { out.add(l); log.add("rx", l); }
        }
        return out;
    }

    private void setMode(String m, int target) throws IOException {
        if (m.equals(mode)) return;
        if (m.startsWith("bmw")) {
            for (String c : new String[]{"ATCAF0", "ATH1", "ATSH6F1", String.format("ATCRA6%02X", target)}) cmd(c, 2000);
        } else {
            for (String c : new String[]{"ATAR", "ATCAF1", "ATH0", "ATSH7DF"}) cmd(c, 2000);
        }
        mode = m;
    }

    private List<byte[]> frames(List<String> ls) {
        List<byte[]> out = new ArrayList<byte[]>();
        for (String l : ls) {
            String s = l.replace(" ", "").toUpperCase();
            if (!HEX.matcher(s).matches() || s.length() < 5 || s.length() % 2 == 0) continue;
            out.add(Hex.parse(s.substring(3)));
        }
        return out;
    }

    private List<byte[]> sendFrame(byte[] data, long timeoutMs) throws IOException {
        return frames(cmd(Hex.of(data, 0, data.length, ""), timeoutMs));
    }

    protected byte[] doKwp(int target, byte[] p, long timeoutMs) throws IOException {
        setMode("bmw" + target, target);
        int n = p.length;
        List<byte[]> fr;
        if (n <= 6) {
            fr = sendFrame(Hex.concat(Hex.bytes(target, n), p), timeoutMs);
        } else {
            fr = sendFrame(Hex.concat(Hex.bytes(target, 0x10 | (n >> 8), n & 0xFF), Hex.slice(p, 0, 5)), timeoutMs);
            boolean fc = false;
            for (byte[] f : fr) if (f.length >= 2 && ((f[1] & 0xFF) >> 4) == 3) fc = true;
            if (!fc) throw new LinkTimeout(String.format("no flow control from 0x%02X", target));
            int sent = 5, seq = 1;
            while (sent < n) {
                byte[] chunk = Hex.slice(p, sent, sent + 6);
                fr = sendFrame(Hex.concat(Hex.bytes(target, 0x20 | (seq & 0x0F)), chunk), timeoutMs);
                sent += chunk.length; seq++;
            }
        }
        long deadline = System.currentTimeMillis() + timeoutMs;
        while (true) {
            byte[] r = reassemble(target, fr, deadline);
            if (r == null) throw new LinkTimeout(String.format("no answer from 0x%02X", target));
            if (isPending(r, p[0] & 0xFF)) {
                deadline = System.currentTimeMillis() + 5000;
                fr = waitMore(deadline);
                continue;
            }
            return r;
        }
    }

    private List<byte[]> waitMore(long deadline) throws IOException {
        StringBuilder sb = new StringBuilder();
        while (System.currentTimeMillis() < deadline) {
            int n = recv(buf, Math.min(deadline, System.currentTimeMillis() + 500));
            if (n == 0) break;
            sb.append(new String(buf, 0, n, "US-ASCII"));
        }
        return frames(lines(sb.toString().replace(">", "\n")));
    }

    private static List<byte[]> fromTester(List<byte[]> fr) {
        List<byte[]> o = new ArrayList<byte[]>();
        for (byte[] f : fr) if (f.length > 1 && (f[0] & 0xFF) == Telegram.TESTER) o.add(f);
        return o;
    }

    private byte[] reassemble(int target, List<byte[]> fr, long deadline) throws IOException {
        fr = fromTester(fr);
        if (fr.isEmpty()) return null;
        byte[] first = fr.get(0);
        int kind = (first[1] & 0xFF) >> 4;
        if (kind == 0) return Hex.slice(first, 2, 2 + (first[1] & 0x0F));
        if (kind != 1) return null;
        int total = ((first[1] & 0x0F) << 8) | (first[2] & 0xFF);
        byte[] data = Hex.slice(first, 3, first.length);
        List<byte[]> rest = fr.subList(1, fr.size());
        if (data.length < total && rest.isEmpty())
            rest = fromTester(sendFrame(Hex.bytes(target, 0x30, 0, 0), Math.max(500, deadline - System.currentTimeMillis())));
        for (byte[] f : rest) if (((f[1] & 0xFF) >> 4) == 2) data = Hex.concat(data, Hex.slice(f, 2, f.length));
        if (data.length < total) throw new IOException("incomplete multi-frame answer (" + data.length + " of " + total + " bytes)");
        return Hex.slice(data, 0, total);
    }

    protected List<byte[]> doObd(byte[] p, long timeoutMs) throws IOException {
        setMode("obd", 0);
        List<byte[]> out = new ArrayList<byte[]>();
        byte[] multi = new byte[0];
        for (String l : cmd(Hex.of(p, 0, p.length, ""), timeoutMs)) {
            String s = l.replace(" ", "").toUpperCase();
            Matcher m = MULTI.matcher(s);
            if (m.matches()) multi = Hex.concat(multi, Hex.parse(m.group(2)));
            else if (HEX.matcher(s).matches() && s.length() % 2 == 0 && s.length() >= 4) out.add(Hex.parse(s));
        }
        if (multi.length > 0) out.add(multi);
        List<byte[]> res = new ArrayList<byte[]>();
        for (byte[] b : out) if (b.length > 0 && (b[0] & 0xFF) == (p[0] & 0xFF) + 0x40) res.add(b);
        return res;
    }
}
