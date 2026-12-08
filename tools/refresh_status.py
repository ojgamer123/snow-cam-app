"""Updates which runs are open / groomed on the trail map (runs/<id>.json), plus 'open since' history.

Sources:
  * automatic (fetched here): MtnPowder feed (Winter Park, Steamboat, A-Basin) and the Powdr API (Copper, Eldora)
  * hand-checked: tools/manual_status.json (Vail Resorts sites, Aspen Snowmass and others block automatic reading)

Run:  python3 tools/refresh_status.py            (auto resorts fetched, manual ones re-applied)
      python3 tools/refresh_status.py --offline  (no fetching; just re-apply what is saved)
Used daily by .github/workflows/refresh-runs.yml.
"""
import json, os, re, sys, unicodedata, urllib.request, datetime

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
RUNS = os.path.join(ROOT, "runs")
AUTO_FILE = os.path.join(HERE, "auto_status.json")
HIST_FILE = os.path.join(RUNS, "history.json")
MTNPOWDER = {"winter-park": 5, "steamboat": 6, "a-basin": 93}
POWDR = {"copper": "https://api.coppercolorado.com/api/v1/dor/drupal/trails", "eldora": "https://api.eldora.com/api/v1/dor/drupal/trails"}
UA = {"User-Agent": "Mozilla/5.0 (snow-cam-app trail map)"}
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-7))).date().isoformat()


def get(url):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40))


def mtnpowder(rid, i):
    d = get(f"https://mtnpowder.com/feed?resortId={i}")
    t = [x for a in d.get("MountainAreas", []) for x in a.get("Trails", [])]
    if not t:
        raise ValueError("no trails in feed")
    yes = lambda v: str(v).lower() == "yes"
    e = {"d": d["LastUpdate"][:10], "src": "resort feed via mtnpowder.com", "n": len(t), "open": [], "part": [], "gr": [], "since": {}, "f": {}}
    for x in t:
        st = x.get("StatusEnglish", "")
        n = x["Name"]
        if st == "open": e["open"].append(n)
        elif st in ("lower_open", "open_ski_school_only"): e["part"].append(n)
        else: continue
        if yes(x.get("Grooming")): e["gr"].append(n)
        if x.get("UpdateDate"): e["since"][n] = x["UpdateDate"][:10]
        f = [k for k, v in (("moguls", x.get("Moguls")), ("glades", x.get("Glades")), ("park", x.get("TerrainParkOnRun")), ("snowmaking", x.get("SnowMaking"))) if yes(v)]
        if f: e["f"][n] = f
    return e


def powdr(rid, url):
    d = get(url)
    t = [x for x in d if x.get("type") in ("alpine_trail", "terrain_park_trail") and x.get("include", True)]
    if not t:
        raise ValueError("no trails in feed")
    e = {"d": TODAY, "src": url.split("/")[2].replace("api.", "") + " data feed", "n": len(t), "open": [], "part": [], "gr": [], "since": {}, "f": {}}
    for x in t:
        if x.get("status") != "open": continue
        n = x["name"]; e["open"].append(n)
        if x.get("groom_status") == "groomed": e["gr"].append(n)
        p = x.get("properties") or {}
        f = [k for k, v in (("glades", p.get("gladed_trail")), ("park", p.get("terrain_parks") or x.get("type") == "terrain_park_trail"), ("snowmaking", p.get("snowmaking"))) if v]
        if f: e["f"][n] = f
    return e


