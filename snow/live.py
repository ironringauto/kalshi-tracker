"""Live conditions snapshot for every resort: resort cams, road cams, road status,
X posts from road agencies, avalanche danger. Everything is downloaded at run time
and saved into the output folder, because the published page cannot load other sites.
"""
import gzip, html, io, json, math, os, re, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
UTC = timezone.utc

# ---------------------------------------------------------------- per-resort sources
LCC = "LCC"
BCC = "BCC"
D3 = "https://cwwp2.dot.ca.gov/data/d3/cctv/image/{0}/{0}.jpg"
D9 = "https://cwwp2.dot.ca.gov/data/d9/cctv/image/{0}/{0}.jpg"
UT_X = [("UDOTcottonwoods", None), ("UtahDOT", r"Cottonwood|SR-?210|SR-?190|Wasatch Blvd|canyon")]
TAHOE_X = [("CHP_Truckee", None), ("CaltransDist3", r"I-?80|Hwy 80|Donner|Truckee|SR-?89|Hwy 89|chain|Tahoe")]
CO_X = [("ColoradoDOT", r"I-?70|US ?40|US ?6|Berthoud|Loveland|Vail Pass|Eisenhower|Rabbit Ears|CO ?119|CO ?82|"
                         r"Glenwood|Traction|Chain|mountain corridor|Boulder Canyon")]
SOURCES = {
    "snowbird": {"ots": "utah/snowbird", "road": [("cc", LCC)], "status": [("cc", LCC)], "x": UT_X},
    "brighton": {"ots": "utah/brighton-resort", "yt": "https://www.brightonresort.com/conditions", "road": [("cc", BCC)], "status": [("cc", BCC)], "x": UT_X},
    "solitude": {"ots": "utah/solitude-mountain-resort", "yt": "https://www.solitudemountain.com/mountain-and-village/webcams", "road": [("cc", BCC)], "status": [("cc", BCC)], "x": UT_X},
    "snowbasin": {"ots": "utah/snowbasin",
                  "road": [("udot", [(179250, "SR-226 Snowbasin Rd"), (178027, "Trappers Loop @ Snowbasin Rd"),
                                     (178920, "SR-39 @ Trappers Loop"), (179622, "I-84 @ Trappers Loop")])],
                  "status": [], "x": [("UtahDOT", r"Ogden|Weber|I-?84|Trappers|SR-?167|SR-?39|Snowbasin|Huntsville")]},
    "targhee": {"ots": "wyoming/grand-targhee-resort",
                "imgpage": ("https://www.grandtarghee.com/the-mountain/cams-conditions/webcams", r"https://copyrighted\.seejh\.com/gtr\w+/gtr\w+\.jpg"),
                "road": [("idaho", [(963, "SH-33 at WY/ID line"), (987, "SH-31 Pine Creek Pass")]),
                         ("wydot", ["WYO22TetonPass"])],
                "status": [("wydot", "Jackson", r"WY ?22|WYO ?22")],
                "x": [("IdahoITD", r"Teton|Driggs|Victor|SH-?33|SH-?31|Pine Creek|Swan Valley|US-?26|eastern Idaho")]},
    "jackson": {"ots": "wyoming/jackson-hole",
                "road": [("wydot", ["WYO22TetonPass", "WYO22Wilson", "WYO22WYO390Jct"])],
                "status": [("wydot", "Jackson", r"WY ?22|WYO ?22|WY ?390|US 26/89|US 191")],
                "x": [("IdahoITD", r"Teton Pass|Victor|SH-?33")]},
    "winterpark": {"ots": "colorado/winter-park-resort",
                   "road": [("cdotq1", r"US 40 .*Mary Jane"), ("cdotq1", r"US 40 .*Berthoud"), ("cdotq1", r"US 40 .*Fraser"), ("cdotq1", r"I-70 .*W of Eisenhower")],
                   "status": [("cdot", ["US 40", "I-70"], (39.55, -106.0, 40.0, -105.4))], "x": CO_X},
    "copper": {"ots": "colorado/copper-mountain-resort",
               "road": [("cdotq1", r"CO 91 .*Copper"), ("cdotq1", r"I-70 .*CO 91 .*Copper"), ("cdotq1", r"I-70 .*at Vail Pass Summit"), ("cdotq1", r"I-70 .*W of Vail Pass Summit")],
               "status": [("cdot", ["I-70", "CO 91"], (39.45, -106.3, 39.75, -105.85))], "x": CO_X},
    "abasin": {"ots": "colorado/arapahoe-basin-ski-area",
               "road": [("cdotq1", r"US 6 .*Loveland"), ("cdotq1", r"I-70 .*E of Eisenhower"), ("cdotq1", r"I-70 .*W of Eisenhower"), ("cdotq1", r"I-70 .*1.7 miles W of Eisenhower")],
               "status": [("cdot", ["I-70", "US 6"], (39.55, -106.0, 39.75, -105.7))], "x": CO_X},
    "steamboat": {"ots": "colorado/steamboat",
                  "road": [("cdot", [967, 21313, 968])],
                  "status": [("cdot", ["US 40"], (40.2, -107.0, 40.6, -106.3))], "x": CO_X},
    "eldora": {"ots": None, "report": "colorado/eldora-mountain-resort",
               "hdrelay": ("https://www.eldora.com/page-data/the-mountain/current-conditions/webcams/page-data.json",
                           "https://www.eldora.com/the-mountain/current-conditions/webcams/",
                           {"snow_stake": "Snow stake", "alpenglow": "Alpenglow", "ipela_snc_wr630": "Lower Mountain"}),
               "road": [("cdot", [1028, 21344])],
               "status": [("cdot", ["CO 119"], (39.9, -105.6, 40.05, -105.25))], "x": CO_X},
    "snowmass": {"ots": "colorado/aspen-snowmass",
                 "road": [("cdot", [1025, 1023, 1024]), ("cdotq1", r"I-70 .*Glenwood Springs")],
                 "status": [("cdot", ["CO 82", "I-70"], (39.15, -107.4, 39.65, -106.8))], "x": CO_X},
    "palisades": {"ots": "california/palisades-tahoe",
                  "road": [("ct", [(D3.format("hwy89atolympicvalley"), "Hwy 89 at Olympic Valley"),
                                   (D3.format("hwy80atdonnersummit"), "I-80 at Donner Summit"),
                                   (D3.format("hwy89atalpinemeadows"), "Hwy 89 at Alpine Meadows"),
                                   (D3.format("hwy80athwy89"), "I-80 at Hwy 89, Truckee")])],
                  "status": [("chain", "d3", ["I-80", "SR-89"], 39.25, -120.25, 40)], "x": TAHOE_X},
    "sugarbowl": {"ots": "california/sugar-bowl-resort", "yt": "https://www.sugarbowl.com/webcams",
                  "imgpage": ("https://www.sugarbowl.com/webcams", r"//sugar3\.sugarbowl\.com/graphics/webcams/(?!royalgorge)[^\"']+\.jpg"),
                  "road": [("ct", [(D3.format("hwy80atdonnersummit"), "I-80 at Donner Summit"),
                                   (D3.format("hwy80atcastlepeak"), "I-80 at Castle Peak"),
                                   (D3.format("hwy80atkingvaleeb1"), "I-80 at Kingvale"),
                                   (D3.format("hwy80atdonnerlake"), "I-80 at Donner Lake")])],
                  "status": [("chain", "d3", ["I-80"], 39.3, -120.35, 40)], "x": TAHOE_X},
    "sierra": {"ots": "california/sierra-at-tahoe",
               "road": [("ct", [(D3.format("hwy50atechosummit"), "US-50 at Echo Summit"),
                                (D3.format("hwy50atsierraeb"), "US-50 at Sierra-at-Tahoe"),
                                (D3.format("hwy50attwinbridges"), "US-50 at Twin Bridges"),
                                (D3.format("hwy50atmeyers"), "US-50 at Meyers")])],
               "status": [("chain", "d3", ["US-50", "SR-89"], 38.8, -120.05, 30)],
               "x": [("CaltransDist3", r"US-?50|Hwy 50|Echo|Meyers|Twin Bridges|Strawberry|chain")]},
    "mammoth": {"ots": "california/mammoth-mountain-ski-area",
                "road": [("ct", [(D9.format("sr203mammothmountain"), "SR-203 at Mammoth Mountain"),
                                 (D9.format("us395obsidiandome"), "US-395 at Obsidian Dome"),
                                 (D9.format("us395crestview"), "US-395 at Crestview"),
                                 (D9.format("us395tomsplace"), "US-395 at Tom's Place")])],
                "status": [("chain", "d9", ["US-395", "SR-203"], 37.65, -118.95, 45)],
                "x": [("Caltrans9", r"395|203|Mammoth|chain|snow|closed|closure|traffic alert|road condition|storm")]},
}
CHAIN = {"R-0": "No chain controls", "R-1": "R1: chains required, snow tires OK",
         "R-2": "R2: chains required, except 4WD/AWD with snow tires",
         "R-3": "R3: chains required on all vehicles", "RC": "Road closed"}
