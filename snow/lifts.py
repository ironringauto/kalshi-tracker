"""Official lift + run status, straight from each resort's own feed or website.

fetch_all(log) -> {resort_id: {"lifts":[{n,s,t}], "runs":[{n,s,d}], "updated", "src", "link"}}
  status s: "open" | "hold" (on hold / delayed) | "sched" (scheduled to run, usually next day) | "closed"
build_status_file(out_dir, data, log) writes lifts.json for the page: counts, per-lift lists and
  per-feature status for the trail maps (matched by name to OpenSkiMap geometry in trailmaps/).
"""
import json, os, re, time, difflib, unicodedata, urllib.request, gzip
from datetime import datetime, timezone

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
HERE = os.path.dirname(os.path.abspath(__file__))


def http(u, timeout=30):
    req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Encoding": "gzip", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        b = r.read()
        if r.headers.get("Content-Encoding") == "gzip" or b[:2] == b"\x1f\x8b":
            b = gzip.decompress(b)
    return b.decode("utf-8", "replace")


def jget(u):
    return json.loads(http(u))


def norm_status(s):
    s = (s or "").strip().lower().replace("_", " ")
    if s.startswith("open") or s in ("o", "yes", "true", "running", "operating", "day open"):
        return "open"
    if any(k in s for k in ("schedul", "expected", "anticipat", "forecast")):
        return "sched"
    if any(k in s for k in ("hold", "delay", "standby", "wind", "patrol")):
        return "hold"
    return "closed"


def soup(u):
    from bs4 import BeautifulSoup
    return BeautifulSoup(http(u), "html.parser")


def _t(el):
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


# ---------- per-platform fetchers ----------

def powdr(host):  # Snowbird, Copper, Eldora
    L = jget(f"https://api.{host}/api/v1/dor/drupal/lifts")
    T = jget(f"https://api.{host}/api/v1/dor/drupal/trails")
    lifts = [{"n": l["name"], "s": norm_status(l.get("status")), "t": l.get("type") or ""}
             for l in L if l.get("season") in ("winter", "all", None) and l.get("include", True) is not False]
    runs = [{"n": t["name"], "s": norm_status(t.get("status")), "d": t.get("difficulty") or "",
             "g": t.get("groom_status") == "groomed", "p": t.get("type") == "terrain_park_trail"}
            for t in T if t.get("type") in ("alpine_trail", "terrain_park_trail") and t.get("include", True)]
    up = max([l.get("updated") or 0 for l in L] + [t.get("updated") or 0 for t in T])
    return lifts, runs, datetime.fromtimestamp(up, timezone.utc).isoformat() if up else None


def mtnpowder(rid):  # Alterra: Solitude, Winter Park, A-Basin, Steamboat, Palisades, Mammoth
    d = jget(f"https://mtnpowder.com/feed?resortId={rid}")
    lifts, runs = [], []
    for a in d.get("MountainAreas") or []:
        for l in a.get("Lifts") or []:
            lifts.append({"n": l["Name"], "s": norm_status(l.get("StatusEnglish") or l.get("Status")), "t": l.get("LiftType") or ""})
        for t in a.get("Trails") or []:
            if t.get("Nordic") == "Yes" or (t.get("Difficulty") or "") in ("Snowshoe", "Uphill Access") or a.get("Name") == "Uphill Travel":
                continue
            runs.append({"n": t["Name"], "s": norm_status(t.get("StatusEnglish") or t.get("Status")), "d": t.get("Difficulty") or "",
                         "g": t.get("Grooming") == "Yes", "p": (t.get("TerrainParkOnRun") == "Yes")})
    up = None
    try:
        up = datetime.strptime(d["LastUpdate"], "%Y-%m-%dT%H:%M:%S%z").isoformat()
    except Exception:
        pass
    return lifts, runs, up


def boyne(code):  # Brighton
    base = "https://apim-marketing-001.azure-api.net/FeedService/v1/Feed/Facilities/Areas/{}/All?resortName=" + code
    L = jget(base.format("Lifts")); T = jget(base.format("Trails"))
    lifts = [{"n": l["name"], "s": norm_status(l.get("status")), "t": l.get("type") or ""} for l in L]
    runs = [{"n": t["name"], "s": norm_status(t.get("status")), "d": t.get("difficulty") or "", "g": bool(t.get("groomed")),
             "p": "park" in " ".join(t.get("featureIcons") or []).lower()} for t in T if not t.get("uphill")]
    return lifts, runs, None


