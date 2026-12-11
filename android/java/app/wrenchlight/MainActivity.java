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
        web.setWebViewClient(new WebViewClient() {
            // Links that leave the app (looking a fault code up, buying a key) open in the normal browser.
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                android.net.Uri u = android.net.Uri.parse(url);
                if ("127.0.0.1".equals(u.getHost()) || "localhost".equals(u.getHost())) return false;
                try {
                    startActivity(new android.content.Intent(android.content.Intent.ACTION_VIEW, u));
                } catch (Exception e) {
                    toast("No browser found to open the link");
                }
                return true;
            }
        });
        web.addJavascriptInterface(new Bridge(), "WrenchlightAndroid");
        web.setWebChromeClient(new WebChromeClient()); // shows the confirm() on the Licence button
        web.loadUrl(startUrl(getIntent()));
        setContentView(web);
        // onResume, which always follows, starts the update checks.
    }

    // Carl wants new versions picked up within minutes: check now, then every 5 minutes while open.
    private final android.os.Handler ticker = new android.os.Handler(android.os.Looper.getMainLooper());
    private final Runnable updates = new Runnable() { public void run() {
        Updater.checkInBackground(MainActivity.this, new Updater.Busy() {
            public boolean busy() { return server != null && server.isConnected(); }
        });
        ticker.removeCallbacks(this);
        ticker.postDelayed(this, 5 * 60 * 1000L);
    }};

    @Override
    protected void onResume() {
        super.onResume();
        ticker.removeCallbacks(updates);
        ticker.postDelayed(updates, 2000L);  // coming back to the app checks again
    }

    @Override
    protected void onPause() {
        super.onPause();
        ticker.removeCallbacks(updates);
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

    private void toast(final String msg) {
        runOnUiThread(new Runnable() { public void run() { android.widget.Toast.makeText(MainActivity.this, msg, android.widget.Toast.LENGTH_LONG).show(); } });
    }

    /** Export for saved scan reports: the system print dialog (Save as PDF) and the share sheet. */
    final class Bridge {
        @android.webkit.JavascriptInterface
        public void print(final String title) {
            runOnUiThread(new Runnable() { public void run() {
                try {
                    // Called by name: the build's android.jar predates the print framework (API 19/21).
                    Object pm = getSystemService("print");
                    Object adapter = WebView.class.getMethod("createPrintDocumentAdapter", String.class).invoke(web, title);
                    pm.getClass().getMethod("print", String.class, Class.forName("android.print.PrintDocumentAdapter"),
                        Class.forName("android.print.PrintAttributes")).invoke(pm, title, adapter, null);
                } catch (Throwable t) {
                    toast("Printing isn't available on this device. Use Export text instead.");
                }
            } });
        }

        @android.webkit.JavascriptInterface
        public void share(final String name, final String text) {
            runOnUiThread(new Runnable() { public void run() {
                try {
                    android.content.Intent i = new android.content.Intent(android.content.Intent.ACTION_SEND);
                    i.setType("text/plain");
                    i.putExtra(android.content.Intent.EXTRA_SUBJECT, name);
                    i.putExtra(android.content.Intent.EXTRA_TEXT, text);
                    startActivity(android.content.Intent.createChooser(i, "Export scan report"));
                } catch (Exception e) {
                    toast("No app found to share the report with");
                }
            } });
        }
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }
}
