"""Builds site/public for wrenchlight.tekwagon.com: landing page, online demo, downloads.
Usage: python3 site/build_site.py <path-to-apk> <mac-arm64-zip> <mac-x86_64-zip>"""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.dirname(here)
sys.path.insert(0, root)
from wrenchlight import __version__  # noqa: E402

VER = ".".join(__version__.split(".")[:2])  # download names use major.minor
SITE = "https://wrenchlight.tekwagon.com"
# The update manifest is signed so the apps only install builds signed with our key, even if the
# website were tampered with. The private key stays out of git (project files, private/).
UPDATE_KEY = os.environ.get("UPDATE_KEY")
if not UPDATE_KEY or not os.path.exists(UPDATE_KEY):
    sys.exit("Set UPDATE_KEY to the update signing key (private/update-signing-key.pem) to sign the update manifest.")


def page(name):
    return open(os.path.join(here, name), encoding="utf-8").read().replace("{{VER}}", VER)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
dist = os.path.join(here, "public")
shutil.rmtree(dist, ignore_errors=True)
os.makedirs(os.path.join(dist, "demo"))
os.makedirs(os.path.join(dist, "downloads"))

subprocess.check_call([sys.executable, os.path.join(root, "demo", "make_demo.py")])
demo = open(os.path.join(root, "demo", "wrenchlight-demo.html"), encoding="utf-8").read()
demo_page = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
             '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
             '<meta name="robots" content="noindex, nofollow">\n<link rel="icon" href="/icon.svg">\n'
             '<style>body{margin:0}</style>\n</head>\n<body>\n' + demo + '\n</body>\n</html>\n')
open(os.path.join(dist, "demo", "index.html"), "w", encoding="utf-8").write(demo_page)
open(os.path.join(dist, "index.html"), "w", encoding="utf-8").write(page("landing.html"))
os.makedirs(os.path.join(dist, "setup"))
open(os.path.join(dist, "setup", "index.html"), "w", encoding="utf-8").write(page("setup.html"))
shutil.copy(os.path.join(here, "vercel.json"), os.path.join(dist, "vercel.json"))
open(os.path.join(dist, "robots.txt"), "w").write("User-agent: *\nDisallow: /\n")
# Downloads are public: both apps refuse to work without an activated licence key.
apk, mac_arm, mac_intel = sys.argv[1], sys.argv[2], sys.argv[3]
files = {"android": ("wrenchlight-android-%s.apk" % VER, apk),
         "arm64": ("wrenchlight-mac-%s-arm64.zip" % VER, mac_arm),
         "x86_64": ("wrenchlight-mac-%s-x86_64.zip" % VER, mac_intel)}
for name, src in files.values():
    shutil.copy(src, os.path.join(dist, "downloads", name))


def entry(key):
    name, src = files[key]
    return {"url": "%s/downloads/%s" % (SITE, name), "sha256": sha256(src)}


manifest = {"version": __version__, "android": entry("android"),
            "mac": {"arm64": entry("arm64"), "x86_64": entry("x86_64")}}
os.makedirs(os.path.join(dist, "updates"))
body = json.dumps(manifest, indent=2).encode()
open(os.path.join(dist, "updates", "latest.json"), "wb").write(body)
sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", UPDATE_KEY], input=body, capture_output=True, check=True).stdout
open(os.path.join(dist, "updates", "latest.json.sig"), "w").write(base64.b64encode(sig).decode() + "\n")
shutil.copytree(os.path.join(here, "api"), os.path.join(dist, "api"))
shutil.copy(os.path.join(here, "icon.svg"), os.path.join(dist, "icon.svg"))
print("built", dist)
