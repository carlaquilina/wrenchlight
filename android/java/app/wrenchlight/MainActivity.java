package app.wrenchlight;

import android.app.Activity;
import android.os.Bundle;
import android.view.WindowManager;
import android.provider.Settings;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import app.wrenchlight.core.ApiServer;
import app.wrenchlight.core.Licence;
import app.wrenchlight.core.Net;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;

/** Hosts the engine on 127.0.0.1 and shows the same screens as the Mac version in a WebView. */
public class MainActivity extends Activity {
    private static ApiServer server;
    private static int port;
    private WebView web;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        Net.binder = new WifiBinder(this);
        try {
            startServer();
        } catch (IOException e) {
            android.widget.TextView t = new android.widget.TextView(this);
            t.setText("Wrenchlight could not start: " + e.getMessage());
            setContentView(t);
            return;
        }
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        web.setWebViewClient(new WebViewClient());
        web.setWebChromeClient(new WebChromeClient()); // shows the confirm() on the Licence button
        web.loadUrl(startUrl(getIntent()));
        setContentView(web);
        Updater.checkInBackground(this, new Updater.Busy() {
            public boolean busy() { return server != null && server.isConnected(); }
        });
    }

    /** The website's setup page opens wrenchlight://open?key=XXXX; the key is handed to the screen to activate. */
    private static String startUrl(android.content.Intent intent) {
        String url = "http://127.0.0.1:" + port + "/";
        android.net.Uri data = intent == null ? null : intent.getData();
        String key = data == null ? null : data.getQueryParameter("key");
        if (key != null && key.matches("[A-Za-z0-9_-]{8,100}")) url += "#key=" + key;
        return url;
    }

    @Override
    protected void onNewIntent(android.content.Intent intent) {
        super.onNewIntent(intent);
        if (web != null && intent != null && intent.getData() != null) web.loadUrl(startUrl(intent));
    }

    private synchronized void startServer() throws IOException {
        if (server != null) return;
        File dir = getExternalFilesDir(null);
        if (dir == null) dir = getFilesDir();
        final android.content.res.AssetManager am = getAssets();
        String raw = Settings.Secure.getString(getContentResolver(), Settings.Secure.ANDROID_ID);
        final Licence lic = new Licence(new File(getFilesDir(), "licence.json"), Licence.deviceId(raw == null ? "unknown" : raw));
        server = new ApiServer(new ApiServer.Assets() {
            public InputStream open(String name) throws IOException { return am.open(name); }
        }, dir, lic);
        server.deviceName = (android.os.Build.MANUFACTURER + " " + android.os.Build.MODEL).trim();
        Thread t = new Thread(new Runnable() { public void run() { lic.refresh(false); } });
        t.setDaemon(true);
        t.start();
        try {
            port = server.start(8765);
        } catch (IOException busy) {
            port = server.start(0);
        }
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }
}
