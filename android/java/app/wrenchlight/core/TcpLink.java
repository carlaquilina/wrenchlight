package app.wrenchlight.core;

import java.io.IOException;
import java.io.InputStream;
import java.net.Socket;
import java.net.SocketTimeoutException;

abstract class TcpLink extends Link {
    protected final Socket sock;
    protected final InputStream in;
    protected final String host;
    protected final int port;

    TcpLink(String host, int port, Log log) throws IOException {
        super(log);
        this.host = host; this.port = port;
        try {
            sock = Net.open(host, port, 4000);
        } catch (IOException e) {
            throw new IOException("Could not reach " + host + ":" + port + " (" + e.getMessage() + ")");
        }
        in = sock.getInputStream();
    }

    /** Reads what arrives before the deadline; returns 0 on timeout. */
    protected int recv(byte[] buf, long deadline) throws IOException {
        long left = deadline - System.currentTimeMillis();
        if (left <= 0) return 0;
        sock.setSoTimeout((int) Math.max(1, left));
        try {
            int n = in.read(buf);
            if (n < 0) throw new IOException("adapter closed the connection");
            return n;
        } catch (SocketTimeoutException e) {
            return 0;
        }
    }

    protected void send(byte[] b) throws IOException {
        sock.getOutputStream().write(b);
        sock.getOutputStream().flush();
    }

    public void close() {
        try { sock.close(); } catch (IOException ignored) {}
    }
}
