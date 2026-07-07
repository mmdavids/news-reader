#!/usr/bin/env -S uv run
"""Download and simplify Japan prefecture boundary GeoJSON.

Source: geoBoundaries project (CC BY 4.0)
Output: prefecture_geo.json — simplified GeoJSON injected into index.html by build.py

Usage:
    python3 download_geodata.py           # download + simplify (default tolerance 0.02°)
    python3 download_geodata.py --force   # re-download even if file exists
    python3 download_geodata.py --tolerance 0.05  # coarser simplification (smaller file)
"""

import argparse
import json
import math
import os
import sys
import urllib.error
import urllib.request

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_FILE = os.path.join(SCRIPT_DIR, "prefecture_geo.json")

# Natural Earth 1:10m admin-1 states/provinces (public domain)
# We download the full world file then filter to Japan only.
SOURCE_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
    "master/geojson/ne_10m_admin_1_states_provinces.geojson"
)


# ---------------------------------------------------------------------------
# Minimal Ramer-Douglas-Peucker line simplification (pure Python, no deps)
# ---------------------------------------------------------------------------

def _perp_distance(point, start, end):
    """Perpendicular distance from point to line segment start→end."""
    x0, y0 = point
    x1, y1 = start
    x2, y2 = end
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(x0 - x1, y0 - y1)
    t = ((x0 - x1) * dx + (y0 - y1) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(x0 - (x1 + t * dx), y0 - (y1 + t * dy))


def _rdp(coords, epsilon):
    if len(coords) < 3:
        return coords
    dmax = 0.0
    idx = 0
    for i in range(1, len(coords) - 1):
        d = _perp_distance(coords[i], coords[0], coords[-1])
        if d > dmax:
            dmax, idx = d, i
    if dmax >= epsilon:
        left = _rdp(coords[: idx + 1], epsilon)
        right = _rdp(coords[idx:], epsilon)
        return left[:-1] + right
    return [coords[0], coords[-1]]


def simplify_coords(coords, epsilon):
    return _rdp(coords, epsilon)


def simplify_ring(ring, epsilon):
    simplified = simplify_coords(ring, epsilon)
    # Rings must be closed and have at least 4 points
    if len(simplified) < 4:
        return ring  # fall back to original if too aggressively simplified
    if simplified[0] != simplified[-1]:
        simplified.append(simplified[0])
    return simplified


def simplify_geometry(geom, epsilon):
    t = geom["type"]
    if t == "Polygon":
        return {"type": "Polygon", "coordinates": [simplify_ring(r, epsilon) for r in geom["coordinates"]]}
    if t == "MultiPolygon":
        return {
            "type": "MultiPolygon",
            "coordinates": [
                [simplify_ring(r, epsilon) for r in poly]
                for poly in geom["coordinates"]
            ],
        }
    return geom  # pass through anything else unchanged


def simplify_geojson(geojson, epsilon):
    features = []
    for f in geojson.get("features", []):
        props = {k: v for k, v in f.get("properties", {}).items() if k in KEEP_PROPS}
        geom = simplify_geometry(f["geometry"], epsilon)
        features.append({"type": "Feature", "properties": props, "geometry": geom})
    return {"type": "FeatureCollection", "features": features}


# ---------------------------------------------------------------------------

def download(url: str) -> bytes:
    print(f"Downloading {url} ...")
    req = urllib.request.Request(url, headers={"User-Agent": "news-browser-geodata/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            total = int(r.headers.get("Content-Length", 0))
            data = bytearray()
            chunk = 65536
            while True:
                block = r.read(chunk)
                if not block:
                    break
                data.extend(block)
                if total:
                    pct = len(data) / total * 100
                    print(f"\r  {len(data):,} / {total:,} bytes ({pct:.0f}%)", end="", flush=True)
            print()
            return bytes(data)
    except urllib.error.URLError as e:
        print(f"Download failed: {e}", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Download Japan prefecture GeoJSON.")
    parser.add_argument("--force", action="store_true", help="Re-download even if output file exists.")
    parser.add_argument("--tolerance", type=float, default=0.0, metavar="DEG",
                        help="Optional extra simplification tolerance in degrees (default 0 = none). "
                             "The Natural Earth source is already well-simplified at 1:10m scale.")
    args = parser.parse_args()

    if os.path.exists(OUTPUT_FILE) and not args.force:
        print(f"prefecture_geo.json already exists. Use --force to re-download.")
        return

    raw = download(SOURCE_URL)
    raw_kb = len(raw) / 1024
    print(f"Downloaded {raw_kb:.0f} KB. Parsing ...")

    world = json.loads(raw)
    japan_features = [f for f in world.get("features", []) if f.get("properties", {}).get("admin") == "Japan"]
    print(f"  {len(japan_features)} Japan prefecture features found.")

    # Strip to minimal properties
    clean_features = []
    for f in japan_features:
        props = f.get("properties", {})
        geom = f["geometry"]
        if args.tolerance > 0:
            geom = simplify_geometry(geom, args.tolerance)
        clean_features.append({
            "type": "Feature",
            "properties": {
                "shapeName": props.get("name", ""),
                "shapeISO": props.get("iso_3166_2", ""),
            },
            "geometry": geom,
        })

    out = {"type": "FeatureCollection", "features": clean_features}
    out_str = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    out_kb = len(out_str.encode()) / 1024
    print(f"  Output: {out_kb:.0f} KB")

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(out_str)

    print(f"Written to {OUTPUT_FILE}")
    print("Now run: python3 build.py")


if __name__ == "__main__":
    main()
