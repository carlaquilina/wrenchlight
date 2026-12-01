"""Entry point for the Mac app bundle (Wrenchlight.app).

Double-clicking the app starts Wrenchlight in the background and opens it in the browser.
If it is already running, it just opens the browser. It quits by itself 15 minutes after
the last Wrenchlight tab is closed, so there is nothing to stop by hand.
"""
import json
import threading
import time
import urllib.request
import webbrowser

from wrenchlight import server

PORT = 8765
URL = "http://127.0.0.1:%d/" % PORT
IDLE_EXIT = 15 * 60


def already_running() -> bool:
    try:
        with urllib.request.urlopen(URL + "api/hello", timeout=1) as r:
            return json.loads(r.read()).get("app") == "wrenchlight"
    except Exception:  # noqa: BLE001
        return False


def main() -> None:
    if already_running():
        webbrowser.open(URL)
        return
    httpd = server.serve(PORT)
    threading.Thread(target=lambda: server.licence().refresh(), daemon=True).start()
    threading.Timer(0.5, lambda: webbrowser.open(URL)).start()

    def watchdog():
        while True:
            time.sleep(30)
            if time.monotonic() - server.LAST_REQUEST > IDLE_EXIT:
                httpd.shutdown()
                return
    threading.Thread(target=watchdog, daemon=True).start()
    httpd.serve_forever()


if __name__ == "__main__":
    main()
