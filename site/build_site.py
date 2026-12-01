"""Builds site/public for wrenchlight.tekwagon.com: landing page, online demo, downloads.
Usage: python3 site/build_site.py <path-to-apk> <path-to-mac-zip> <path-to-icon.png>"""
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
             '<meta name="robots" content="noindex, nofollow">\n<link rel="icon" href="/icon.png">\n'
             '<style>body{margin:0}</style>\n</head>\n<body>\n' + demo + '\n</body>\n</html>\n')
open(os.path.join(dist, "demo", "index.html"), "w", encoding="utf-8").write(demo_page)
shutil.copy(os.path.join(here, "landing.html"), os.path.join(dist, "index.html"))
shutil.copy(os.path.join(here, "vercel.json"), os.path.join(dist, "vercel.json"))
open(os.path.join(dist, "robots.txt"), "w").write("User-agent: *\nDisallow: /\n")
apk, mac, icon = sys.argv[1:4]
shutil.copy(apk, os.path.join(dist, "downloads", "Wrenchlight-0.1.apk"))
shutil.copy(mac, os.path.join(dist, "downloads", "wrenchlight-mac-0.1.zip"))
shutil.copy(icon, os.path.join(dist, "icon.png"))
print("built", dist)