def jackson():
    d = jget("https://www.jacksonhole.com/api/all.json")
    m = {"OPEN": "open", "DELAYED": "hold", "FORECAST": "sched", "CLOSED": "closed", "OUT_OF_PERIOD": "closed"}
    lifts = [{"n": v["name"], "s": m.get(v.get("openingStatus"), norm_status(v.get("openingStatus"))), "t": v.get("liftType") or ""}
             for v in (d.get("lifts") or {}).values()]
    runs = [{"n": v["name"], "s": m.get(v.get("openingStatus"), norm_status(v.get("openingStatus"))), "d": v.get("trailLevel") or ""}
            for v in (d.get("trails") or {}).values() if v.get("trailType") in (None, "DOWNHILL_SKIING", "SNOWPARK")]
    up = None
    try:
        up = datetime.fromisoformat(d["lastModified"]).isoformat()
    except Exception:
        pass
    return lifts, runs, up


def aspen(mtn):
    L = jget(f"https://www.aspensnowmass.com/aspensnowmass/liftstatus/feed?mountain={mtn}")
    G = jget(f"https://www.aspensnowmass.com/AspenSnowmass/GroomingReport/Feed?mountain={mtn}")
    lifts = [{"n": l["liftName"], "s": norm_status(l.get("status")), "t": l.get("type") or ""} for l in L.get("liftStatuses") or []]
    runs = [{"n": t["name"], "s": "open" if (t.get("isOpen") or t.get("isDayOpen")) else "closed", "d": t.get("difficulty") or ""}
            for a in G.get("areas") or [] for t in a.get("trails") or []]
    return lifts, runs, L.get("lastUpdated")


def snowbasin():
    s = soup("https://www.snowbasin.com/the-mountain/mountain-report/")
    def st(tr):
        sp = tr.select_one(".mc__icon-open, .mc__icon-closed, .mc__icon-hold, .mc__icon-scheduled, .mc__icon-delayed")
        if sp:
            return norm_status(re.sub(r"^mc__icon-", "", [c for c in sp["class"] if c.startswith("mc__icon-")][0]))
        return norm_status(_t(tr.select_one(".sr-only:last-of-type")))
    lifts = []
    for tr in s.select(".mc-lifts__table tbody tr"):
        tds = tr.find_all("td")
        if len(tds) >= 3:
            srs = tds[2].select_one(".sr-only")
            lifts.append({"n": _t(tds[0]), "s": norm_status(_t(srs).replace("Lift ", "")) if srs else st(tds[2]), "t": _t(tds[1].select_one(".sr-only"))})
    runs = []
    for tr in s.select(".mc-trails__table tbody tr"):
        tds = tr.find_all("td")
        if len(tds) >= 2:
            ic = [c for c in (tds[0].select_one(".mc__icon") or {}).get("class", []) if c.startswith("mc__icon-")]
            srs = tds[1].select_one(".sr-only")
            dd = ic[0].replace("mc__icon-", "") if ic else ""
            runs.append({"n": _t(tds[0]), "s": norm_status(_t(srs).replace("Trail ", "")) if srs else "closed", "d": dd,
                         "g": bool(tr.select_one(".mc__icon-groomed")), "p": dd == "terrain-park"})
    return lifts, runs, None


def targhee():
    s = soup("https://www.grandtarghee.com/the-mountain/cams-conditions/lifts-trails-report")
    lifts = [{"n": _t(a.select_one(".title")), "s": norm_status((a.select_one(".status") or {}).get("title")), "t": ""}
             for a in s.select(".node--type-lift.season-winter, .node--type-lift:not([class*=season-])")]
    runs = []
    for a in s.select(".node--type-trail"):
        lv = a.select_one(".level")
        name = _t(a.select_one(".title"))
        if lv:
            name = name.replace(_t(lv), "", 1).strip()
        runs.append({"n": name, "s": norm_status((a.select_one(".status") or {}).get("title")), "d": (lv or {}).get("title", "") if lv else ""})
    return lifts, runs, None


