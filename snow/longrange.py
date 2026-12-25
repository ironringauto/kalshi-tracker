"""Long-range outlook for the Snow Tracker: days 8 to 15, as odds instead of inches.

Past about a week, one model run cannot say how much snow falls on which day. What still has skill is the share
of an ensemble (the same model run many times from slightly different starts) that brings a storm. This module reads
NOAA's GEFS ensemble (31 runs, 0.5 degree grid, 16 days) from NOAA's public archive on AWS and counts, for each
region and day, how many runs show snow and how many show a bigger storm. It also reads the official NOAA Climate
Prediction Center 8-14 day outlook for each region.

Used by snow.py. Runnable alone: python3 longrange.py
"""
import json, math, os, subprocess, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

UA = {"User-Agent": "RyanSnowTracker/1.0 (personal snow alerts)"}
S3 = "https://noaa-gefs-pds.s3.amazonaws.com"
CPC = "https://mapservices.weather.noaa.gov/vector/rest/services/outlooks/cpc_8_14_day_outlk/MapServer"
MEMBERS = ["gec00"] + [f"gep{i:02d}" for i in range(1, 31)]
FIRST_DAY, LAST_DAY = 8, 15   # days ahead of today (UTC dates; a UTC day is about 5 PM to 5 PM Mountain)
# Liquid per day on the model's coarse grid, which smooths the mountains out. Roughly 2 in of snow at a resort,
# and roughly 6 in or more. These are rough on purpose: the strip shows odds, not amounts.
SNOW_IN, BIG_IN = 0.05, 0.20


def http(url, rng=None, tries=3, timeout=60):
    err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=dict(UA, Range=f"bytes={rng[0]}-{rng[1]}") if rng else UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"{url.split('?')[0]} -> {err}")


def latest_run(now):
    """Newest GEFS run whose last file (member 30, hour 384) is posted."""
    t = now.replace(minute=0, second=0, microsecond=0)
    t -= timedelta(hours=t.hour % 6)
    for _ in range(6):
        d, h = t.strftime("%Y%m%d"), t.strftime("%H")
        try:
            http(f"{S3}/gefs.{d}/{h}/atmos/pgrb2ap5/gep30.t{h}z.pgrb2a.0p50.f384.idx", tries=1, timeout=20)
            return t
        except Exception:
            t -= timedelta(hours=6)
    raise RuntimeError("no complete GEFS run found")


def fetch(run, member, fh, want_t700):
    """GRIB bytes for one member and forecast hour: 6-hour precipitation, plus 700 mb temperature if asked."""
    d, h = run.strftime("%Y%m%d"), run.strftime("%H")
    url = f"{S3}/gefs.{d}/{h}/atmos/pgrb2ap5/{member}.t{h}z.pgrb2a.0p50.f{fh:03d}"
    lines = http(url + ".idx").decode().splitlines()
    out = b""
    for i, ln in enumerate(lines):
        p = ln.split(":")
        if len(p) < 6:
            continue
        if (p[3] == "APCP" and p[5].startswith(f"{fh - 6}-{fh} hour")) or (want_t700 and p[3] == "TMP" and p[4] == "700 mb"):
            end = int(lines[i + 1].split(":")[1]) - 1 if i + 1 < len(lines) else ""
            out += http(url, rng=(int(p[1]), end))
    return out


def point_values(blob, pts):
    """{'tp': [mm at each point], 't700': [deg C at each point]} from the GRIB messages in blob (bilinear)."""
    import pygrib
    path = f"/tmp/gefs_{os.getpid()}_{id(blob)}.grb2"
    with open(path, "wb") as f:
        f.write(blob)
    out = {}
    try:
        for m in pygrib.open(path):
            v = m.values
            if hasattr(v, "filled"):
                v = v.filled(0)
            ny, nx = v.shape
            lat0, lat1 = m["latitudeOfFirstGridPointInDegrees"], m["latitudeOfLastGridPointInDegrees"]
            dlat, dlon = (lat1 - lat0) / (ny - 1), 360.0 / nx
            key = "tp" if m.shortName == "tp" else "t700"
            vals = []
            for la, lo in pts:
                fy, fx = (la - lat0) / dlat, (lo % 360) / dlon
                y0, x0 = int(math.floor(fy)), int(math.floor(fx))
                wy, wx = fy - y0, fx - x0
                y1, x1 = min(y0 + 1, ny - 1), (x0 + 1) % nx
                vals.append(float(v[y0, x0] * (1 - wy) * (1 - wx) + v[y0, x1] * (1 - wy) * wx
                                  + v[y1, x0] * wy * (1 - wx) + v[y1, x1] * wy * wx))
            out[key] = [x - 273.15 for x in vals] if key == "t700" else vals
    finally:
        os.remove(path)
    return out


