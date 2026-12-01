"""Save a still picture of every cam into cams/ (used by the Claude version of the page).
Run from the snow-cam-app folder:  python3 tools/save_snapshots.py"""
import json, re, os, datetime, urllib.request, concurrent.futures as cf
html = open("index.html", encoding="utf8").read()
cams = json.loads(re.search(r"/\*CAMS\*/(.*?)/\*CAMS_END\*/", html, re.S).group(1))
srcs = sorted({c[2] for v in cams.values() for c in v})
os.makedirs("cams", exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (snow-cam-app snapshot)"}
def get(s):
    if s.startswith("br:"):
        url, out = "https://player.brownrice.com/snapshot/" + s[3:], "cams/br-" + s[3:] + ".jpg"
    else:
        url, out = "https://cams.opensnow.com/latest/%s/720.webp" % s, "cams/%s.webp" % s
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
            data, ct = r.read(), r.headers.get("Content-Type", "")
        if not ct.startswith("image/"): return s, "not an image"
        open(out, "wb").write(data); return s, None
    except Exception as e: return s, str(e)
with cf.ThreadPoolExecutor(8) as ex: res = list(ex.map(get, srcs))
bad = [(s, e) for s, e in res if e]
json.dump({"time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}, open("cams/snap.json", "w"))
print("saved %d of %d" % (len(srcs) - len(bad), len(srcs)))
for s, e in bad: print("  failed", s, e)