def sugarbowl():
    s = soup("https://www.sugarbowl.com/conditions")
    lifts, runs = [], []
    for dd in s.select(".lift_status_dropdown"):
        top = dd.select_one(".lift_status_top")
        if not top:
            continue
        name = _t(top.select_one(".fw_semi_bold"))
        stt = top.select_one('[data-update-id$="_status_text"]')
        if name:
            lifts.append({"n": name, "s": norm_status(_t(stt)), "t": ""})
        for row in dd.select(".run_info_row"):
            dif = (row.select_one(".run_difficulty_icon") or {}).get("data-difficulty", "")
            runs.append({"n": _t(row.select_one(".run_name")), "s": norm_status(_t(row.select_one(".run_status span"))),
                         "d": {"1": "easy", "2": "intermediate", "3": "advanced", "4": "expert"}.get(dif, dif)})
    seen, uniq = set(), []
    for r in runs:  # runs can be listed under more than one lift
        if r["n"] not in seen:
            seen.add(r["n"]); uniq.append(r)
    return lifts, uniq, None


def sierra():
    s = soup("https://www.sierraattahoe.com/lifts-trails-grooming/")
    lifts = []
    for h in s.select('[data-panel="lift-status"] h4'):
        nx = h.parent.find_next_sibling()
        lifts.append({"n": _t(h), "s": norm_status(_t(nx)), "t": ""})
    runs = []
    panel = s.select_one("#trail-status")
    if panel:
        toks = [x for x in panel.get_text("\n", strip=True).split("\n") if x.strip()]
        i = 0
        while i < len(toks) - 1:
            if toks[i + 1].lower() in ("open", "closed", "on hold", "hold", "delayed", "scheduled") and toks[i] not in ("Status",):
                runs.append({"n": toks[i], "s": norm_status(toks[i + 1]), "d": ""})
                i += 2
            else:
                i += 1
    return lifts, runs, None


SRC = {
    "snowbird": (lambda: powdr("snowbird.com"), "https://www.snowbird.com/the-mountain/mountain-report/lift-trail-report/"),
    "brighton": (lambda: boyne("br"), "https://brightonresort.com/conditions"),
    "solitude": (lambda: mtnpowder(65), "https://www.solitudemountain.com/mountain-and-village/conditions-and-maps"),
    "snowbasin": (snowbasin, "https://www.snowbasin.com/the-mountain/mountain-report/"),
    "jackson": (jackson, "https://www.jacksonhole.com/lift-trail-status"),
    "targhee": (targhee, "https://www.grandtarghee.com/the-mountain/cams-conditions/lifts-trails-report"),
    "winterpark": (lambda: mtnpowder(5), "https://www.winterparkresort.com/the-mountain/mountain-report"),
    "copper": (lambda: powdr("coppercolorado.com"), "https://www.coppercolorado.com/the-mountain/trail-lift-info/winter-trail-report"),
    "abasin": (lambda: mtnpowder(93), "https://www.arapahoebasin.com/snow-report/"),
    "steamboat": (lambda: mtnpowder(6), "https://www.steamboat.com/the-mountain/mountain-report"),
    "eldora": (lambda: powdr("eldora.com"), "https://www.eldora.com/the-mountain/trail-lift-info/winter-trail-report"),
    "snowmass": (lambda: aspen("Snowmass"), "https://www.aspensnowmass.com/four-mountains/snowmass/lift-status"),
    "palisades": (lambda: mtnpowder(61), "https://www.palisadestahoe.com/mountain-information/lift-and-grooming-status"),
    "sugarbowl": (sugarbowl, "https://www.sugarbowl.com/conditions"),
    "sierra": (sierra, "https://www.sierraattahoe.com/lifts-trails-grooming/"),
    "mammoth": (lambda: mtnpowder(60), "https://www.mammothmountain.com/on-the-mountain/mountain-report"),
}
MAPLINK = {
    "snowbird": "https://www.snowbird.com/the-mountain/maps/",
    "brighton": "https://www.brightonresort.com/trail-maps",
    "solitude": "https://www.solitudemountain.com/mountain-and-village/conditions-and-maps",
    "snowbasin": "https://www.snowbasin.com/the-mountain/trail-maps/",
    "jackson": "https://www.jacksonhole.com/maps",
    "targhee": "https://www.grandtarghee.com/the-mountain/mountain-information/trail-maps",
    "winterpark": "https://www.winterparkresort.com/the-mountain/mountain-report",
    "copper": "https://www.coppercolorado.com/the-mountain/trail-area-maps/winter-trail-map",
    "abasin": "https://www.arapahoebasin.com/trail-maps/",
    "steamboat": "https://www.steamboat.com/the-mountain/trail-maps",
    "eldora": "https://www.eldora.com/the-mountain/maps/alpine-trail-map/",
    "snowmass": "https://www.aspensnowmass.com/four-mountains/snowmass/trail-maps",
    "palisades": "https://www.palisadestahoe.com/mountain-information/trail-maps",
    "sugarbowl": "https://www.sugarbowl.com/maps",
    "sierra": "https://www.sierraattahoe.com/trail-map/",
    "mammoth": "https://www.mammothmountain.com/on-the-mountain/winter-trail-map",
}
PLATFORM = {"snowbird": "resort API", "copper": "resort API", "eldora": "resort API", "brighton": "resort API",
            "jackson": "resort API", "snowmass": "resort API", "snowbasin": "resort site", "targhee": "resort site",
            "sugarbowl": "resort site", "sierra": "resort site"}


