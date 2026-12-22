"""Forecast verification: how close were the weather models (and our blend) to what actually fell?

Observed truth = the nearest SNOTEL station (USDA): daily precipitation (PRCP, inches of water),
snow water gain (WTEQ) and snow depth (SNWD). Forecasts = Open-Meteo "previous runs" archive: what each
model predicted 1 and 3 days ahead for each day (precipitation_previous_day1 / _day3), at the station's
spot and elevation.

Usage:
  python3 verify.py backtest --start 2026-11-01 --end 2026-12-01 --out DIR   # writes DIR/verify.json + prints summary
Output feeds the blend weights in snow.py (weights.json) and the accuracy scorecard on the page.
"""
import json, math, os, statistics, sys, urllib.parse
from datetime import date, datetime, timedelta
from collections import defaultdict
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import snow  # RESORTS, get(), km()

MODELS = {"ecmwf_ifs025": "ECMWF", "gfs_seamless": "GFS/HRRR", "icon_seamless": "ICON",
          "gem_seamless": "GEM", "ncep_nbm_conus": "NBM"}
AWDB = "https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1"
WET = 0.10   # inches of water: a day that counts as "it snowed/rained" (~1-1.5" of snow)


def stations():
    st = snow.get(AWDB + "/stations?" + urllib.parse.urlencode(
        {"stationTriplets": "*:UT:SNTL,*:WY:SNTL,*:CO:SNTL,*:CA:SNTL,*:ID:SNTL", "activeOnly": "true"}))
    out = {}
    for p in snow.RESORTS:
        best = None
        for s in st:
            try:
                d = snow.km(p[3], p[4], float(s["latitude"]), float(s["longitude"]))
            except (KeyError, TypeError, ValueError):
                continue
            if d < 15 and (best is None or d < best[0]):
                best = (d, s["stationTriplet"], s.get("name", ""), float(s.get("elevation") or 0),
                        float(s["latitude"]), float(s["longitude"]))
        if best:
            out[p[0]] = best
    return out


def observed(near, start, end):
    trips = sorted({v[1] for v in near.values()})
    data = snow.get(AWDB + "/data?" + urllib.parse.urlencode({
        "stationTriplets": ",".join(trips), "elements": "PRCP,WTEQ,SNWD", "duration": "DAILY",
        "beginDate": str(start - timedelta(days=1)), "endDate": str(end + timedelta(days=1))}))
    obs = defaultdict(dict)  # trip -> date -> {PRCP, WTEQ, SNWD}
    for r in data:
        for el in r.get("data", []):
            code = el["stationElement"]["elementCode"]
            for v in el.get("values", []):
                if v.get("value") is not None:
                    obs[r["stationTriplet"]].setdefault(v["date"], {})[code] = float(v["value"])
    return obs


