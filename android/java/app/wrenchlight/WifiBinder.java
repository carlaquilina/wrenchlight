package app.wrenchlight;

import android.content.Context;
import app.wrenchlight.core.Net;
import java.lang.reflect.Method;
import java.net.Socket;

/** Sends adapter traffic over WiFi even when Android prefers another network
 *  because the adapter's WiFi has no internet. Uses API 23 calls by reflection. */
final class WifiBinder implements Net.Binder {
    private static final int TRANSPORT_WIFI = 1;
    private final Object cm;

    WifiBinder(Context c) { cm = c.getSystemService("connectivity"); }

    public void bind(Socket s) {
        try {
            Object[] nets = (Object[]) cm.getClass().getMethod("getAllNetworks").invoke(cm);
            if (nets == null) return;
            for (Object n : nets) {
                Method caps = cm.getClass().getMethod("getNetworkCapabilities", n.getClass());
                Object nc = caps.invoke(cm, n);
                if (nc == null) continue;
                Boolean wifi = (Boolean) nc.getClass().getMethod("hasTransport", int.class).invoke(nc, TRANSPORT_WIFI);
                if (wifi != null && wifi) {
                    n.getClass().getMethod("bindSocket", Socket.class).invoke(n, s);
                    return;
                }
            }
        } catch (Throwable ignored) {
            // fall back to the default route
        }
    }
}
