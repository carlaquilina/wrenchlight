package app.wrenchlight.core;

import java.util.List;

public final class SimLink extends Link {
    private final SimCar car = new SimCar();

    public SimLink(Log log) { super(log); }

    public String name() { return "simulator"; }

    protected byte[] doKwp(int target, byte[] p, long timeoutMs) throws LinkTimeout {
        log.add("tx", Hex.of(Telegram.encode(target, p)));
        byte[] r = car.handleKwp(target, p);
        if (r == null) throw new LinkTimeout(String.format("no answer from 0x%02X", target));
        log.add("rx", Hex.of(Telegram.encode(Telegram.TESTER, r, target, false)));
        return r;
    }

    protected List<byte[]> doObd(byte[] p, long timeoutMs) {
        log.add("tx", "OBD " + Hex.of(p));
        List<byte[]> out = car.handleObd(p);
        for (byte[] b : out) log.add("rx", "OBD " + Hex.of(b));
        return out;
    }
}