def fetch_cpc(lat, lon):
    """Official NOAA 8-14 day outlook at a point: which way it leans for precipitation and temperature."""
    out = {}
    for layer, key in ((1, "precip"), (0, "temp")):
        q = urllib.parse.urlencode({"geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326,
                                    "spatialRel": "esriSpatialRelIntersects", "outFields": "start_date,end_date,prob,cat",
                                    "returnGeometry": "false", "f": "json"})
        fs = json.loads(http(f"{CPC}/{layer}/query?{q}", timeout=30)).get("features") or []
        if fs:
            a = max((f["attributes"] for f in fs), key=lambda x: x.get("prob") or 0)
            out[key] = {"cat": a.get("cat"), "prob": a.get("prob")}
            for k in ("start_date", "end_date"):
                if a.get(k):
                    out[k[:-5]] = datetime.fromtimestamp(a[k] / 1000, timezone.utc).date().isoformat()
        else:
            out[key] = None  # the point is in an "equal chances" area: no lean either way
    return out


def cpc_text(c):
    if not c:
        return ""
    words = {"precip": {"Above": "wetter than normal", "Below": "drier than normal", "Normal": "near-normal precipitation"},
             "temp": {"Above": "warmer than normal", "Below": "colder than normal", "Normal": "near-normal temperatures"}}
    bits = []
    for key in ("precip", "temp"):
        v = c.get(key)
        if v and v.get("cat") in words[key]:
            bits.append(f'{words[key][v["cat"]]} ({v["prob"]:.0f}% chance)')
        else:
            bits.append("no lean on " + ("precipitation" if key == "precip" else "temperature"))
    span = ""
    if c.get("start") and c.get("end"):
        a, b = date.fromisoformat(c["start"]), date.fromisoformat(c["end"])
        span = f' for {a.strftime("%b %-d")} to {b.strftime("%b %-d")}'
    return f"NOAA's official 8-14 day outlook{span}: {bits[0]}, {bits[1]}."


def summarize(days):
    """One plain sentence for a region's strip."""
    if not days:
        return ""
    top = max(days, key=lambda d: d["p_snow"])
    if top["p_snow"] < 30:
        return f'Quiet stretch: no day has better than a {max(top["p_snow"], 5)}% chance of snow.'
    i = days.index(top)
    lo = hi = i
    cut = max(30, top["p_snow"] - 15)
    while lo > 0 and days[lo - 1]["p_snow"] >= cut:
        lo -= 1
    while hi < len(days) - 1 and days[hi + 1]["p_snow"] >= cut:
        hi += 1
    when = days[lo]["label"] if lo == hi else f'{days[lo]["label"]} to {days[hi]["label"]}'
    big = max(d["p_big"] for d in days[lo:hi + 1])
    txt = f'Best chance of snow: {when} ({top["p_snow"]}% of model runs show snow'
    txt += f', {big}% a bigger storm).' if big >= 10 else ', few show a big storm).'
    wet = [d for d in days[lo:hi + 1] if d["p_snow"] >= 30]
    if wet and sum(d["p_warm"] for d in wet) / len(wet) >= 50:
        txt += " Most of those runs are warm enough for rain at mid-mountain."
    return txt


