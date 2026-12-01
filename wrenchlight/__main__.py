"""Start Wrenchlight: python3 -m wrenchlight [--port 8765] [--no-browser]"""
import argparse
import threading
import webbrowser

from .server import licence, serve


def main() -> None:
    ap = argparse.ArgumentParser(prog="wrenchlight")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    httpd = serve(a.port)
    url = "http://127.0.0.1:%d/" % a.port
    print("Wrenchlight running at %s  (press Ctrl+C to quit)" % url)
    # refresh the licence pass in the background when it is over a week old (silent if offline)
    threading.Thread(target=lambda: licence().refresh(), daemon=True).start()
    if not a.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nBye")


if __name__ == "__main__":
    main()
