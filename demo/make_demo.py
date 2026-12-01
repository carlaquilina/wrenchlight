"""Builds demo/wrenchlight-demo.html: the real app screens plus a simulated car
that runs entirely in the browser, for trying the app without installing it."""
import os
import re

here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "..", "wrenchlight", "web", "index.html"), encoding="utf-8").read()
mock = open(os.path.join(here, "mock-api.js"), encoding="utf-8").read()

head_style = re.search(r"<style>(.*?)</style>", src, re.S).group(1)
body = re.search(r"<body>(.*)</body>", src, re.S).group(1)

# The page host supplies the document skeleton; add the explicit dark toggle block.
dark = re.search(r":root:not\(\[data-theme=\"light\"\]\) \{(.*?)\}", head_style, re.S).group(1)
head_style += "\n:root[data-theme=\"dark\"] {%s color-scheme: dark; }\n" % dark
head_style = head_style.replace(":root:not([data-theme=\"light\"]) {", ":root:not([data-theme=\"light\"]) { color-scheme: dark;", 1)

banner = ('<div class="demo-note">Online demo with a simulated E70. Install the app on your Mac or Android unit to connect to the car.</div>\n')
head_style += (".demo-note { background: var(--accent); color: var(--accent-ink); font-size: 13px; padding: 7px 20px; }\n"
               "@media (max-width: 760px) { .demo-note { padding-left: 16px; padding-right: 16px; } }\n")

body = body.replace("<script>", "<script>\n" + mock + "\n</script>\n<script>", 1)
body = body.replace('<option value="simulator">Simulator (no car)</option>', '<option value="simulator" selected>Simulator (no car)</option>')

out = "<title>Wrenchlight</title>\n<style>%s</style>\n%s%s" % (head_style, banner, body)
open(os.path.join(here, "wrenchlight-demo.html"), "w", encoding="utf-8").write(out)
print("wrote demo/wrenchlight-demo.html", len(out))