def build(resorts, now=None, log=print):
    """resorts: tuples like snow.RESORTS (id, name, region, lat, lon, elevation ft, ...). Returns the outlook dict."""
    try:
        import pygrib  # noqa: F401
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--break-system-packages", "pygrib"], check=False)
    now = now or datetime.now(timezone.utc)
    run = latest_run(now)
    today = now.date()
    days = [today + timedelta(days=k) for k in range(FIRST_DAY, LAST_DAY + 1)]
    end = run + timedelta(hours=384)
    days = [d for d in days if datetime(d.year, d.month, d.day, tzinfo=timezone.utc) + timedelta(days=1) <= end]
    if not days:
        raise RuntimeError("GEFS run does not reach the long range")
    # each UTC day = the four 6-hour buckets ending 06, 12, 18 and 00 UTC
    jobs = []
    for di, d in enumerate(days):
        d0 = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
        for k in (6, 12, 18, 24):
            fh = int((d0 + timedelta(hours=k) - run).total_seconds() // 3600)
            jobs += [(mi, di, fh, k == 12) for mi in range(len(MEMBERS))]
    pts = [(p[3], p[4]) for p in resorts]

    def one(j):
        mi, di, fh, t7 = j
        try:
            return j, point_values(fetch(run, MEMBERS[mi], fh, t7), pts)
        except Exception as e:
            return j, {"err": str(e)}
    with ThreadPoolExecutor(24) as ex:
        res = list(ex.map(one, jobs))
    nm, nd, npt = len(MEMBERS), len(days), len(pts)
    tp = [[[0.0] * npt for _ in range(nd)] for _ in range(nm)]
    got = [[0] * nd for _ in range(nm)]
    t7 = [[[None] * npt for _ in range(nd)] for _ in range(nm)]
    bad = 0
    for (mi, di, fh, _), v in res:
        if "tp" not in v:
            bad += 1
            continue
        got[mi][di] += 1
        for k in range(npt):
            tp[mi][di][k] += max(v["tp"][k], 0.0)
        if "t700" in v:
            t7[mi][di] = v["t700"]
    if bad:
        log(f"Long range: {bad} of {len(jobs)} ensemble files missing")
    regions = {}
    for reg in dict.fromkeys(p[2] for p in resorts):
        idx = [k for k, p in enumerate(resorts) if p[2] == reg]
        elev_m = sum(resorts[k][5] for k in idx) / len(idx) * 0.3048
        out_days = []
        for di, d in enumerate(days):
            n = snow = big = warm = wet = 0
            amounts = []
            for mi in range(nm):
                if got[mi][di] < 4:
                    continue
                n += 1
                liq = sum(tp[mi][di][k] for k in idx) / len(idx) / 25.4
                amounts.append(liq)
                t = [t7[mi][di][k] for k in idx if t7[mi][di][k] is not None]
                # snow level: about 1,000 ft under the freezing level, from the 700 mb (about 10,000 ft) temperature
                rain = bool(t) and (3000 + (sum(t) / len(t)) / 6.5 * 1000 - 300) > elev_m
                if liq >= SNOW_IN:
                    wet += 1
                    warm += rain
                    if not rain:
                        snow += 1
                        big += liq >= BIG_IN
            if n < 10:
                continue
            amounts.sort()
            out_days.append({"date": d.isoformat(), "label": d.strftime("%a %b %-d"), "dow": d.strftime("%a"), "dnum": d.strftime("%-d"),
                             "ahead": (d - today).days, "n": n, "p_snow": round(100 * snow / n), "p_big": round(100 * big / n),
                             "p_wet": round(100 * wet / n), "p_warm": round(100 * warm / wet) if wet else 0,
                             "liq_med": round(amounts[len(amounts) // 2], 2)})
        cpc = None
        try:
            cpc = fetch_cpc(resorts[idx[0]][3], resorts[idx[0]][4])
        except Exception as e:
            log(f"Long range: NOAA 8-14 day outlook {reg}: {e}")
        regions[reg] = {"days": out_days, "summary": summarize(out_days), "cpc": cpc, "cpc_text": cpc_text(cpc)}
    if not any(r["days"] for r in regions.values()):
        raise RuntimeError("no usable ensemble data")
    return {"run": run.isoformat(), "members": nm, "first_day": FIRST_DAY, "last_day": LAST_DAY, "regions": regions}


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import snow
    t0 = time.time()
    r = build(snow.RESORTS)
    print(json.dumps(r, indent=1))
    print(f"{time.time() - t0:.0f} s", file=sys.stderr)
