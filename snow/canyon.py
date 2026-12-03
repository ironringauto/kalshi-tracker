"""Canyon drive: Provo (CollegePlace) -> Big and Little Cottonwood.

Live pieces (refreshed with every lift run, about every 30 min, and on the 3x-daily runs):
  - UDOT road conditions for each stretch of the route (dry / wet / snowy / icy, chain or traction rules)
  - UDOT incidents and closures on the route
  - UDOT Cottonwood Canyons page: latest canyon updates and the signs at the canyon mouths
  - @UDOTcottonwoods posts on X
  - UDOT camera photos along the drive, in driving order (time stamped onto each photo)
Drive time = baseline (OpenStreetMap routing, normal dry roads, no traffic) adjusted for the live road
conditions above. It cannot see traffic jams; the page links Google Maps for live traffic.
"""
import io, json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
TZ = ZoneInfo("America/Denver")
HOME = ("CollegePlace Provo", 40.2449, -111.6449)
MOUTH = {"bcc": (40.6197, -111.7893), "lcc": (40.5719, -111.7862)}
DEST = {"solitude": ("Solitude", "bcc", 40.6199, -111.5919), "brighton": ("Brighton", "bcc", 40.5980, -111.5832),
        "snowbird": ("Snowbird", "lcc", 40.5810, -111.6573)}
# baseline minutes if the routing service is down (OpenStreetMap routing, Dec 2026)
FALLBACK = {"valley": {"bcc": 52.7, "lcc": 51.6}, "canyon": {"solitude": 25.8, "brighton": 29.1, "snowbird": 16.1}}

# UDOT road-condition segments on each route: (name, leg it slows)
SEGMENTS = {
    "bcc": [("I-15 Point of the Mountain", "valley"), ("SR-190 Big Cottonwood Canyon Mouth to Spruces", "canyon"),
            ("SR-190 Spruces and above", "canyon")],
    "lcc": [("I-15 Point of the Mountain", "valley"), ("SR-210 Mouth of Little Cottonwood to SR-190", "valley"),
            ("SR-210 Upper Little Cottonwood Canyon", "canyon")],
}
# UDOT cameras in driving order
CAMS = {
    "valley": [(179183, "I-15 @ University Pkwy, Orem"), (179982, "I-15 @ Lehi (SR-92)"),
               (178486, "I-15 @ Point of the Mountain"), (179761, "I-215 @ 6200 S")],
    "bcc": [(177952, "Wasatch Blvd @ 6200 S"), (177501, "BCC mouth (Wasatch @ Fort Union)"), (178109, "Dogwood MP 4"),
            (177806, "S-Curves MP 6.4"), (178110, "Butler MP 10"), (177824, "Cardiff Fork MP 10.7"),
            (179316, "Silver Fork MP 12.5"), (179390, "Solitude MP 14.5"), (177322, "Brighton MP 16")],
    "lcc": [(178233, "Wasatch Blvd @ 7800 S"), (178182, "LCC mouth (SR-209/210)"), (178252, "Powerhouse MP 5.7"),
            (179858, "Lisa Falls MP 6.5"), (177809, "Tanners Flat MP 7.9"), (178493, "White Pine MP 8.7"),
            (178864, "Upper White Pine MP 9.7"), (170413, "Snowbird Entry 2"), (178136, "Alta MP 12.2")],
}
# how much a condition slows a leg (multiplier) - simple, stated on the page
SLOW = {"valley": {"dry": 1.0, "wet": 1.08, "slush": 1.25, "snow": 1.35, "ice": 1.5},
        "canyon": {"dry": 1.0, "wet": 1.1, "slush": 1.35, "snow": 1.5, "ice": 1.7}}


def http(u, timeout=30, raw=False):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=timeout) as r:
        b = r.read()
    return b if raw else b.decode("utf-8", "replace")


def udot_list(name, maxn=400):
    out, start = [], 0
    while start < maxn:
        q = json.dumps({"columns": [], "start": start, "length": 100})
        d = json.loads(http(f"https://www.udottraffic.utah.gov/List/GetData/{name}?query={urllib.parse.quote(q)}&lang=en"))
        out += d.get("data", [])
        start += 100
        if len(d.get("data", [])) < 100:
            break
    return out