def fetch_one(rid):
    fn, link = SRC[rid]
    lifts, runs, up = fn()
    carpet = re.compile(r"carpet|conveyor|conveyer|magic|wonder ?carpet|sun ?kid", re.I)
    lifts = [l for l in lifts if l["n"] and not carpet.search(l["n"] + " " + str(l.get("t") or ""))]
    runs = [r for r in runs if r["n"]]
    if not lifts and not runs:
        raise ValueError("no lifts or runs parsed")
    return {"lifts": lifts, "runs": runs, "updated": up, "fetched": datetime.now(timezone.utc).isoformat(),
            "src": PLATFORM.get(rid, "resort feed"), "link": link}


def fetch_all(log=print, only=None):
    out, health = {}, {}
    for rid in SRC:
        if only and rid not in only:
            continue
        for attempt in (1, 2):
            try:
                out[rid] = fetch_one(rid); health[rid] = "ok"
                break
            except Exception as e:
                health[rid] = f"{type(e).__name__}: {str(e)[:120]}"
                if attempt == 1:
                    time.sleep(2)
        if health[rid] != "ok":
            log(f"  lifts: {rid} official source failed: {health[rid]}")
    return out, health


# ---------- name matching to map geometry ----------

STOP = {"run", "trail", "the", "lift", "chair", "chairlift", "express", "quad", "triple", "double", "six", "pack",
        "high", "speed", "detachable", "gondola", "tram", "aerial", "lower", "upper", "middle", "mid"}


def key(s, strict=True):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ").replace("'", "").replace("’", "")
    w = re.findall(r"[a-z0-9]+", s)
    if not strict:
        w = [x for x in w if x not in STOP]
    return " ".join(w)


def match(names, feats):
    """names: [{n,s}] official; feats: [{n}] map features. Returns list of status per feature (None = unknown)."""
    exact = {}
    loose = {}
    for o in names:
        exact.setdefault(key(o["n"]), []).append(o["s"])
        loose.setdefault(key(o["n"], False), []).append(o["s"])
    lk = [k for k in loose if k]
    res = []
    for f in feats:
        n = f.get("n") or ""
        if not n:
            res.append(None); continue
        k = key(n)
        ss = exact.get(k)
        if not ss:
            kl = key(n, False)
            ss = loose.get(kl) if kl else None
            if not ss and kl:
                c = difflib.get_close_matches(kl, lk, n=1, cutoff=0.86)
                ss = loose.get(c[0]) if c else None
        if not ss:
            res.append(None)
        else:  # if a name covers several segments (upper/lower), open wins, then hold
            res.append("open" if "open" in ss else "hold" if "hold" in ss else "sched" if "sched" in ss else "closed")
    return res


ADV = re.compile(r"(most|extreme|black|double|difficult|expert)", re.I)  # "more_difficult" (Snowbird blue) does not match