def norm(s):
    s = unicodedata.normalize("NFKD", s).replace("’", "'").lower()
    s = re.sub(r"\((formerly[^)]*|glades?|beginner|lessons only|ski school only)\)", "", s)
    s = re.sub(r"\((l|lower)\)", " lower ", s); s = re.sub(r"\((u|upper)\)", " upper ", s); s = re.sub(r"\((m|middle)\)", " middle ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    w = s.split()
    sec = tuple(sorted(x for x in w if x in ("lower", "upper", "middle")))
    base = " ".join(x for x in w if x not in ("lower", "upper", "middle", "the", "run", "trail"))
    return base, sec


def apply(rid, o, hist):
    f = os.path.join(RUNS, rid + ".json")
    if not os.path.exists(f): return None
    r = json.load(open(f))
    osm, bases = {}, {}
    for i, x in enumerate(r["runs"]):
        for k in ("o", "gr", "f", "since"): x.pop(k, None)
        if "n" in x:
            osm.setdefault(norm(x["n"]), []).append(i)
    for (b, s), ids in osm.items(): bases.setdefault(b, []).extend(ids)

    def find(nm):
        b, s = norm(nm)
        if (b, s) in osm: return osm[(b, s)]
        if s and (b, ()) in osm: return osm[(b, ())]
        if not s and b in bases: return bases[b]
        return None

    names = o.get("open", []) + o.get("part", [])
    h = hist.setdefault(rid, {})
    for k in list(h):
        if k not in names: del h[k]          # closed again: forget
    for nm in names:
        src = (o.get("since") or {}).get(nm)
        h[nm] = min(x for x in (h.get(nm), src or o.get("d") or TODAY) if x)
    gr = set(o.get("gr", [])); miss = []
    for nm in names:
        ids = find(nm)
        if ids is None: miss.append(nm); continue
        for i in ids:
            x = r["runs"][i]; x["o"] = 1
            if nm in gr: x["gr"] = 1
            if nm in (o.get("f") or {}): x["f"] = sorted(set(x.get("f", [])) | set(o["f"][nm]))
            x["since"] = min(x.get("since", h[nm]), h[nm])
    if o.get("all"):
        for x in r["runs"]: x["o"] = 1
    st = {"d": o.get("d", TODAY), "src": o.get("src", ""), "open": (o["n"] if o.get("all") else len(names)), "n": o.get("n", 0), "auto": bool(o.get("_auto"))}
    if "gr" in o: st["groomed"] = len(gr)
    for k in ("closed", "all", "countOnly"):
        if k in o: st[k] = o[k]
    if miss: st["unmapped"] = miss
    r["status"] = st
    json.dump(r, open(f, "w"), separators=(",", ":"))
    return len(names), len(miss)


def main():
    offline = "--offline" in sys.argv
    manual = {k: v for k, v in json.load(open(os.path.join(HERE, "manual_status.json"))).items() if not k.startswith("_")}
    auto = json.load(open(AUTO_FILE)) if os.path.exists(AUTO_FILE) else {}
    if not offline:
        for rid, i in MTNPOWDER.items():
            try: auto[rid] = mtnpowder(rid, i)
            except Exception as e: print("  could not read", rid, e)
        for rid, u in POWDR.items():
            try: auto[rid] = powdr(rid, u)
            except Exception as e: print("  could not read", rid, e)
        json.dump(auto, open(AUTO_FILE, "w"), indent=1, ensure_ascii=False)
    hist = json.load(open(HIST_FILE)) if os.path.exists(HIST_FILE) else {}
    for rid, o in list(manual.items()) + [(k, {**v, "_auto": True}) for k, v in auto.items()]:
        res = apply(rid, o, hist)
        if res: print(f"{rid:16} {res[0]:3} open, {res[1]} not on map")
    json.dump(hist, open(HIST_FILE, "w"), separators=(",", ":"), ensure_ascii=False)
    # index for the statewide view
    idx = {}
    for fn in sorted(os.listdir(RUNS)):
        if not fn.endswith(".json") or fn in ("index.json", "history.json"): continue
        r = json.load(open(os.path.join(RUNS, fn))); b = r["bbox"]
        e = {"c": [round((b[1] + b[3]) / 2, 4), round((b[0] + b[2]) / 2, 4)], "b": [round(x, 4) for x in b], "runs": len(r["runs"])}
        if "status" in r: e["s"] = {k: v for k, v in r["status"].items() if k != "unmapped"}
        idx[fn[:-5]] = e
    json.dump(idx, open(os.path.join(RUNS, "index.json"), "w"), separators=(",", ":"))


if __name__ == "__main__":
    main()