CHAIN_RANK = {"R-0": 0, "R-1": 1, "R-2": 2, "R-3": 3, "RC": 4}
DANGER = {1: ("Low", "#50b848"), 2: ("Moderate", "#fff200"), 3: ("Considerable", "#f7941e"),
          4: ("High", "#ed1c24"), 5: ("Extreme", "#231f20")}


# ---------------------------------------------------------------- helpers
def http(url, timeout=25, raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                b = r.read()
            break
        except (urllib.error.URLError, ConnectionError) as e:
            # Caltrans drops about half of all connections; a reset is worth another try
            reason = getattr(e, "reason", e)
            if attempt == 4 or not isinstance(reason, ConnectionResetError):
                raise
            time.sleep(1 + attempt)
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    return b if raw else b.decode("utf-8", "ignore")


def clean(s):
    s = re.sub(r"<br\s*/?>|</p>", "\n", s or "")
    s = html.unescape(re.sub(r"<[^>]+>", "", s)).replace("\xa0", " ")
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", s)).strip()


def km(a, b, c, d):
    return math.hypot((a - c) * 111.0, (b - d) * 111.0 * math.cos(math.radians(a)))


def save_jpg(url, path, width=720):
    """Download an image and save a web-sized JPEG. Returns True on success."""
    from PIL import Image
    b = http(url, timeout=25, raw=True)
    im = Image.open(io.BytesIO(b))
    im = im.convert("RGB")
    if im.width < 120 or im.height < 80:
        raise ValueError("image too small")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.save(path, "JPEG", quality=76, optimize=True, progressive=True)
    return True


# ---------------------------------------------------------------- fetchers
_OTS_SEEN = {}
_X_MARKED = set()
def ots_cams(slug, n=4, max_age_h=30):
    h = http(f"https://www.onthesnow.com/{slug}/webcams")
    _OTS_SEEN[slug] = "ots-webcams.s3.amazonaws.com" in h
    cams = {}
    for m in re.finditer(r'https://ots-webcams\.s3\.amazonaws\.com/(\d+)/(\d+)/(\d{4}-\d\d-\d\d_\d{4})/la\.jpg"\s+alt="([^"]*)"', h):
        _, cid, ts, alt = m.groups()
        t = datetime.strptime(ts, "%Y-%m-%d_%H%M").replace(tzinfo=UTC)
        if cid not in cams or t > cams[cid]["t"]:
            cams[cid] = {"t": t, "url": m.group(0).split('"')[0].replace("/la.jpg", "/xl.jpg"),
                         "title": html.unescape(alt).replace("&#x27;", "'")}
    now = datetime.now(UTC)
    fresh = [c for c in cams.values() if now - c["t"] < timedelta(hours=max_age_h)]
    fresh.sort(key=lambda c: c["t"], reverse=True)
    # prefer cams that look like snow stakes / summits first, then the rest
    fresh.sort(key=lambda c: 0 if re.search(r"stake|summit|peak|top|bowl|mineral|tram|plot", c["title"], re.I) else 1)
    return fresh[:n]


def yt_cams(page):
    h = http(page)
    ids = list(dict.fromkeys(re.findall(r'youtube(?:-nocookie)?\.com/embed/([\w-]{11})', h)))
    out = []
    for vid in ids:
        title = ""
        try:
            title = json.loads(http(f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={vid}&format=json", timeout=15)).get("title", "")
        except Exception:
            continue  # private or removed stream
        out.append({"url": f"https://i.ytimg.com/vi/{vid}/maxresdefault_live.jpg", "alt": f"https://i.ytimg.com/vi/{vid}/hqdefault_live.jpg",
                    "title": title, "video": f"https://www.youtube.com/watch?v={vid}"})
    return out


def page_imgs(page, pat):
    h = http(page)
    return ["https:" + u if u.startswith("//") else u for u in dict.fromkeys(re.findall(pat, h))]


_ctv = {}
def caltrans_streams():
    if "m" not in _ctv:
        m = {}
        for dist in ("d3", "d9"):
            try:
                d = json.loads(http(f"https://cwwp2.dot.ca.gov/data/{dist}/cctv/cctvStatusD{int(dist[1:]):02d}.json", timeout=40))
                for x in d["data"]:
                    c = x["cctv"]; im = c.get("imageData", {})
                    if im.get("streamingVideoURL"):
                        m[im.get("static", {}).get("currentImageURL")] = im["streamingVideoURL"]
            except Exception:
                pass
        _ctv["m"] = m
    return _ctv["m"]


def ots_report(slug):
    """Lifts and runs open, season status and opening date from the OnTheSnow ski report (resort-reported)."""
    h = http(f"https://www.onthesnow.com/{slug}/skireport").replace('\\"', '"')
    m = re.search(r'"lifts":\{"open":(null|\d+),"total":(null|\d+)[^}]*\},"runs":\{"open":(null|\d+),"openPercent":(null|[\d.]+),"total":(null|\d+)'
                  r'[^}]*\},"status":\{"openFlag":(null|\d+),"openingDate":(null|"[^"]*"),"closingDate":(null|"[^"]*")\},"updatedAt":"([^"]+)"', h)
    if not m:
        return None
    num = lambda v: None if v == "null" else int(float(v))
    strv = lambda v: None if v == "null" else v.strip('"')
    out = {"lifts_open": num(m.group(1)), "lifts_total": num(m.group(2)), "runs_open": num(m.group(3)),
           "runs_total": num(m.group(5)), "flag": num(m.group(6)), "opens": strv(m.group(7)), "closes": strv(m.group(8)),
           "updated": m.group(9), "link": f"https://www.onthesnow.com/{slug}/skireport"}
    rest = h[m.end(): m.end() + 4000]
    for key in ("acres", "parks"):
        k = re.search(r'"%s":\{"open":(null|\d+),"total":(null|[\d.]+)\}' % key, rest)
        if k:
            out[key + "_open"], out[key + "_total"] = num(k.group(1)), num(k.group(2))
    return out


_cc_cache = {}
def cottonwood():
    if "v" in _cc_cache:
        return _cc_cache["v"]
    h = http("https://cottonwoodcanyons.udot.utah.gov/road-information/")
    cams = {LCC: [], BCC: []}
    for key, label in ((LCC, "Little Cottonwood Canyon (SR-210)"), (BCC, "Big Cottonwood Canyon (SR-190)")):
        i = h.find(f'x-acc-header-text">{label}')
        j = h.find("x-acc-header-text", i + 40)
        seg = h[i:j if j > 0 else i + 20000]
        for m in re.finditer(r'src="(https://www\.udottraffic\.utah\.gov/map/Cctv/\d+)"[^>]*>\s*<div class="camera-location">\s*([^<]+)', seg):
            cams[key].append((m.group(1), m.group(2).strip()))
    posts = []
    for sl in re.split(r'class="x-slide ', h)[1:]:
        sl = sl[: sl.find('class="x-slide ', 10) if 'class="x-slide ' in sl[10:] else len(sl)]
        tm = re.search(r"<strong>\s*([0-9]{1,2}:[0-9]{2}\s*[ap]m\s+[0-9]{1,2}/[0-9]{1,2})\s*</strong>", sl)
        if not tm:
            continue
        body = sl[tm.end():]
        body = body[: body.find("</div>")] if "</div>" in body else body
        txt = clean(body)
        img = re.search(r'<img[^>]+src="(https://cottonwoodcanyons\.udot\.utah\.gov/wp-content/uploads/[^"]+\.(?:jpe?g|png))"', sl)
        if txt:
            posts.append({"when": tm.group(1), "text": txt[:600], "img": img.group(1) if img else None})
    signs = []
    k = h.find("UDOT Signs at the Mouth")
    if k > 0:
        seg = h[k:k + 15000]
        for m in re.finditer(r'udot-message-signs">(.*?)</div>\s*</div>', seg, re.S):
            t = clean(m.group(1))
            if t:
                signs.append(t.replace("NO_MESSAGE", "No message"))
    _cc_cache["v"] = {"cams": cams, "posts": posts[:4], "signs": signs[:4]}
    return _cc_cache["v"]


_tip = {}
def udot_title(base, cid):
    if (base, cid) not in _tip:
        try:
            t = http(f"{base}/tooltip/Cameras/{cid}?lang=en", timeout=15)
            m = re.search(r'CameraTooltipDescriptionColumn[^>]*>\s*<strong>\s*([^<]+)', t)
            _tip[(base, cid)] = m.group(1).strip() if m else ""
        except Exception:
            _tip[(base, cid)] = ""
    return _tip[(base, cid)]


_wy = {}
def wydot_site(site):
    if site not in _wy:
        h = http(f"https://www.wyoroad.info/highway/webcameras/view?site={site}")
        _wy[site] = [("https://www.wyoroad.info" + m.group(1), html.unescape(m.group(2)))
                     for m in re.finditer(r'<img src="(/web-cam/cache\?ref=[^"]+)" class="photolarge"[^>]*alt="([^"]*)"', h)]
    return _wy[site]


_wyt = {}
def wydot_rows(town):
    if town not in _wyt:
        h = http(f"https://www.wyoroad.info/pls/Browse/WRR.TownResults?SelectedTown={urllib.parse.quote(town)}")
        rows, route = [], ""
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S):
            cells = [clean(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
            if len(cells) < 4 or cells[0] == "Route":
                continue
            if len(cells) >= 6:
                route = cells[0] or route
                loc, cond, adv = cells[1], cells[2], cells[3]
                when = next((c for c in cells if re.search(r"\d{4}, \d", c)), "")
            else:
                loc, cond, adv = cells[0], cells[1], cells[2]
                when = next((c for c in cells if re.search(r"\d{4}, \d", c)), "")
            rows.append({"route": route, "loc": loc, "cond": cond, "adv": adv, "when": when})
        _wyt[town] = rows
    return _wyt[town]


_co = {}
def cdot_cams():
    if "c" not in _co:
        _co["c"] = json.loads(http("https://cotg.carsprogram.org/cameras_v1/api/cameras", timeout=40))
    return _co["c"]


def cdot_snapshot(view_url):
    m = re.search(r"/rtplive/([^/]+)/playlist\.m3u8", view_url)
    return f"https://cocam.carsprogram.org/Snapshots/{m.group(1)}.flv.png" if m else view_url


def cdot_events():
    if "e" not in _co:
        _co["e"] = json.loads(http("https://cotg.carsprogram.org/events_v1/api/eventReports", timeout=60))
    return _co["e"]


_cc3 = {}
def chain_status(dist):
    if dist not in _cc3:
        d = json.loads(http(f"https://cwwp2.dot.ca.gov/data/{dist}/cc/ccStatusD{int(dist[1:]):02d}.json", timeout=40))
        _cc3[dist] = [x["cc"] for x in d["data"]]
    return _cc3[dist]


_avy = {}
def avalanche_layer():
    if "m" not in _avy:
        _avy["m"] = json.loads(http("https://api.avalanche.org/v2/public/products/map-layer", timeout=40))
    return _avy["m"]


def in_poly(lat, lon, rings):
    inside = False
    for ring in rings:
        n = len(ring)
        for i in range(n):
            x1, y1 = ring[i][0], ring[i][1]
            x2, y2 = ring[(i + 1) % n][0], ring[(i + 1) % n][1]
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / ((y2 - y1) or 1e-12) + x1:
                inside = not inside
    return inside


def avalanche(lat, lon):
    best = None
    for f in avalanche_layer().get("features", []):
        g, p = f.get("geometry") or {}, f.get("properties") or {}
        polys = g.get("coordinates") or []
        if g.get("type") == "Polygon":
            polys = [polys]
        hit = any(in_poly(lat, lon, poly) for poly in polys)
        if hit:
            best = (f, p)
            break
        try:
            pts = [pt for poly in polys for ring in poly for pt in ring]
            d = min(km(lat, lon, pt[1], pt[0]) for pt in pts[::10])
            if d < 25 and (best is None or d < best[2]):
                best = (f, p, d)
        except ValueError:
            pass
    if not best:
        return None
    f, p = best[0], best[1]
    lvl = p.get("danger_level")
    name, color = DANGER.get(lvl, ("No rating yet", "#9aa5b1"))
    out = {"center": p.get("center"), "zone": p.get("name"), "level": lvl, "danger": name, "color": color,
           "advice": p.get("travel_advice"), "link": p.get("link"), "until": p.get("end_date"),
           "off": p.get("off_season")}
    try:
        prod = json.loads(http(f"https://api.avalanche.org/v2/public/product?type=forecast&center_id={p.get('center_id')}&zone_id={f.get('id')}", timeout=20))
        bl = clean(prod.get("bottom_line") or "")
        if bl:
            out["bottom_line"] = bl[:700]
        if prod.get("published_time"):
            out["published"] = prod["published_time"]
    except Exception:
        pass
    return out


_x = {}
_x_wait = [240]  # most seconds one run may spend waiting out X rate limits
def x_posts(handle):
    if handle in _x:
        return _x[handle]
    x = http(f"https://x.com/{handle}", timeout=30)
    x2 = x.replace("\\\\", "\x00").replace('\\"', '"').replace("\x00", "\\")
    out, seen = [], set()
    fts = list(re.finditer(r'"full_text":"((?:[^"\\]|\\.)*)"', x2))
    for k, ft in enumerate(fts):
        back = x2[max(0, ft.start() - 6000): ft.start()]
        ca = re.findall(r'"created_at_ms":(\d{12,})', back)
        if not ca:
            continue
        t = datetime.fromtimestamp(int(ca[-1]) / 1000, UTC)
        end = fts[k + 1].start() if k + 1 < len(fts) else ft.end() + 8000
        try:
            txt = json.loads('"' + ft.group(1) + '"')
        except Exception:
            txt = ft.group(1)
        txt = html.unescape(re.sub(r"\s*https://t\.co/\w+\s*$", "", txt)).strip()
        if txt.startswith("RT @") or txt[:60] in seen:
            continue
        seen.add(txt[:60])
        media = re.findall(r'"media_url_https":"(https://pbs\.twimg\.com/(?:media|amplify_video_thumb|ext_tw_video_thumb)/[^"]+)"', x2[ft.end():end])
        out.append({"handle": handle, "t": t, "text": txt, "media": media[0] if media else None})
    if not out:
        out = x_posts_embed(handle)
    out.sort(key=lambda p: p["t"], reverse=True)
    _x[handle] = out
    return out


def x_posts_embed(handle):
    """Fallback: the public embed timeline (used when X changes its profile page)."""
    u = f"https://syndication.twitter.com/srv/timeline-profile/screen-name/{handle}"
    h = ""
    while True:
        try:
            h = http(u, timeout=25)
        except Exception:
            # X rate-limits Python's HTTP client separately (429); curl usually still gets through
            try:
                import subprocess
                h = subprocess.run(["curl", "-s", "--compressed", "-m", "25", "-A", UA, u],
                                   capture_output=True, text=True, timeout=30).stdout
            except Exception:
                return []
        # both clients rate-limited: wait and ask again, within one shared time budget per run
        if not h.startswith("Rate limit") or _x_wait[0] < 30:
            break
        _x_wait[0] -= 30
        time.sleep(30)
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', h, re.S)
    if not m:
        return []
    out = []
    try:
        ents = json.loads(m.group(1))["props"]["pageProps"]["timeline"]["entries"]
    except Exception:
        return []
    for e in ents:
        tw = (e.get("content") or {}).get("tweet") or {}
        txt = tw.get("full_text") or tw.get("text")
        if not txt or txt.startswith("RT @"):
            continue
        try:
            t = datetime.strptime(tw["created_at"], "%a %b %d %H:%M:%S %z %Y")
        except Exception:
            continue
        media = [x.get("media_url_https") for x in (tw.get("entities", {}).get("media") or []) if x.get("media_url_https")]
        out.append({"handle": handle, "t": t, "text": html.unescape(re.sub(r"\s*https://t\.co/\w+\s*$", "", txt)).strip(),
                    "media": media[0] if media else None})
    return out


# ---------------------------------------------------------------- health
# Every source records whether it worked this run. The scheduled task reads data.json "live_health"
# and repairs anything marked broken (a site changed its page or API).
HEALTH = {}
def mark(source, ok, note=""):
    h = HEALTH.setdefault(source, {"ok": 0, "fail": 0, "notes": []})
    h["ok" if ok else "fail"] += 1
    if note and len(h["notes"]) < 3 and note not in h["notes"]:
        h["notes"].append(note[:160])


EXPECT = {  # source -> what it feeds, for the report
    "onthesnow": "resort cam photos", "onthesnow report": "lifts and runs open", "youtube": "Brighton/Solitude live-stream cams", "resort pages": "Sugar Bowl/Targhee cams",
    "udot cottonwood": "Cottonwood road status, parking signs and canyon cams", "udot cams": "Snowbasin road cams",
    "idaho 511": "Targhee road cams", "wydot cams": "Teton Pass cams", "wydot report": "Wyoming road report",
    "cdot cams": "Colorado road cams", "cdot events": "Colorado road status", "caltrans cams": "California road cams",
    "caltrans chains": "California chain controls", "x": "X posts", "avalanche": "avalanche danger", "photos": "photo downloads",
}


def health_report(res):
    problems = []
    for src, h in sorted(HEALTH.items()):
        if h["ok"] == 0 and h["fail"] > 0:
            problems.append({"source": src, "feeds": EXPECT.get(src, src), "level": "broken",
                             "detail": "; ".join(h["notes"]) or "returned nothing"})
        elif h["fail"] > max(2, h["ok"]):
            problems.append({"source": src, "feeds": EXPECT.get(src, src), "level": "degraded",
                             "detail": f"{h['fail']} of {h['ok'] + h['fail']} failed: " + "; ".join(h["notes"])})
    for rid, r in res.items():
        if not r["mtn"]:
            problems.append({"source": "resort cams", "feeds": rid, "level": "gap", "detail": f"{rid}: no fresh resort cam photos"})
        if not r["road"]:
            problems.append({"source": "road cams", "feeds": rid, "level": "gap", "detail": f"{rid}: no road cam photos"})
    return {"sources": HEALTH, "problems": problems,
            "status": "broken" if any(p["level"] == "broken" for p in problems) else
                      "degraded" if any(p["level"] == "degraded" for p in problems) else "ok"}


# ---------------------------------------------------------------- build
def build(out_dir, resorts_pos, log=print):
    """resorts_pos: {rid: (lat, lon)}. Writes live/*.jpg, returns {rid: {...}}."""
    ldir = os.path.join(out_dir, "live")
    os.makedirs(ldir, exist_ok=True)
    now = datetime.now(UTC)
    res = {}
    jobs = []  # (url, filename)

    def img(url, fname, alt=None):
        jobs.append((url, fname, alt))
        return "live/" + fname

    for rid, src in SOURCES.items():
        if rid not in resorts_pos:
            continue
        lat, lon = resorts_pos[rid]
        r = {"mtn": [], "road": [], "status": [], "signs": [], "x": [], "avy": None, "errors": []}
        # mountain cams
        if src.get("ots"):
            try:
                oc = ots_cams(src["ots"])
                mark("onthesnow", True) if _OTS_SEEN.get(src["ots"]) else mark("onthesnow", False, f"{src['ots']}: no cams found on page")
                for i, c in enumerate(oc):
                    r["mtn"].append({"src": img(c["url"], f"{rid}_m{i}.jpg"), "title": c["title"], "t": c["t"].isoformat(),
                                     "link": f"https://www.onthesnow.com/{src['ots']}/webcams"})
            except Exception as e:
                mark("onthesnow", False, f"{src['ots']}: {e}")
                r["errors"].append(f"resort cams: {e}")
        if src.get("yt") and len(r["mtn"]) < 4:
            try:
                yc = yt_cams(src["yt"])
                mark("youtube", bool(yc), "" if yc else f"{src['yt']}: no live streams found")
                for c in yc:
                    if len(r["mtn"]) >= 4:
                        break
                    i = len(r["mtn"])
                    r["mtn"].append({"src": img(c["url"], f"{rid}_m{i}.jpg", c["alt"]), "title": c["title"], "t": now.isoformat(),
                                     "video": c["video"], "live": True})
            except Exception as e:
                mark("youtube", False, str(e))
                r["errors"].append(f"resort live streams: {e}")
        if src.get("imgpage") and len(r["mtn"]) < 4:
            try:
                pi = page_imgs(*src["imgpage"])
                mark("resort pages", bool(pi), "" if pi else f"{src['imgpage'][0]}: no cam images found")
                for u in pi:
                    if len(r["mtn"]) >= 4:
                        break
                    i = len(r["mtn"])
                    nm = re.sub(r"[-_\d.]+jpg$", "", u.rsplit("/", 1)[-1].split("?")[0]).replace(".jpg", "") or "Resort cam"
                    nm = {"gtrcolter": "Colter", "gtrdream": "Dreamcatcher", "gtrplaza": "Plaza", "gtrsnowstick": "Snow stick",
                          "gtrsummit": "Summit"}.get(nm, nm)
                    r["mtn"].append({"src": img(u, f"{rid}_m{i}.jpg"), "title": re.sub(r"(?<=[a-z])(?=[A-Z])", " ", nm), "t": now.isoformat(),
                                     "link": src["imgpage"][0]})
            except Exception as e:
                mark("resort pages", False, str(e))
                r["errors"].append(f"resort page cams: {e}")
        if src.get("hdrelay") and len(r["mtn"]) < 4:
            try:
                ids = list(dict.fromkeys(re.findall(r"cam=(cam_\w+?)(?:&|\\|\"|$)", http(src["hdrelay"][0]))))
                mark("resort pages", bool(ids), "" if ids else f"{src['hdrelay'][0]}: no hdrelay cams found")
                ids.sort(key=lambda c: 0 if "stake" in c else 1)
                for cid in ids:
                    if len(r["mtn"]) >= 4:
                        break
                    key = re.sub(r"_\d+$", "", cid[4:]).replace(rid + "___", "")
                    title = src["hdrelay"][2].get(key, key.replace("_", " ").title())
                    i = len(r["mtn"])
                    r["mtn"].append({"src": img(f"https://watch.hdrelay.io/api/public/poster/{cid}", f"{rid}_m{i}.jpg"), "title": title,
                                     "t": now.isoformat(), "link": src["hdrelay"][1]})
            except Exception as e:
                mark("resort pages", False, str(e))
                r["errors"].append(f"resort hdrelay cams: {e}")
        # lifts and runs (resort-reported, via OnTheSnow)
        rslug = src.get("report", src.get("ots"))
        if rslug:
            try:
                r["report"] = ots_report(rslug)
                mark("onthesnow report", bool(r["report"]), "" if r["report"] else f"{rslug}: lift/run numbers not found on page")
            except Exception as e:
                mark("onthesnow report", False, f"{rslug}: {e}")
                r["errors"].append(f"lift report: {e}")
        # road cams
        n = 0
        for spec in src.get("road", []):
            try:
                kind = spec[0]
                if kind == "cc":
                    cams = cottonwood()["cams"][spec[1]]
                    pick = cams[1:] if len(cams) > 4 else cams
                    pick = [pick[i] for i in sorted({0, len(pick) // 3, 2 * len(pick) // 3, len(pick) - 1}) if i < len(pick)][::-1]
                    lst = [(u, t) for u, t in pick]
                elif kind == "udot":
                    lst = [(f"https://www.udottraffic.utah.gov/map/Cctv/{cid}", name) for cid, name in spec[1]]
                elif kind == "idaho":
                    lst = [(f"https://511.idaho.gov/map/Cctv/{cid}", name) for cid, name in spec[1]]
                elif kind == "wydot":
                    lst = []
                    for site in spec[1]:
                        lst += wydot_site(site)
                elif kind == "cdot":
                    by = {c["id"]: c for c in cdot_cams()}
                    lst = [(cdot_snapshot(by[i]["views"][0]["url"]), by[i]["name"], by[i]["views"][0]["url"]) for i in spec[1] if i in by and by[i].get("views")]
                elif kind == "cdotq1":
                    lst = [(cdot_snapshot(c["views"][0]["url"]), c["name"], c["views"][0]["url"]) for c in cdot_cams()
                           if c.get("views") and c.get("active", True) and re.search(spec[1], c["name"], re.I)][:1]
                elif kind == "cdotq":
                    lst = [(cdot_snapshot(c["views"][0]["url"]), c["name"], c["views"][0]["url"]) for c in cdot_cams()
                           if c.get("views") and c.get("active", True) and re.search(spec[1], c["name"], re.I)][:3]
                elif kind == "ct":
                    sm = caltrans_streams()
                    lst = [(u, t, sm.get(u)) for u, t in spec[1]]
                else:
                    lst = []
                rk = {"cc": "udot cottonwood", "udot": "udot cams", "idaho": "idaho 511", "wydot": "wydot cams", "cdot": "cdot cams",
                      "cdotq": "cdot cams", "cdotq1": "cdot cams", "ct": "caltrans cams"}.get(kind, kind)
                mark(rk, bool(lst), "" if lst else f"{rid}: no cams matched")
                for item in lst:
                    u, title = item[0], item[1]
                    vid = item[2] if len(item) > 2 and item[2] and ".m3u8" in item[2] else None
                    if n >= 4:
                        break
                    c = {"src": img(u, f"{rid}_r{n}.jpg"), "title": title, "t": now.isoformat(), "link": u}
                    if vid:
                        c["video"] = vid
                    r["road"].append(c)
                    n += 1
            except Exception as e:
                mark({"cc": "udot cottonwood", "udot": "udot cams", "idaho": "idaho 511", "wydot": "wydot cams", "cdot": "cdot cams",
                      "cdotq": "cdot cams", "cdotq1": "cdot cams", "ct": "caltrans cams"}.get(spec[0], spec[0]), False, f"{rid}: {e}")
                r["errors"].append(f"road cams {spec[0]}: {e}")
        # road status
        for spec in src.get("status", []):
            try:
                kind = spec[0]
                n0 = len(r["status"])
                if kind == "cc":
                    v = cottonwood()
                    mark("udot cottonwood", bool(v["cams"].get(LCC)) and bool(v["signs"]),
                         "" if v["cams"].get(LCC) and v["signs"] else "page layout changed: cams or signs not found")
                    for p in v["posts"]:
                        r["status"].append({"when": p["when"], "text": p["text"], "src": "UDOT Cottonwood Canyons"})
                    r["signs"] = v["signs"]
                elif kind == "wydot":
                    rows_ = wydot_rows(spec[1])
                    mark("wydot report", bool(rows_), "" if rows_ else "road report table not found")
                    for row in rows_:
                        if re.search(spec[2], row["route"], re.I):
                            adv = "" if row["adv"] in ("None", "") else f" · {row['adv']}"
                            r["status"].append({"when": row["when"], "text": f"{row['route']} {row['loc']}: {row['cond']}{adv}", "src": "WYDOT"})
                elif kind == "cdot":
                    routes, (s, w, nn, e) = spec[1], spec[2]
                    seen = set()
                    wx = re.compile(r"Traction|Chain|Icy|Snow|Slush|Closed|Closure|Safety|Wet|Dry|Avalanche|Wind|Visibility", re.I)
                    _ev = cdot_events()
                    mark("cdot events", bool(_ev), "" if _ev else "no events returned")
                    evs = sorted(_ev, key=lambda x: (0 if wx.search(json.dumps(x.get("eventDescription", {}))) else 1, x.get("priority", 9)))
                    for ev in evs:
                        loc, b = ev.get("location") or {}, ev.get("bounds") or {}
                        if loc.get("routeDesignator") not in routes:
                            continue
                        if b and (b.get("maxLat", 0) < s or b.get("minLat", 99) > nn or b.get("maxLon", 0) < w or b.get("minLon", 0) > e):
                            continue
                        d = ev.get("eventDescription") or {}
                        txt = clean(d.get("tooltip") or d.get("descriptionHeader") or "")
                        brief = clean(d.get("descriptionBrief") or "")
                        line = f"{txt} ({brief})" if brief and brief not in txt else txt
                        if line and line not in seen:
                            seen.add(line)
                            r["status"].append({"when": "", "text": line, "src": "CDOT COtrip"})
                        if len(seen) >= 5:
                            break
                elif kind == "chain":
                    _, dist, routes, clat, clon, rad = spec
                    worst = {}
                    _cs = chain_status(dist)
                    mark("caltrans chains", bool(_cs), "" if _cs else "no stations returned")
                    for c in _cs:
                        l = c.get("location", {})
                        try:
                            d = km(clat, clon, float(l["latitude"]), float(l["longitude"]))
                        except (KeyError, ValueError):
                            continue
                        if l.get("route") not in routes or d > rad or c.get("inService") != "true":
                            continue
                        sd = c.get("statusData", {})
                        code = sd.get("status", "")
                        rank = CHAIN_RANK.get(code, -1)
                        key = l["route"]
                        if key not in worst or rank > worst[key][0]:
                            ts = sd.get("statusTimestamp", {})
                            worst[key] = (rank, code, l.get("locationName", ""), f'{ts.get("statusDate", "")} {ts.get("statusTime", "")}'.strip())
                    for route, (rank, code, where, ts) in sorted(worst.items()):
                        txt = CHAIN.get(code) if code in CHAIN else (code or "No report")
                        place = f" (worst at {where})" if rank > 0 else ""
                        r["status"].append({"when": ts, "text": f"{route}: {txt}{place}", "src": "Caltrans chain controls",
                                            "level": rank})
            except Exception as e:
                mark({"cc": "udot cottonwood", "wydot": "wydot report", "cdot": "cdot events", "chain": "caltrans chains"}.get(spec[0], spec[0]), False, f"{rid}: {e}")
                r["errors"].append(f"road status {spec[0]}: {e}")
        # X posts
        posts = []
        for handle, pat in src.get("x", []):
            try:
                xp = x_posts(handle)
                if handle not in _X_MARKED:
                    _X_MARKED.add(handle)
                    mark("x", bool(xp), "" if xp else f"@{handle}: no posts parsed (X page format may have changed)")
                for p in xp:
                    if now - p["t"] > timedelta(days=4):
                        continue
                    if pat and not re.search(pat, p["text"], re.I):
                        continue
                    posts.append(p)
            except Exception as e:
                if handle not in _X_MARKED:
                    _X_MARKED.add(handle)
                    mark("x", False, f"@{handle}: {e}")
                r["errors"].append(f"X @{handle}: {e}")
        posts.sort(key=lambda p: p["t"], reverse=True)
        for i, p in enumerate(posts[:3]):
            item = {"handle": p["handle"], "t": p["t"].isoformat(), "text": p["text"][:500],
                    "url": f"https://x.com/{p['handle']}"}
            if p.get("media") and i < 2:
                item["img"] = img(p["media"] + ("?name=small" if "pbs.twimg.com/media" in p["media"] else ""), f"{rid}_x{i}.jpg")
            r["x"].append(item)
        # avalanche
        try:
            r["avy"] = avalanche(lat, lon)
            mark("avalanche", bool(r["avy"]), "" if r["avy"] else f"{rid}: no zone found")
        except Exception as e:
            mark("avalanche", False, str(e))
            r["errors"].append(f"avalanche: {e}")
        res[rid] = r

    # download every image in parallel; drop the ones that fail
    ok = {}
    def dl(job):
        u, f, alt = job
        for url in [u, u] + ([alt] if alt else []):  # retry once: some cam hosts reset connections intermittently
            try:
                save_jpg(url, os.path.join(ldir, f))
                return f, True
            except Exception as e:
                err = str(e)[:80]
                time.sleep(2)
        return f, err
    with ThreadPoolExecutor(10) as ex:
        for f, st in ex.map(dl, jobs):
            ok[f] = st
            mark("photos", st is True, "" if st is True else f"{f}: {st}")
    bad = 0
    for rid, r in res.items():
        for k in ("mtn", "road"):
            keep = []
            for c in r[k]:
                if ok.get(c["src"][5:]) is True:
                    keep.append(c)
                else:
                    bad += 1
            r[k] = keep
        for p in r["x"]:
            if "img" in p and ok.get(p["img"][5:]) is not True:
                p.pop("img")
        if r["errors"]:
            log(f"Live {rid}: " + "; ".join(r["errors"]))
    log(f"Live: {sum(1 for v in ok.values() if v is True)} photos saved, {bad} cams unavailable")
    # remove photos left over from earlier runs that this run did not refresh
    for f in os.listdir(ldir):
        if ok.get(f) is not True:
            try:
                os.remove(os.path.join(ldir, f))
            except OSError:
                pass
    health = health_report(res)
    for p in health["problems"]:
        if p["level"] != "gap":
            log(f"Live source {p['level']}: {p['source']} ({p['feeds']}): {p['detail']}")
    return {"as_of": now.isoformat(), "resorts": res, "health": health}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from snow import RESORTS
    out = sys.argv[1] if len(sys.argv) > 1 else "liveout"
    t0 = time.time()
    d = build(out, {p[0]: (p[3], p[4]) for p in RESORTS})
    json.dump(d, open(os.path.join(out, "live.json"), "w"), indent=1, default=str)
    for rid, r in d["resorts"].items():
        print(f"{rid:11s} mtn={len(r['mtn'])} road={len(r['road'])} status={len(r['status'])} x={len(r['x'])} avy={(r['avy'] or {}).get('danger')}")
    print(f"{time.time() - t0:.0f}s")