def summarize(d):
    c = lambda xs, s: sum(1 for x in xs if x["s"] == s)
    runs = d["runs"]
    op = [r for r in runs if r["s"] == "open"]
    out = {"lifts_open": c(d["lifts"], "open"), "lifts_hold": c(d["lifts"], "hold"), "lifts_sched": c(d["lifts"], "sched"), "lifts_total": len(d["lifts"]),
           "runs_open": len(op), "runs_total": len(runs),
           "adv_open": sum(1 for r in op if ADV.match(r.get("d") or "")), "adv_total": sum(1 for r in runs if ADV.match(r.get("d") or ""))}
    if any("g" in r for r in runs):  # grooming known: ungroomed = natural snow, not a park
        out["ungroomed_open"] = sum(1 for r in op if not r.get("g") and not r.get("p"))
        out["groomed_open"] = sum(1 for r in op if r.get("g"))
    return out


# Lift bottom/top elevation in feet (USGS 3DEP at each end of the OpenSkiMap lift line, checked Dec 3, 2026).
# Lifts topping out in the top third of a resort's vertical count as "upper mountain".
LIFT_ELEV = {
    "snowbird": {"Aerial Tram": [8093, 10966], "Mineral Basin": [9529, 10942], "Little Cloud": [9525, 10819], "Baldy": [9581, 10526],
                 "Peruvian": [8112, 10522], "Gad 2": [8734, 9973], "Gadzoom": [7885, 9706], "Mid-Gad": [7892, 9205],
                 "Wilbere": [7903, 8654], "Baby Thunder": [7760, 8389], "Chickadee": [8097, 8243]},
    "brighton": {"Great Western Express": [8765, 10449], "Snake Creek": [9174, 10140], "Crest 6": [8783, 9968],
                 "Milly Express": [8747, 9854], "Majestic": [8791, 9483], "Explorer": [8771, 8893]},
    "solitude": {"Summit Express": [8677, 10010], "Powderhorn II": [8666, 9778], "Eagle Express": [7996, 9322],
                 "Honeycomb Return": [8491, 9137], "Apex Express": [8206, 9049], "Sunrise": [8217, 9027],
                 "Moonbeam Express": [8102, 8756], "Link": [8103, 8249]},
    "snowbasin": {"Allen Peak Tram": [8832, 9366], "Strawberry Gondola": [6744, 9218], "John Paul Express": [6399, 8826],
                  "Middle Bowl Express": [7563, 8729], "Needles Gondola": [6400, 8709], "Porcupine": [7204, 8707],
                  "DeMoisy Express": [6739, 8474], "Wildcat Express": [6530, 7926], "Becker": [6534, 7813], "Littlecat Express": [6398, 6573]},
}


def elev_info(rid, lifts):
    """Upper-mountain lifts (top in the top third of the vertical) with status, plus base/top/upper line."""
    E = LIFT_ELEV.get(rid)
    if not E:
        return None
    base, top = min(v[0] for v in E.values()), max(v[1] for v in E.values())
    line = round(base + 0.65 * (top - base), -1)
    st = {l["n"]: l["s"] for l in lifts}
    up = sorted([[n, st[n], v[1]] for n, v in E.items() if n in st and v[1] >= line], key=lambda x: -x[2])
    return {"base": base, "top": top, "upper_ft": line, "upper": up,
            "upper_open": sum(1 for x in up if x[1] == "open"), "upper_total": len(up)}


RESORT_X = {"snowbird": "Snowbird", "brighton": "BrightonResort", "solitude": "SolitudeMtn", "snowbasin": "SnowbasinResort",
            "sugarbowl": "SugarBowlResort", "palisades": "PalisadesTahoe", "snowmass": "AspenSnowmass"}
# Checked Nov 2026: JacksonHole, GrandTarghee, CopperMtn, Arapahoe_Basin, SteamboatResort, MammothMountain, SierraAtTahoe
# have not posted in 1+ years; WinterParkResort / Eldora handles do not exist. Re-check occasionally.


def resort_x(log=print, max_age_h=72):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import timedelta
    try:
        import live
    except Exception as e:
        log(f"  resort X: {e}"); return {}, {}
    cut = datetime.now(timezone.utc) - timedelta(hours=max_age_h)
    def one(item):
        rid, h = item
        try:
            ps = [p for p in live.x_posts(h) if p["t"] >= cut][:3]
            return rid, [{"h": h, "t": p["t"].isoformat(), "text": p["text"][:400]} for p in ps], "ok"
        except Exception as e:
            return rid, [], f"{type(e).__name__}: {str(e)[:80]}"
    out, health = {}, {}
    with ThreadPoolExecutor(4) as ex:
        for rid, ps, st in ex.map(one, RESORT_X.items()):
            out[rid] = ps; health[rid] = st
    return out, health


