"""Builds site/public for wrenchlight.tekwagon.com: landing page, online demo, downloads.
Usage: python3 site/build_site.py <path-to-apk> <mac-arm64-zip> <mac-x86_64-zip>"""
import os
import shutil
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.dirname(here)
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
shutil.copy(os.path.join(here, "landing.html"), os.path.join(dist, "index.html"))
os.makedirs(os.path.join(dist, "setup"))
shutil.copy(os.path.join(here, "setup.html"), os.path.join(dist, "setup", "index.html"))
shutil.copy(os.path.join(here, "vercel.json"), os.path.join(dist, "vercel.json"))
open(os.path.join(dist, "robots.txt"), "w").write("User-agent: *\nDisallow: /\n")
# Downloads are public: both apps refuse to work without an activated licence key.
apk, mac_arm, mac_intel = sys.argv[1], sys.argv[2], sys.argv[3]
shutil.copy(apk, os.path.join(dist, "downloads", "wrenchlight-android-0.3.apk"))
shutil.copy(mac_arm, os.path.join(dist, "downloads", "wrenchlight-mac-0.3-arm64.zip"))
shutil.copy(mac_intel, os.path.join(dist, "downloads", "wrenchlight-mac-0.3-x86_64.zip"))
shutil.copytree(os.path.join(here, "api"), os.path.join(dist, "api"))
shutil.copy(os.path.join(here, "icon.svg"), os.path.join(dist, "icon.svg"))
print("built", dist)
