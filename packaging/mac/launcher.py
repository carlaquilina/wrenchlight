"""Entry point for the Mac app bundle (Wrenchlight.app).

Double-clicking the app starts Wrenchlight in the background and opens it in the browser.
If it is already running, it just opens the browser. It quits by itself 15 minutes after
the last Wrenchlight tab is closed, so there is nothing to stop by hand.
"""
import json
import sys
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


def check_online() -> int:
    """For the build check: can the bundled app make an HTTPS call to the licence server?"""
    from wrenchlight import licence
    try:
        licence._post("/api/check", {"key": "WRENCH-SELFTEST-0000"})
    except licence.LicenceError as e:
        msg = str(e)
        if "reach" in msg or "secure connection" in msg:
            print("FAIL", msg)
            return 1
        print("OK (server answered: %s)" % msg)
        return 0
    print("OK")
    return 0


def engine_only() -> None:
    """Run inside the native app: serve the screens and API, no browser, no idle timer.
    Exits when the app goes away (its pipe on our stdin closes)."""
    httpd = server.serve(PORT)
    threading.Thread(target=lambda: server.licence().refresh(), daemon=True).start()

    def watch_parent():
        try:
            while sys.stdin.read(1024):
                pass
        except Exception:  # noqa: BLE001
            pass
        httpd.shutdown()
    threading.Thread(target=watch_parent, daemon=True).start()
    httpd.serve_forever()


def main() -> None:
    if "--check-online" in sys.argv:
        sys.exit(check_online())
    if "--engine" in sys.argv:
        return engine_only()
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