def build_status_file(out_dir, data, log=print):
    """lifts.json: per resort -> summary, lift list, runs list, map status arrays (index-aligned to trailmaps/<id>.json)."""
    res = {"as_of": datetime.now(timezone.utc).isoformat(), "resorts": {}}
    xp, xh = resort_x(log)
    res["x_health"] = xh
    for rid, d in data.items():
        e = dict(summarize(d)); e.update({k: d[k] for k in ("updated", "fetched", "src", "link")})
        e["lifts"] = d["lifts"]; e["runs"] = d["runs"]
        tm = os.path.join(HERE, "trailmaps", rid + ".json")
        if os.path.exists(tm):
            g = json.load(open(tm))
            ms = {"runs": match(d["runs"], g["runs"]), "lifts": match(d["lifts"], g["lifts"])}
            code = {"open": "o", "hold": "h", "sched": "s", "closed": "c", None: "u"}
            e["map"] = {k: "".join(code[x] for x in v) for k, v in ms.items()}
            named = [i for i, f in enumerate(g["runs"]) if f.get("n")]
            hit = sum(1 for i in named if ms["runs"][i])
            e["map_match"] = f"{hit}/{len(named)} named runs, {sum(1 for x in ms['lifts'] if x)}/{len(g['lifts'])} lifts"
        e["x"] = xp.get(rid) or []
        e["x_handle"] = RESORT_X.get(rid)
        e["maplink"] = MAPLINK.get(rid)
        ei = elev_info(rid, d["lifts"])
        if ei:
            e["elev"] = ei
        res["resorts"][rid] = e
    os.makedirs(out_dir, exist_ok=True)
    json.dump(res, open(os.path.join(out_dir, "lifts.json"), "w"), separators=(",", ":"))
    return res


if __name__ == "__main__":
    import sys
    data, health = fetch_all()
    r = build_status_file(sys.argv[1] if len(sys.argv) > 1 else "/tmp/liftsout", data)
    for rid, e in r["resorts"].items():
        print(f'{rid:11} lifts {e["lifts_open"]:>2}/{e["lifts_total"]:<3} runs {e["runs_open"]:>3}/{e["runs_total"]:<4} {e.get("map_match","")}  upd {e["updated"]}')
    print({k: v for k, v in health.items() if v != "ok"})


# ---------- alerts for the resorts Ryan rides (on change only) ----------
WATCH = ["brighton", "solitude", "snowbird", "snowbasin"]
NAMES = {"brighton": "Brighton", "solitude": "Solitude", "snowbird": "Snowbird", "snowbasin": "Snowbasin"}


