package app.wrenchlight.core;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;

/** Opens sockets to the adapter. On Android, a binder routes them over WiFi
 *  even when the WiFi network has no internet. */
public final class Net {
    public interface Binder { void bind(Socket s); }

    public static volatile Binder binder;

    private Net() {}

    public static Socket open(String host, int port, int timeoutMs) throws IOException {
        Socket s = new Socket();
        Binder b = binder;
        if (b != null) b.bind(s);
        s.connect(new InetSocketAddress(host, port), timeoutMs);
        s.setTcpNoDelay(true);
        return s;
    }
}