def forecasts(near, start, end, tzs):
    """model -> rid -> lead -> {date: inches of water}. Station location + elevation, local-day sums."""
    rids = list(near)
    out = {}
    for m, name in MODELS.items():
        q = dict(latitude=",".join(f"{near[r][4]:.4f}" for r in rids),
                 longitude=",".join(f"{near[r][5]:.4f}" for r in rids),
                 elevation=",".join(str(round(near[r][3] * 0.3048)) for r in rids),
                 hourly="precipitation_previous_day1,precipitation_previous_day3", models=m,
                 start_date=str(start), end_date=str(end), timezone="GMT")
        try:
            res = snow.get("https://previous-runs-api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q), tries=3)
        except Exception as e:
            print(f"  {name}: {e}", file=sys.stderr)
            continue
        res = res if isinstance(res, list) else [res]
        for rid, r in zip(rids, res):
            tz = ZoneInfo(tzs[rid])
            h = r.get("hourly") or {}
            for lead in (1, 3):
                vals = h.get(f"precipitation_previous_day{lead}") or []
                day = defaultdict(float); cnt = defaultdict(int)
                for t, v in zip(h.get("time", []), vals):
                    if v is None:
                        continue
                    lt = datetime.fromisoformat(t).replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
                    day[lt.date().isoformat()] += v / 25.4; cnt[lt.date().isoformat()] += 1
                out.setdefault(name, {}).setdefault(rid, {})[lead] = {d: v for d, v in day.items() if cnt[d] >= 20}
    return out


def score(pairs):
    """pairs: [(fcst, obs)] in inches of water."""
    if not pairs:
        return None
    f = [a for a, b in pairs]; o = [b for a, b in pairs]
    wet_o = [i for i, b in enumerate(o) if b >= WET]
    wet_f = [i for i, a in enumerate(f) if a >= WET]
    hit = len(set(wet_o) & set(wet_f))
    return {"n": len(pairs), "mae": round(statistics.mean(abs(a - b) for a, b in pairs), 3),
            "bias": round(sum(f) / sum(o), 2) if sum(o) > 0.05 else None,
            "fc_total": round(sum(f), 2), "obs_total": round(sum(o), 2),
            "caught": f"{hit}/{len(wet_o)}", "false_alarms": len(set(wet_f) - set(wet_o)),
            "pod": round(hit / len(wet_o), 2) if wet_o else None}


def backtest(start, end, outdir):
    tzs = {p[0]: snow.REGION_TZ[p[2]] for p in snow.RESORTS}
    near = stations()
    obs = observed(near, start, end)
    fc = forecasts(near, start, end, tzs)
    days = [str(start + timedelta(days=i)) for i in range((end - start).days + 1)]
    # SNOTEL daily PRCP for date D: check which alignment (D or D+1) matches models best, then use it for all
    rows = []  # (rid, region, date, lead, model, fcst, obs)
    shifts = {}
    for shift in (0, 1):
        err = []
        for rid, (d, trip, *_rest) in near.items():
            for dd in days:
                od = str(date.fromisoformat(dd) + timedelta(days=shift))
                ob = obs.get(trip, {}).get(od, {}).get("PRCP")
                fv = [fc[m][rid][1].get(dd) for m in fc if rid in fc[m] and fc[m][rid][1].get(dd) is not None]
                if ob is not None and fv:
                    err.append(abs(statistics.median(fv) - ob))
        shifts[shift] = statistics.mean(err) if err else 9e9
    shift = min(shifts, key=shifts.get)
    region = {p[0]: p[2] for p in snow.RESORTS}
    for rid, (d, trip, sname, selev, *_r) in near.items():
        for dd in days:
            od = str(date.fromisoformat(dd) + timedelta(days=shift))
            ob = obs.get(trip, {}).get(od, {}).get("PRCP")
            if ob is None:
                continue
            for lead in (1, 3):
                vals = {}
                for m in fc:
                    v = fc[m].get(rid, {}).get(lead, {}).get(dd)
                    if v is not None:
                        vals[m] = v
                        rows.append((rid, region[rid], dd, lead, m, v, ob))
                if len(vals) >= 3:
                    rows.append((rid, region[rid], dd, lead, "Blend (median)", statistics.median(vals.values()), ob))
                    rows.append((rid, region[rid], dd, lead, "Average", statistics.mean(vals.values()), ob))
    # summaries
    summ = {"start": str(start), "end": str(end), "shift_days": shift, "wet_threshold_in": WET,
            "stations": {rid: {"station": v[2], "km": round(v[0], 1), "elev_ft": v[3]} for rid, v in near.items()},
            "by_model": {}, "by_region": {}, "by_resort": {}}
    def group(key):
        g = defaultdict(list)
        for r in rows:
            g[key(r)].append((r[5], r[6]))
        return {k: score(v) for k, v in g.items()}
    summ["by_model"] = {f"{m} d{l}": s for (m, l), s in group(lambda r: (r[4], r[3])).items()}
    summ["by_region"] = {f"{reg} {m} d{l}": s for (reg, m, l), s in group(lambda r: (r[1], r[4], r[3])).items()}
    summ["by_resort"] = {f"{rid} {m} d{l}": s for (rid, m, l), s in group(lambda r: (r[0], r[4], r[3])).items()}
    # snow depth check: storm days, observed depth gain vs liquid (gives a real-world snow ratio incl. settling)
    sd = []
    for rid, (d, trip, *_r) in near.items():
        o = obs.get(trip, {})
        for dd in days:
            od = str(date.fromisoformat(dd) + timedelta(days=shift))
            prev = str(date.fromisoformat(od) - timedelta(days=1))
            p, a, b = o.get(od, {}).get("PRCP"), o.get(prev, {}).get("SNWD"), o.get(od, {}).get("SNWD")
            if p and p >= 0.3 and a is not None and b is not None and b > a:
                sd.append((rid, dd, p, b - a))
    summ["depth_per_inch_water"] = {reg: round(statistics.median([g / p for rid, dd, p, g in sd if region[rid] == reg]), 1)
                                    for reg in ("UT", "WY", "CO", "CA") if any(region[rid] == reg for rid, *_ in sd)}
    os.makedirs(outdir, exist_ok=True)
    json.dump({"summary": summ, "rows": rows}, open(os.path.join(outdir, "verify.json"), "w"))
    return summ




# ---------- weekly: learn per-region model corrections (half-strength, capped) ----------
SHRINK = 0.5


def learn_weights(days=45, outpath=None):
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    tmp = os.path.join("/tmp", "verify_w")
    summ = backtest(start, end, tmp)
    rows = json.load(open(os.path.join(tmp, "verify.json")))["rows"]
    seen = set()
    fac = {}
    for reg in ("UT", "WY", "CO", "CA"):
        for m in MODELS.values():
            p = []
            for rid, rg, dd, lead, mm, f, o in rows:
                if rg == reg and mm == m and lead == 1 and not (rid == "solitude"):
                    p.append((f, o))
            sf, so = sum(a for a, b in p), sum(b for a, b in p)
            raw = so / sf if sf > 0.2 else 1.0
            fac.setdefault(reg, {})[m] = round(max(0.67, min(1.5, 1 + SHRINK * (raw - 1))), 3)
    out = {"generated": datetime.now().isoformat(timespec="minutes"), "window": [str(start), str(end)], "shrink": SHRINK,
           "factors": fac, "by_model_d1": {k: v for k, v in summ["by_model"].items() if k.endswith("d1")},
           "by_region_d1": {k: v for k, v in summ["by_region"].items() if k.endswith("d1")}}
    outpath = outpath or os.path.join(os.path.dirname(os.path.abspath(__file__)), "weights.json")
    json.dump(out, open(outpath, "w"), indent=1)
    return out


# ---------- scorecard: everyone vs measured snow, from the daily forecast log ----------
def measured_snow(start, end):
    """rid -> date -> inches. Cottonwoods: NOAA observers' hand-measured snowfall (Alta, Silver Lake Brighton).
    Elsewhere: SNOTEL snow-depth gain (settled, so it reads a bit low for every source alike)."""
    import urllib.request
    coop = {"snowbird": "USC00420072", "brighton": "USC00427846", "solitude": "USC00427846"}
    out = defaultdict(dict)
    for rid, sid in coop.items():
        try:
            q = {"sid": sid, "sdate": str(start), "edate": str(end), "elems": [{"name": "snow"}]}
            d = json.loads(urllib.request.urlopen(urllib.request.Request("http://data.rcc-acis.org/StnData",
                           data=json.dumps(q).encode(), headers={"Content-Type": "application/json"}), timeout=40).read())
            for dt, v in d["data"]:
                v = v[0] if isinstance(v, list) else v
                if v == "T":
                    out[rid][dt] = 0.0
                elif v.replace(".", "", 1).isdigit():
                    out[rid][dt] = float(v)
        except Exception:
            pass
    near = stations()
    obs = observed(near, start, end)
    for rid, (d, trip, *_r) in near.items():
        if rid in out:
            continue
        o = obs.get(trip, {})
        for i in range((end - start).days + 1):
            dt = start + timedelta(days=i)
            a, b = o.get(str(dt - timedelta(days=1)), {}).get("SNWD"), o.get(str(dt), {}).get("SNWD")
            if a is not None and b is not None:
                out[rid][str(dt)] = max(0.0, b - a)
    return out, {"coop": sorted(coop), "snotel": sorted(set(near) - set(coop))}


def scorecard(log_path, days=30):
    import csv
    if not os.path.exists(log_path):
        return None
    rows = list(csv.DictReader(open(log_path)))
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=days + 6)
    meas, how = measured_snow(start, end)
    # next-day forecasts: issued on day D (evening run), target D+1
    nd = defaultdict(list)    # source -> [(fc, obs)]
    tot = defaultdict(list)   # source -> [(fc5, obs5)]
    seen = set()
    for r in rows:
        if r["source"] == "opensnow":  # no longer collected (terms bar scraping)
            continue
        iss = r["issued_utc"][:10]
        key = (r["resort"], r["source"], r["kind"], r["target"], iss)
        if key in seen:
            continue
        seen.add(key)
        m = meas.get(r["resort"], {})
        try:
            v = float(r["inches"])
        except ValueError:
            continue
        if r["kind"] == "day" and r["target"]:
            if str(date.fromisoformat(iss) + timedelta(days=1)) == r["target"] and r["target"] in m and r["target"] <= str(end):
                nd[r["source"]].append((v, m[r["target"]]))
        elif r["kind"] == "d1_5":
            ds = [str(date.fromisoformat(iss) + timedelta(days=k)) for k in range(1, 6)]
            if all(x in m for x in ds) and ds[-1] <= str(end):
                tot[r["source"]].append((v, sum(m[x] for x in ds)))
    def s(p):
        if not p:
            return None
        big = [(a, b) for a, b in p if b >= 4]
        return {"n": len(p), "avg_miss_in": round(statistics.mean(abs(a - b) for a, b in p), 1),
                "total_ratio": round(sum(a for a, b in p) / sum(b for a, b in p), 2) if sum(b for a, b in p) > 0.5 else None,
                "storm_days": len(big),
                "storm_ratio": round(sum(a for a, b in big) / sum(b for a, b in big), 2) if big else None}
    return {"generated": datetime.now().isoformat(timespec="minutes"), "window_days": days, "truth": how,
            "next_day": {k: s(v) for k, v in nd.items()}, "five_day": {k: s(v) for k, v in tot.items()}}


if __name__ == "__main__":
    a = sys.argv
    cmd = a[1] if len(a) > 1 else "backtest"
    if cmd == "weights":
        w = learn_weights()
        print(json.dumps(w["factors"], indent=1))
    elif cmd == "scorecard":
        print(json.dumps(scorecard(a[2] if len(a) > 2 else "verify/forecast_log.csv"), indent=1))
    else:
        start = date.fromisoformat(a[a.index("--start") + 1]) if "--start" in a else date.today() - timedelta(days=30)
        end = date.fromisoformat(a[a.index("--end") + 1]) if "--end" in a else date.today() - timedelta(days=1)
        out = a[a.index("--out") + 1] if "--out" in a else "verify_out"
        s = backtest(start, end, out)
        print(json.dumps({k: s[k] for k in ("start", "end", "shift_days", "depth_per_inch_water")}, indent=1))
        for k in sorted(s["by_model"]):
            print(k, s["by_model"][k])
