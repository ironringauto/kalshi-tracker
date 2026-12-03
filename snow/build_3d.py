"""One-off / occasional: add 3D-map data to snow/trailmaps/<rid>.json.

For each resort with a trail map:
- elevation grid from USGS 3DEP (same bounds as the satellite image), saved as trailmaps/<rid>_dem.png
  (RGB-encoded: value = (meters + 500) * 10, R = high byte ... B = low byte);
- parking lots, lodges, restaurants, lodging, lift stations and bus stops from OpenStreetMap (Overpass);
- for each lift: OSM seat count / riders per hour when tagged, and bottom/top elevation from the grid.

Usage: python3 build_3d.py [rid ...]      (all resorts when none given)
Sources: USGS 3DEP (public domain); OpenStreetMap contributors (ODbL).
"""
import io, json, math, os, sys, time, urllib.parse, urllib.request

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
TM = os.path.join(HERE, "trailmaps")
DEM_URL = ("https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage?"
           "bbox={w},{s},{e},{n}&bboxSR=4326&imageSR=4326&size={W},{H}&format=tiff&pixelType=F32"
           "&interpolation=RSP_BilinearInterpolation&f=image")
OVERPASS = ["https://maps.mail.ru/osm/tools/overpass/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://overpass-api.de/api/interpreter"]
UA = {"User-Agent": "snow-tracker/1.0 (personal ski conditions page)"}


