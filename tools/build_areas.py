"""Adds camera views to runs/<id>.json so the 3D map faces uphill (lifts at the bottom).

For every resort: 'view' (default), plus from tools/areas.json: 'sides' (buttons) and
'areas' (clickable zones). Each view has b = bbox [w,s,e,n] and br = bearing in degrees
(the uphill direction, worked out from the lifts, which OpenStreetMap draws bottom-to-top).
A run belongs to an area when the lift nearest to it is one of the area's lifts.

Run:  python3 tools/build_areas.py
"""
import json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CFG = json.load(open(os.path.join(HERE, "areas.json")))


def proj(lat0):
    k = math.cos(math.radians(lat0)) * 111320
    return lambda p: (p[0] * k, p[1] * 110540)


def seg_dist(p, a, b):
    ax, ay = a; bx, by = b; px, py = p
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def line_dist(p, line):
    return min(seg_dist(p, line[i], line[i + 1]) for i in range(len(line) - 1)) if len(line) > 1 else math.hypot(p[0] - line[0][0], p[1] - line[0][1])


def bearing(lifts, P):
    """Length-weighted average bottom-to-top direction of the lifts, as a compass bearing."""
    sx = sy = 0
    for l in lifts:
        a, b = P(l["g"][0]), P(l["g"][-1])
        sx += b[0] - a[0]; sy += b[1] - a[1]
    if not sx and not sy:
        return 0
    return round(math.degrees(math.atan2(sx, sy)) % 360)


def bbox(pts):
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return [round(min(xs), 5), round(min(ys), 5), round(max(xs), 5), round(max(ys), 5)]


def hull(pts):
    pts = sorted(set(map(tuple, pts)))
    if len(pts) < 3:
        return [list(p) for p in pts]
    cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0: lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0: up.pop()
        up.append(p)
    h = lo[:-1] + up[:-1]
    return [list(p) for p in h]


def build(rid):
    f = os.path.join(ROOT, "runs", rid + ".json")
    r = json.load(open(f))
    for k in ("view", "sides", "areas"):
        r.pop(k, None)
    for x in r["runs"]:
        x.pop("p", None); x.pop("ar", None)
    lifts = [l for l in r["lifts"] if len(l["g"]) > 1]
    P = proj((r["bbox"][1] + r["bbox"][3]) / 2)
    big = [l for l in lifts if math.dist(P(l["g"][0]), P(l["g"][-1])) > 150] or lifts
    r["view"] = {"b": r["bbox"], "br": bearing(big, P) if big else 0}
    cfg = CFG.get(rid)
    if not cfg or not lifts:
        json.dump(r, open(f, "w"), separators=(",", ":"))
        return "no areas"
    # nearest lift for every run (top point and middle of the run, which OSM draws downhill)
    PL = [[P(p) for p in l["g"]] for l in lifts]
    for x in r["runs"]:
        g = [P(p) for p in x["g"]]
        probe = [g[0], g[len(g) // 4]]
        best = min(range(len(lifts)), key=lambda i: min(line_dist(q, PL[i]) for q in probe))
        x["p"] = best
    names = {}
    for i, l in enumerate(lifts):
        names.setdefault(l.get("n"), []).append(i)
    areas, missing = [], []
    for an, lnames in cfg["areas"].items():
        idx = [i for n in lnames for i in names.get(n, [])]
        miss = [n for n in lnames if n not in names]
        missing += miss
        if not idx:
            continue
        al = [lifts[i] for i in idx]
        pts = [p for l in al for p in l["g"]] + [p for x in r["runs"] if x.get("p") in idx for p in x["g"][:max(2, round(len(x["g"]) * .6))]]
        hb = hull(pts)
        lab = [sum(p[0] for p in hb) / len(hb), sum(p[1] for p in hb) / len(hb)]
        areas.append({"n": an, "b": bbox(pts), "br": bearing(al, P), "h": [[round(a, 5), round(b, 5)] for a, b in hb], "c": [round(lab[0], 5), round(lab[1], 5)], "_pts": pts, "_l": al, "_idx": set(idx)})
    for x in r["runs"]:
        x.pop("ar", None)
        for ai, a in enumerate(areas):
            if x.get("p") in a["_idx"]:
                x["ar"] = ai
                break
        x.pop("p", None)
    sides = []
    for sn, anames in cfg.get("sides", {}).items():
        sa = [a for a in areas if a["n"] in anames]
        if not sa:
            continue
        for a in sa:
            a["s"] = len(sides)
        pts = [p for a in sa for p in a["_pts"]]
        sides.append({"n": sn, "b": bbox(pts), "br": bearing([l for a in sa for l in a["_l"]], P)})
    for a in areas:
        a.pop("_pts"); a.pop("_l"); a.pop("_idx")
    r["areas"] = areas
    if sides:
        r["sides"] = sides
        r["view"] = {"b": sides[0]["b"], "br": sides[0]["br"]}
    json.dump(r, open(f, "w"), separators=(",", ":"))
    return f"view {r['view']['br']}°, {len(areas)} areas" + (f", sides {[(s['n'], s['br']) for s in sides]}" if sides else "") + (f"  MISSING LIFTS {missing}" if missing else "")


if __name__ == "__main__":
    ids = sys.argv[1:] or sorted(n[:-5] for n in os.listdir(os.path.join(ROOT, "runs")) if n.endswith(".json") and n != "index.json")
    for rid in ids:
        print(f"{rid:16} {build(rid)}")
