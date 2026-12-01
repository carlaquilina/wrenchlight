package app.wrenchlight.core;

import java.io.IOException;
import java.util.List;

/** A way of talking to the car. Every request passes the read-only guard. */
public abstract class Link {
    public interface Log { void add(String dir, String text); }

    public static final int CLEAR_SERVICE = 0x14;
    public static final int OBD_FUNCTIONAL = 0x33;

    public static class GuardException extends IOException {
        public GuardException(String m) { super(m); }
    }

    public static class LinkTimeout extends IOException {
        public LinkTimeout(String m) { super(m); }
    }

    protected final Log log;

    protected Link(Log log) {
        this.log = log != null ? log : new Log() { public void add(String d, String t) {} };
    }

    public abstract String name();

    static boolean readOnlyService(int sid) {
        return sid == 0x1A || sid == 0x18 || sid == 0x17 || sid == 0x21 || sid == 0x22 || sid == 0x3E;
    }

    public final synchronized byte[] kwp(int target, byte[] payload, long timeoutMs, boolean allowClear) throws IOException {
        int sid = payload[0] & 0xFF;
        if (!readOnlyService(sid) && !(sid == CLEAR_SERVICE && allowClear))
            throw new GuardException(String.format("Service 0x%02X blocked by read-only guard", sid));
        return doKwp(target, payload, timeoutMs);
    }

    public final synchronized List<byte[]> obd(byte[] payload, long timeoutMs) throws IOException {
        int mode = payload[0] & 0xFF;
        if (mode != 0x01 && mode != 0x03 && mode != 0x06 && mode != 0x07 && mode != 0x09)
            throw new GuardException(String.format("OBD mode 0x%02X blocked by read-only guard", mode));
        return doObd(payload, timeoutMs);
    }

    public void close() {}

    protected abstract byte[] doKwp(int target, byte[] payload, long timeoutMs) throws IOException;

    protected abstract List<byte[]> doObd(byte[] payload, long timeoutMs) throws IOException;

    /** A reply to service sid: positive (sid + 0x40) or negative (7F sid ..), as in KWP2000. */
    static boolean answers(byte[] r, int sid) {
        if (r.length == 0) return false;
        if ((r[0] & 0xFF) == 0x7F) return r.length >= 2 && (r[1] & 0xFF) == sid;
        return (r[0] & 0xFF) == ((sid + 0x40) & 0xFF);
    }

    static boolean isPending(byte[] r, int sid) {
        return r.length >= 3 && (r[0] & 0xFF) == 0x7F && (r[1] & 0xFF) == sid && (r[2] & 0xFF) == 0x78;
    }
}