def get(url, data=None, timeout=90):
    req = urllib.request.Request(url, data=data, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read()


def dem(bounds, maxpx=256):
    (s, w), (n, e) = bounds
    lat0 = (s + n) / 2
    wm, hm = (e - w) * 111320 * math.cos(math.radians(lat0)), (n - s) * 110540
    if wm >= hm:
        W, H = maxpx, max(32, round(maxpx * hm / wm))
    else:
        H, W = maxpx, max(32, round(maxpx * wm / hm))
    for i in range(8):
        try:
            raw = get(DEM_URL.format(w=w, s=s, e=e, n=n, W=W, H=H))
            a = np.array(Image.open(io.BytesIO(raw)), dtype=np.float32)
            if a.shape == (H, W) and np.isfinite(a).all() and a.max() > 0:
                return a
        except Exception as ex:
            print("  dem retry", i, ex)
        time.sleep(5 + 5 * i)
    raise RuntimeError("DEM download failed")


def save_dem(a, path):
    v = np.clip(np.round((a + 500) * 10), 0, 2 ** 24 - 1).astype(np.uint32)
    rgb = np.stack([(v >> 16) & 255, (v >> 8) & 255, v & 255], axis=-1).astype(np.uint8)
    Image.fromarray(rgb, "RGB").save(path, optimize=True)


def overpass(bounds):
    (s, w), (n, e) = bounds
    bb = f"({s},{w},{n},{e})"
    q = (f'[out:json][timeout:60];('
         f'nwr["amenity"="parking"]{bb};'
         f'nwr["amenity"~"^(restaurant|cafe|bar|fast_food|pub)$"]{bb};'
         f'nwr["tourism"~"^(hotel|alpine_hut|chalet|apartment|guest_house|hostel|motel)$"]{bb};'
         f'nwr["building"]["name"]{bb};'
         f'nwr["aerialway"="station"]{bb};'
         f'nwr["highway"="bus_stop"]{bb};'
         f'nwr["amenity"~"^(ticket_office|first_aid|toilets|ski_rental|shelter)$"]["name"]{bb};'
         f'nwr["shop"~"^(ski|sports)$"]{bb};'
         f'way["aerialway"]{bb};'
         f');out center tags;')
    last = None
    for url in OVERPASS * 2:
        for i in range(2):
            try:
                return json.loads(get(url, urllib.parse.urlencode({"data": q}).encode()))["elements"]
            except Exception as ex:
                last = ex
                time.sleep(3)
    raise RuntimeError(f"Overpass failed: {last}")


def parking_shapes(bounds):
    """Parking lot outlines (simplified) with area, keyed by OSM way id."""
    (s, w), (n, e) = bounds
    q = f'[out:json][timeout:60];way["amenity"="parking"]({s},{w},{n},{e});out geom;'
    for url in OVERPASS * 3:
        try:
            out = {}
            for el in json.loads(get(url, urllib.parse.urlencode({"data": q}).encode()))["elements"]:
                pts = [[round(p["lon"], 5), round(p["lat"], 5)] for p in el.get("geometry") or []]
                if len(pts) < 4:
                    continue
                lat0 = sum(p[1] for p in pts) / len(pts); kx = 111320 * math.cos(math.radians(lat0)); ky = 110540
                area = abs(sum((pts[i][0] * kx) * (pts[i + 1][1] * ky) - (pts[i + 1][0] * kx) * (pts[i][1] * ky) for i in range(len(pts) - 1))) / 2
                out[el["id"]] = (pts, round(area))
            return out
        except Exception:
            time.sleep(2)
    return {}


def poi_kind(t):
    a, tour, b = t.get("amenity", ""), t.get("tourism", ""), t.get("building", "")
    if a == "parking":
        return "parking"
    if t.get("highway") == "bus_stop":
        return "bus"
    if t.get("aerialway") == "station":
        return None  # lift ends are drawn from lift geometry
    if a in ("restaurant", "cafe", "bar", "fast_food", "pub"):
        return "food"
    if tour in ("hotel", "alpine_hut", "chalet", "apartment", "guest_house", "hostel", "motel"):
        return "lodging"
    if a in ("ticket_office",):
        return "tickets"
    if a in ("first_aid",):
        return "patrol"
    if t.get("shop") in ("ski", "sports") or a == "ski_rental":
        return "shop"
    if b and t.get("name"):
        n = t["name"].lower()
        if any(k in n for k in ("lodge", "center", "centre", "chalet", "hut", "cabin", "day lodge", "base", "village", "plaza")):
            return "lodge"
        if any(k in n for k in ("patrol", "first aid")):
            return "patrol"
        return "building"
    return None


def norm(s):
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def sample(a, bounds, lon, lat):
    (s, w), (n, e) = bounds
    H, W = a.shape
    x = (lon - w) / (e - w) * (W - 1); y = (n - lat) / (n - s) * (H - 1)
    x = min(max(x, 0), W - 1); y = min(max(y, 0), H - 1)
    x0, y0 = int(x), int(y); x1, y1 = min(x0 + 1, W - 1), min(y0 + 1, H - 1); fx, fy = x - x0, y - y0
    return float(a[y0, x0] * (1 - fx) * (1 - fy) + a[y0, x1] * fx * (1 - fy) + a[y1, x0] * (1 - fx) * fy + a[y1, x1] * fx * fy)


def main(only):
    for f in sorted(os.listdir(TM)):
        if not f.endswith(".json"):
            continue
        rid = f[:-5]
        if only and rid not in only:
            continue
        p = os.path.join(TM, f)
        g = json.load(open(p))
        b = g["img"]["bounds"]
        print(rid, "...", flush=True)
        dp = os.path.join(TM, rid + "_dem.png")
        if POIS_ONLY and os.path.exists(dp) and g.get("dem"):
            v = np.array(Image.open(dp).convert("RGB"), dtype=np.uint32)
            a = (((v[..., 0] << 16) + (v[..., 1] << 8) + v[..., 2]) / 10.0 - 500).astype(np.float32)
        else:
            try:
                a = dem(b)
            except Exception as ex:
                print("  SKIPPED:", ex, flush=True)
                continue
        if not POIS_ONLY:
            save_dem(a, dp)
        g["dem"] = {"file": f"trailmaps/{rid}_dem.png", "bounds": b, "w": int(a.shape[1]), "h": int(a.shape[0]),
                    "min": round(float(a.min()), 1), "max": round(float(a.max()), 1)}
        try:
            els = overpass(b)
        except Exception as ex:
            print("  POIs skipped:", ex)
            els = None
        if els is not None:
            shapes = parking_shapes(b)
            pois, seen, osm_lifts = [], set(), {}
            for el in els:
                t = el.get("tags") or {}
                if "aerialway" in t and t.get("aerialway") != "station" and el["type"] == "way":
                    osm_lifts.setdefault(norm(t.get("name")), t)
                    continue
                k = poi_kind(t)
                if not k:
                    continue
                c = el.get("center") or ({"lon": el["lon"], "lat": el["lat"]} if "lon" in el else None)
                if not c:
                    continue
                nm = t.get("name") or ""
                if k in ("building",) and not nm:
                    continue
                key = (k, nm, round(c["lon"], 3), round(c["lat"], 3))
                if key in seen:
                    continue
                seen.add(key)
                it = {"k": k, "n": nm, "c": [round(c["lon"], 5), round(c["lat"], 5)]}
                if k == "parking":
                    sh = shapes.get(el["id"]) if el["type"] == "way" else None
                    if sh:
                        it["poly"], it["area"] = sh
                    for tag in ("capacity", "fee", "access"):
                        if t.get(tag):
                            it[tag[:3]] = t[tag]
                pois.append(it)
            g["pois"] = pois
            for L in g["lifts"]:
                t = osm_lifts.get(norm(L.get("n")))
                if t:
                    if t.get("aerialway:occupancy"):
                        L["o"] = t["aerialway:occupancy"]
                    if t.get("aerialway:capacity"):
                        L["cap"] = t["aerialway:capacity"]
                    if t.get("aerialway:detachable"):
                        L["det"] = t["aerialway:detachable"]
                    if t.get("aerialway:duration"):
                        L["dur"] = t["aerialway:duration"]
        for L in g["lifts"]:
            gg = json.loads(L["g"]) if isinstance(L["g"], str) else L["g"]
            pts = [q for seg in gg for q in seg]
            if len(pts) >= 2:
                z0, z1 = sample(a, b, *pts[0]), sample(a, b, *pts[-1])
                L["z"] = [round(min(z0, z1)), round(max(z0, z1))]
        json.dump(g, open(p, "w"), separators=(",", ":"))
        print(f"  dem {a.shape[1]}x{a.shape[0]} {a.min():.0f}-{a.max():.0f} m, pois {len(g.get('pois', []))}, "
              f"lifts with seats {sum(1 for L in g['lifts'] if L.get('o'))}/{len(g['lifts'])}", flush=True)
        time.sleep(1)


POIS_ONLY = "--pois-only" in sys.argv

if __name__ == "__main__":
    main([x for x in sys.argv[1:] if not x.startswith("--")])