def lift_alerts(cur, state_path, now=None):
    """cur: lifts.json dict. Compares watched resorts' lift statuses with the last saved state.
    Returns (push_text or None, new_state). Pushes when, during 8:30 AM-3:45 PM Mountain:
      - a lift goes from open to on hold / closed, or a scheduled lift is still not running after 9:15 (delayed);
      - a held lift reopens;
      - the first check after 9:00 each day: a one-line opening report per resort."""
    from zoneinfo import ZoneInfo
    now = now or datetime.now(ZoneInfo("America/Denver"))
    try:
        prev = json.load(open(state_path))
    except Exception:
        prev = {}
    today = now.date().isoformat()
    hhmm = now.hour * 60 + now.minute
    live = 8 * 60 + 30 <= hhmm <= 15 * 60 + 45
    lines, new = [], {"date": today, "opening_sent": prev.get("opening_sent") if prev.get("date") == today else None, "lifts": {}}
    for rid in WATCH:
        e = (cur.get("resorts") or {}).get(rid)
        if not e:
            continue
        st = {l["n"]: l["s"] for l in e.get("lifts", [])}
        new["lifts"][rid] = st
        old = (prev.get("lifts") or {}).get(rid, {}) if prev.get("date") == today else {}
        if not live:
            continue
        went_down = [n for n, s in st.items() if old.get(n) == "open" and s in ("hold", "closed")]
        delayed = [n for n, s in st.items() if s in ("sched", "hold") and hhmm >= 9 * 60 + 15 and old.get(n) not in ("sched", "hold", None)]
        late = [n for n, s in st.items() if s == "sched" and hhmm >= 9 * 60 + 15 and old.get(n) == "sched" and not prev.get("late_" + rid + n)]
        back = [n for n, s in st.items() if s == "open" and old and hhmm >= 9 * 60 + 15 and old.get(n) in ("hold", "closed", "sched")]
        bits = []
        if went_down:
            bits.append("on hold: " + ", ".join(went_down))
        if late:
            bits.append("not running yet: " + ", ".join(late))
            for n in late:
                new["late_" + rid + n] = True
        if back:
            bits.append("now open: " + ", ".join(back))
        for k, v in prev.items():
            if k.startswith("late_" + rid) and prev.get("date") == today:
                new.setdefault(k, v)
        if bits:
            lines.append(f"{NAMES[rid]}: " + "; ".join(bits))
    opening = None
    if live and hhmm >= 9 * 60 and not new["opening_sent"] and any(new["lifts"].values()):
        parts = []
        for rid in WATCH:
            e = (cur.get("resorts") or {}).get(rid)
            if not e or not e.get("lifts"):
                continue
            hold = [l["n"] for l in e["lifts"] if l["s"] == "hold"]
            parts.append(f"{NAMES[rid]} {e['lifts_open']}/{e['lifts_total']} lifts, {e['runs_open']} runs" + (f" ({', '.join(hold[:2])} on hold)" if hold else ""))
        if any(((cur.get("resorts") or {}).get(r) or {}).get("lifts_open") for r in WATCH):
            opening = "Lifts at 9: " + " · ".join(parts)
        new["opening_sent"] = today
    new["day"] = day_update(cur, prev.get("day"), now)
    text = "\n".join(([opening] if opening else []) + lines) or None
    return text, new


# ---- Lift day log: which lifts ran today, when we first/last saw them open, and status changes ----
DAY_START, DAY_END = 6 * 60, 17 * 60 + 30   # minutes after midnight, Mountain time
PACIFIC = {"mammoth", "palisades", "sierra", "sugarbowl"}   # shown in their own (Pacific) time


def day_update(cur, prev, now):
    """prev: the saved day log (or None). Returns the updated log for today's date.
    Log: {"date", "checks": [minute,...], "r": {rid: {"L": {lift: {"s", "f", "l"}}, "ev": [[minute, lift, from, to], ...]}}}"""
    today = now.date().isoformat()
    m = now.hour * 60 + now.minute
    day = prev if prev and prev.get("date") == today else {"date": today, "checks": [], "r": {}}
    if not (DAY_START <= m <= DAY_END):
        return day
    if not day["checks"] or day["checks"][-1] != m:
        day["checks"].append(m)
    for rid, e in (cur.get("resorts") or {}).items():
        if not e.get("lifts"):
            continue
        R = day["r"].setdefault(rid, {"L": {}, "ev": []})
        for l in e["lifts"]:
            n, st = l["n"], l["s"]
            x = R["L"].setdefault(n, {"s": None})
            if st == "open":
                x.setdefault("f", m)
                x["l"] = m
            if x["s"] and x["s"] != st:
                R["ev"].append([m, n, x["s"], st])
            x["s"] = st
        R["ev"] = R["ev"][-40:]
    return day


def day_summary(day, rid):
    R = ((day or {}).get("r") or {}).get(rid)
    if not R or not day.get("checks"):
        return None
    ran = sorted([[n, x["f"], x.get("l", x["f"])] for n, x in R["L"].items() if "f" in x], key=lambda r: r[1])
    return {"date": day["date"], "first": day["checks"][0], "last": day["checks"][-1], "n": len(day["checks"]),
            "tzo": -60 if rid in PACIFIC else 0, "tz": "PT" if rid in PACIFIC else "MT",
            "ran": ran, "not": sorted(n for n, x in R["L"].items() if "f" not in x), "ev": R["ev"][-12:]}


def attach_day(lifts_path, day):
    """Add each resort's day summary to lifts.json (key "day")."""
    if not day:
        return
    lj = json.load(open(lifts_path))
    for rid, e in (lj.get("resorts") or {}).items():
        sm = day_summary(day, rid)
        if sm:
            e["day"] = sm
    json.dump(lj, open(lifts_path, "w"), separators=(",", ":"))
