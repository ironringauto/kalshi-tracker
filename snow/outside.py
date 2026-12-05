"""Outside forecasts to compare against ours: OpenSnow (free public 1-5 / 6-10 day totals) and
Snow-Forecast.com (per-day snowfall at the top of the mountain). Read-only, one page per resort per run.

log_outside(data, path): appends one row per resort per source to a CSV log (with our own numbers alongside),
so verify.py can score everyone against measured snowfall once the days have passed.
"""
import csv, json, os, re, time, urllib.error, urllib.request
from datetime import datetime, timezone, date, timedelta

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
OPENSNOW = {"snowbird": "snowbird", "brighton": "brighton", "solitude": "solitude", "snowbasin": "snowbasin",
            "jackson": "jacksonhole", "targhee": "grandtarghee", "winterpark": "winterpark", "copper": "copper",
            "abasin": "arapahoebasin", "steamboat": "steamboat", "eldora": "eldora", "snowmass": "snowmass",
            "palisades": "palisadestahoe", "sugarbowl": "sugarbowl", "sierra": "sierraattahoe", "mammoth": "mammothmountain"}
SNOWFC = {"snowbird": "Snowbird", "brighton": "Brighton-Resort", "solitude": "Solitude", "snowbasin": "Snow-Basin",
          "jackson": "Jackson-Hole", "targhee": "Grand-Targhee", "winterpark": "Winter-Park", "copper": "Copper-Mountain",
          "abasin": "Arapahoe-Basin", "steamboat": None, "eldora": "Eldora-Mountain-Resort", "snowmass": "Snowmass",
          "palisades": "Squaw-Valley", "sugarbowl": "Sugar-Bowl", "sierra": "Sierra-at-Tahoe", "mammoth": "Mammoth-Mountain"}


def http(u):
    req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def opensnow(slug):
    """Free public totals: {'d1_5': in, 'd1_5_lo', 'd1_5_hi', 'd6_10': in}."""
    # The bare /location/<slug> URL is now blocked by Cloudflare for this host; /snow-summary is what it
    # redirected to, and Cloudflare blocks it intermittently, so retry a few times on 403.
    for attempt in range(4):
        try:
            s = http(f"https://opensnow.com/location/{slug}/snow-summary")
            break
        except urllib.error.HTTPError as e:
            if e.code != 403 or attempt == 3:
                raise
            time.sleep(3)
    m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', s, re.S)
    arr = json.loads(m.group(1))
    val = lambda i: arr[i] if isinstance(i, int) and 0 <= i < len(arr) else i
    out = {}
    for v in arr:
        if isinstance(v, dict) and "precip_snow" in v and "display_at_local_label" in v:
            lab = val(v["display_at_local_label"])
            if lab == "Next 1-5 Days" and "d1_5" not in out:
                out.update(d1_5=val(v["precip_snow"]), d1_5_lo=val(v.get("precip_snow_min")), d1_5_hi=val(v.get("precip_snow_max")))
            elif lab == "Next 6-10 Days" and "d6_10" not in out:
                out["d6_10"] = val(v["precip_snow"])
    if "d1_5" not in out:
        raise ValueError("no 1-5 day total found")
    return out


def snowforecast(slug):
    """Per local day snowfall at the top lift, inches: {'YYYY-MM-DD': in}."""
    s = http(f"https://www.snow-forecast.com/resorts/{slug}/6day/top")
    heads = re.findall(r'data-column-head=""[^>]*?colspan="(\d+)"[^>]*?data-date="([\d-]+)"|'
                       r'colspan="(\d+)" data-column-head="" data-date="([\d-]+)"', s)
    cols = []
    for a, b, c, d in heads:
        n, dt = (int(a), b) if a else (int(c), d)
        cols += [dt] * n
    i = s.find('data-row="snow"')
    row = s[i:s.find("</tr>", i)]
    cells = re.findall(r'<div class="snow-amount"[^>]*>(.*?)</div>', row, re.S)
    vals = []
    for c in cells:
        t = re.sub(r"<[^>]+>", "", c).strip().replace("—", "0").replace("-", "0")
        try:
            vals.append(float(t))
        except ValueError:
            vals.append(0.0)
    unit_in = 'class="snowu">in<' in row
    out = {}
    for dt, v in zip(cols, vals):
        out[dt] = round(out.get(dt, 0) + (v if unit_in else v / 2.54), 1)
    if not out:
        raise ValueError("no snow row parsed")
    return out


def fetch_all(log=print):
    res, health = {}, {}
    for rid in OPENSNOW:
        r = {}
        try:
            r["opensnow"] = opensnow(OPENSNOW[rid]); health[f"opensnow {rid}"] = "ok"
        except Exception as e:
            health[f"opensnow {rid}"] = f"{type(e).__name__}: {str(e)[:80]}"
        try:
            if SNOWFC.get(rid):
                r["snowfc"] = snowforecast(SNOWFC[rid]); health[f"snowfc {rid}"] = "ok"
        except Exception as e:
            health[f"snowfc {rid}"] = f"{type(e).__name__}: {str(e)[:80]}"
        res[rid] = r
    return res, health


def our_daily(resort):
    """Our forecast per calendar day (overnight to 9 AM + daytime), and 5-day total."""
    return {d["date"]: round(d["ovn"] + d.get("day", 0), 1) for d in resort["days"]}, resort["total5"]


def log_outside(data, outside, path):
    """Append rows: issued_utc, resort, source, kind (day|d1_5|d6_10), date_or_range, inches."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    new = not os.path.exists(path)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["issued_utc", "resort", "source", "kind", "target", "inches"])
        for r in data["resorts"]:
            rid = r["id"]
            daily, tot5 = our_daily(r)
            for dt, v in daily.items():
                w.writerow([now, rid, "ours", "day", dt, v])
                nws = next((d.get("nws_ovn") for d in r["days"] if d["date"] == dt), None)
                if nws is not None:
                    w.writerow([now, rid, "nws", "day", dt, nws])
            w.writerow([now, rid, "ours", "d1_5", "", tot5])
            o = outside.get(rid, {})
            if o.get("opensnow"):
                w.writerow([now, rid, "opensnow", "d1_5", "", o["opensnow"]["d1_5"]])
                if o["opensnow"].get("d6_10") is not None:
                    w.writerow([now, rid, "opensnow", "d6_10", "", o["opensnow"]["d6_10"]])
            for dt, v in (o.get("snowfc") or {}).items():
                w.writerow([now, rid, "snowforecast", "day", dt, v])
            if o.get("snowfc"):
                first = sorted(o["snowfc"])
                w.writerow([now, rid, "snowforecast", "d1_5", "", round(sum(o["snowfc"][d] for d in first[1:6]), 1)])
