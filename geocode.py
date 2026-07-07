#!/usr/bin/env -S uv run
"""Geocode place names from article_data.json using Nominatim (OpenStreetMap).

Reads:  article_data.json  (produced by extract_places.py)
Writes: geocode_cache.json  {"place name": [lat, lng], "miss": null, ...}

The cache is incremental: already-cached names are skipped. Pass --force to
re-geocode everything (including previous misses).

Usage:
    python3 geocode.py
    python3 geocode.py --force
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ARTICLE_DATA_FILE = os.path.join(SCRIPT_DIR, "article_data.json")
GEOCODE_CACHE_FILE = os.path.join(SCRIPT_DIR, "geocode_cache.json")

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "news-browser-geocode/1.0"
RATE_LIMIT_SLEEP = 1.1  # Nominatim policy: max 1 req/sec


FOREIGN_TYPES = {"country", "foreign_city"}
JAPANESE_TYPES = {
    "prefecture", "city", "town", "village", "district",
    "region", "river", "mountain", "lake", "sea", "island", "neighbourhood",
}

# Bounding box for Japan (generous — includes outlying islands)
JAPAN_LAT = (20.0, 46.0)
JAPAN_LNG = (122.0, 154.0)


def _in_japan(lat: float, lng: float) -> bool:
    return JAPAN_LAT[0] <= lat <= JAPAN_LAT[1] and JAPAN_LNG[0] <= lng <= JAPAN_LNG[1]


def nominatim_geocode(name: str, place_type: str | None = None) -> tuple[float, float] | None:
    is_japanese = place_type in JAPANESE_TYPES

    # Skip types that are unlikely to geocode reliably (generic labels, unknown)
    if place_type == "other" or place_type is None:
        return None

    params: dict = {"format": "json", "limit": 1}

    if is_japanese:
        # Append ", Japan" so Nominatim searches within Japan first
        params["q"] = f"{name}, Japan"
        params["accept-language"] = "ja"
        params["countrycodes"] = "jp"
    else:
        params["q"] = name

    url = f"{NOMINATIM_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read())
        if not data:
            return None
        lat, lng = float(data[0]["lat"]), float(data[0]["lon"])
        # Sanity-check: Japanese place types must land inside Japan
        if is_japanese and not _in_japan(lat, lng):
            return None
        return (lat, lng)
    except (urllib.error.URLError, json.JSONDecodeError, KeyError) as e:
        print(f"  error: {e}", file=sys.stderr)
    return None


def main():
    parser = argparse.ArgumentParser(description="Geocode place names from article_data.json.")
    parser.add_argument("--force", action="store_true", help="Re-geocode all names, ignoring cache.")
    args = parser.parse_args()

    if not os.path.exists(ARTICLE_DATA_FILE):
        print(f"article_data.json not found at {ARTICLE_DATA_FILE}", file=sys.stderr)
        print("Run extract_places.py first.", file=sys.stderr)
        sys.exit(1)

    with open(ARTICLE_DATA_FILE, encoding="utf-8") as f:
        article_data = json.load(f)

    if os.path.exists(GEOCODE_CACHE_FILE) and not args.force:
        with open(GEOCODE_CACHE_FILE, encoding="utf-8") as f:
            cache = json.load(f)
    else:
        cache = {}

    # Collect all unique place names (and their type) across all articles.
    # Type is used to tune the Nominatim query; cache key remains the name alone.
    all_places = []  # list of (name, place_type)
    seen = set()
    for data in article_data.values():
        for place in data.get("places", []):
            name = place.get("name", "")
            ptype = place.get("type")
            if name and name not in seen:
                seen.add(name)
                all_places.append((name, ptype))

    all_names = [n for n, _ in all_places]
    todo = [(n, t) for n, t in all_places if n not in cache] if not args.force else all_places

    if not todo:
        print(f"All {len(all_names)} place name(s) already cached. Use --force to re-geocode.")
        return

    print(f"Geocoding {len(todo)} place name(s) (this may take ~{len(todo)} seconds)...\n")

    hits = 0
    misses = 0
    for i, (name, ptype) in enumerate(todo, 1):
        coords = nominatim_geocode(name, place_type=ptype)
        cache[name] = list(coords) if coords else None
        if coords:
            hits += 1
            print(f"[{i}/{len(todo)}] {name} ({ptype}) -> ({coords[0]:.4f}, {coords[1]:.4f})")
        else:
            misses += 1
            print(f"[{i}/{len(todo)}] {name} ({ptype}) -> MISS")

        # Save cache after every request (atomic write)
        tmp = GEOCODE_CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
        os.replace(tmp, GEOCODE_CACHE_FILE)

        if i < len(todo):
            time.sleep(RATE_LIMIT_SLEEP)

    print(f"\nDone. {hits} geocoded, {misses} missed. Cache written to {GEOCODE_CACHE_FILE}")


if __name__ == "__main__":
    main()