def cond_class(text):
    t = (text or "").lower()
    if "ice" in t or "icy" in t:
        return "ice"
    if "snow" in t:
        return "snow"
    if "slush" in t:
        return "slush"
    if "wet" in t:
        return "wet"
    return "dry"


def baseline():
    def osrm(a, b):
        u = f"https://router.project-osrm.org/route/v1/driving/{a[1]},{a[0]};{b[1]},{b[0]}?overview=false"
        return json.loads(http(u, timeout=20))["routes"][0]["duration"] / 60
    out = {"valley": {}, "canyon": {}, "src": "OpenStreetMap routing"}
    try:
        for c, m in MOUTH.items():
            out["valley"][c] = round(osrm(HOME[1:], m), 1)
        for rid, (_, c, la, lo) in DEST.items():
            out["canyon"][rid] = round(osrm(MOUTH[c], (la, lo)), 1)
    except Exception:
        out = dict(FALLBACK, src="saved baseline")
    return out


def stamp(jpg_bytes, label):
    """Burn the fetch time onto the photo so its age is visible even if only the data file refreshes."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.open(io.BytesIO(jpg_bytes)).convert("RGB")
    if im.width > 640:
        im = im.resize((640, int(im.height * 640 / im.width)))
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype("DejaVuSans-Bold.ttf", 15)
    except Exception:
        f = ImageFont.load_default()
    w = d.textlength(label, font=f) + 12
    d.rectangle([im.width - w - 6, im.height - 28, im.width - 6, im.height - 6], fill=(0, 0, 0))
    d.text((im.width - w, im.height - 26), label, fill=(255, 255, 255), font=f)
    b = io.BytesIO(); im.save(b, "JPEG", quality=72, optimize=True)
    return b.getvalue()


def build(out_dir, log=print, with_photos=True):
    now = datetime.now(TZ)
    res = {"as_of": datetime.now(timezone.utc).isoformat(), "home": HOME[0], "routes": {}, "health": {}}
    # road conditions
    rc = {}
    try:
        for r in udot_list("RoadConditions", 300):
            rc[r["roadway"]] = r
        res["health"]["road conditions"] = "ok"
    except Exception as e:
        res["health"]["road conditions"] = f"{type(e).__name__}: {e}"
    # incidents and closures near the route
    inc = []
    try:
        pat = re.compile(r"I-15|I-215|SR-190|SR-210|SR-209|Wasatch|Big Cottonwood|Little Cottonwood|6200 S|Fort Union", re.I)
        area = re.compile(r"Provo|Orem|Lehi|Draper|Sandy|Cottonwood|Holladay|Murray|Midvale|Bluffdale|American Fork|Pleasant Grove|Lindon|MP 2[6-9]\d|MP 30\d|Alta|Brighton|Solitude|Snowbird|Canyon", re.I)
        for r in udot_list("Incidents", 200):
            txt = f'{r.get("roadwayName","")} {r.get("description","")}'
            if pat.search(txt) and area.search(txt):
                inc.append({"road": r.get("roadwayName"), "text": (r.get("description") or "")[:220], "since": r.get("startDate")})
        res["health"]["incidents"] = "ok"
    except Exception as e:
        res["health"]["incidents"] = f"{type(e).__name__}: {e}"
    # UDOT Cottonwood page (updates + mouth signs)
    cc = {"posts": [], "signs": []}
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import live
        c = live.cottonwood()
        cc = {"posts": c.get("posts", [])[:3], "signs": c.get("signs", [])[:4]}
        res["health"]["cottonwood page"] = "ok"
    except Exception as e:
        res["health"]["cottonwood page"] = f"{type(e).__name__}: {e}"
    xposts = []
    try:
        import live
        xposts = [{"t": p["t"].isoformat(), "text": p["text"][:400]} for p in live.x_posts("UDOTcottonwoods")[:4]]
        res["health"]["x"] = "ok"
    except Exception as e:
        res["health"]["x"] = f"{type(e).__name__}: {e}"
    base = baseline()
    res["baseline_src"] = base.get("src")
    # per canyon
    for c in ("bcc", "lcc"):
        segs, slow = [], {"valley": 1.0, "canyon": 1.0}
        restrict = []
        for name, leg in SEGMENTS[c]:
            r = rc.get(name)
            if not r:
                continue
            cls = cond_class(r.get("roadCondition"))
            slow[leg] = max(slow[leg], SLOW[leg][cls])
            rs = (r.get("restriction") or "none").strip()
            if rs.lower() not in ("none", "", "no restrictions"):
                restrict.append(rs)
            segs.append({"name": name, "cond": r.get("roadCondition"), "cls": cls, "weather": r.get("weatherCondition"),
                         "restriction": rs, "updated": r.get("lastUpdated")})
        # status from the newest UDOT post that mentions this canyon (X first, then the Cottonwood page)
        cw = r"big cottonwood|\bbcc\b|sr-?\s?190" if c == "bcc" else r"little cottonwood|\blcc\b|sr-?\s?210"
        latest = next((p for p in xposts if re.search(cw, p["text"], re.I)), None) or \
            next((p for p in cc["posts"] if re.search(cw, p["text"], re.I)), None)
        closed, note = False, None
        if latest:
            t = latest["text"].lower()
            future = re.search(r"closing at|will close|tomorrow|reminder|eto\b|expected to close", t)
            if re.search(r"\b(open|opened|reopened)\b", t) and not re.search(r"(re)?open(s)? at", t):
                closed = False
            elif re.search(r"\bclosed\b", t) and not future:
                closed = True
            note = latest
        traction = any("traction" in x.lower() or "chain" in x.lower() for x in restrict) or \
            bool(latest and re.search(r"traction law|chain law|4wd|awd", latest["text"], re.I) and not re.search(r"lifted|no longer|expired", latest["text"], re.I))
        etas = {}
        for rid, (nm, cc_, *_ll) in DEST.items():
            if cc_ != c:
                continue
            v, k = base["valley"][c], base["canyon"][rid]
            normal = v + k
            now_min = v * slow["valley"] + k * slow["canyon"] + (5 if traction else 0)
            parts = []
            if slow["valley"] > 1:
                parts.append(f"+{round(v * (slow['valley'] - 1))} min valley roads")
            if slow["canyon"] > 1:
                parts.append(f"+{round(k * (slow['canyon'] - 1))} min canyon road")
            if traction:
                parts.append("+5 min traction law / chain check")
            q = urllib.parse.urlencode({"api": 1, "origin": f"{HOME[1]},{HOME[2]}", "destination": f"{nm} Resort, Utah", "travelmode": "driving"})
            etas[rid] = {"name": nm, "normal": round(normal), "now": None if closed else round(now_min), "why": parts,
                         "maps": f"https://www.google.com/maps/dir/?{q}"}
        res["routes"][c] = {"segments": segs, "restrictions": sorted(set(restrict)), "traction": traction, "closed": closed, "latest": note,
                            "slow": slow, "etas": etas}
    res["incidents"] = inc[:5]
    res["cottonwood"] = cc
    res["x"] = xposts
    # photos
    res["cams"] = {}
    stamp_txt = "UDOT " + now.strftime("%-I:%M %p")
    for grp, lst in CAMS.items():
        res["cams"][grp] = []
        for cid, label in lst:
            fn = f"cyn_{cid}.jpg"
            item = {"id": cid, "label": label, "src": f"live/{fn}", "link": f"https://www.udottraffic.utah.gov/map/Cctv/{cid}"}
            if with_photos:
                try:
                    b = http(f"https://www.udottraffic.utah.gov/map/Cctv/{cid}", timeout=20, raw=True)
                    if len(b) < 3000:
                        raise ValueError("tiny image")
                    os.makedirs(os.path.join(out_dir, "live"), exist_ok=True)
                    open(os.path.join(out_dir, "live", fn), "wb").write(stamp(b, stamp_txt))
                    item["t"] = datetime.now(timezone.utc).isoformat()
                except Exception as e:
                    item["err"] = str(e)[:60]
            res["cams"][grp].append(item)
    ok = sum(1 for g in res["cams"].values() for i in g if i.get("t"))
    res["health"]["cams"] = f"{ok} photos"
    return res


if __name__ == "__main__":
    r = build(sys.argv[1] if len(sys.argv) > 1 else "/tmp/cyn")
    print(json.dumps({k: v for k, v in r.items() if k != "cams"}, indent=1, default=str)[:4000])
    print({g: [i.get("t", i.get("err")) is not None for i in v] for g, v in r["cams"].items()})
