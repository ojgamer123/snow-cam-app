"""Puts cam points into runs/<id>.json ('cams': [{id, n, s (snow stake), ll}]) from tools/cam_spots.json.
Run: python3 tools/build_cams.py tools/osm_places.json   (places = [[name,lng,lat,kind],...] from OpenStreetMap)"""
import json, math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
SPOTS = json.load(open(os.path.join(HERE, "cam_spots.json")))
POIS = json.load(open(sys.argv[1]))
html = open(os.path.join(ROOT, "index.html")).read()
i = html.index("const CAMS=/*CAMS*/") + len("const CAMS=/*CAMS*/")
CAMS, _ = json.JSONDecoder().raw_decode(html[i:])

def along(g, f):
    d = [0]
    for a, b in zip(g, g[1:]): d.append(d[-1] + math.dist(a, b))
    t = d[-1] * f
    for k in range(1, len(g)):
        if d[k] >= t:
            u = (t - d[k-1]) / ((d[k] - d[k-1]) or 1)
            return [g[k-1][0] + (g[k][0]-g[k-1][0])*u, g[k-1][1] + (g[k][1]-g[k-1][1])*u]
    return g[-1]

for rid, cams in CAMS.items():
    f = os.path.join(ROOT, "runs", rid + ".json")
    if not os.path.exists(f): continue
    r = json.load(open(f)); spots = SPOTS.get(rid, [])
    b = r["bbox"]; cx, cy = (b[0]+b[2])/2, (b[1]+b[3])/2
    out, used = [], []
    for k, c in enumerate(cams):
        sp = spots[k] if k < len(spots) else None
        ll = None
        if sp and sp[0] == "ll": ll = sp[1:3]
        elif sp and sp[0] == "lift":
            ls = [l for l in r["lifts"] if l.get("n") == sp[1]]
            if ls: ll = along(ls[0]["g"], sp[2])
        elif sp and sp[0] == "poi":
            ps = [p for p in POIS if p[0] == sp[1]]
            ps.sort(key=lambda p: math.dist((p[1], p[2]), (cx, cy)))
            if ps: ll = ps[0][1:3]
        if not ll:
            if sp: print("  NOT FOUND", rid, c[0], sp)
            continue
        while any(math.dist(ll, u) < 0.0004 for u in used): ll = [ll[0] + 0.0005, ll[1]]
        used.append(ll)
        out.append({"id": c[2] if len(c) > 2 else None, "n": c[0], "s": c[1], "ll": [round(ll[0], 5), round(ll[1], 5)]})
    r["cams"] = out
    json.dump(r, open(f, "w"), separators=(",", ":"))
    print(f"{rid:16} {len(out)}/{len(cams)} cams placed")
