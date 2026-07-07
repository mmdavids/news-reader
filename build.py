#!/usr/bin/env -S uv run
"""Scan for News articles and inject data into index.html."""

import glob
import json
import os
import re
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
HTML_FILE = os.path.join(SCRIPT_DIR, "index.html")
ARTICLE_DATA_FILE = os.path.join(SCRIPT_DIR, "article_data.json")
GEOCODE_CACHE_FILE = os.path.join(SCRIPT_DIR, "geocode_cache.json")
PREFECTURE_GEO_FILE = os.path.join(SCRIPT_DIR, "prefecture_geo.json")
MARKER_RE = re.compile(r"/\*ARTICLE_DATA\*/.*?/\*END_ARTICLE_DATA\*/", re.DOTALL)
MAP_DATA_RE = re.compile(r"/\*MAP_DATA\*/.*?/\*END_MAP_DATA\*/", re.DOTALL)
CATEGORY_DATA_RE = re.compile(r"/\*CATEGORY_DATA\*/.*?/\*END_CATEGORY_DATA\*/", re.DOTALL)
PREFECTURE_GEO_RE = re.compile(r"/\*PREFECTURE_GEO\*/.*?/\*END_PREFECTURE_GEO\*/", re.DOTALL)


def scan_articles():
    articles = []
    for txt_file in sorted(glob.glob(os.path.join(DATA_DIR, "*.txt"))):
        article_id = os.path.basename(txt_file)[:-4]  # strip .txt

        with open(txt_file, "r", encoding="utf-8") as f:
            content = f.read().strip()

        parts = content.split("\n", 1)
        title = parts[0].strip()
        body = parts[1].strip() if len(parts) > 1 else ""

        # Find matching mp3 (filename starts with article_id)
        mp3_files = glob.glob(os.path.join(DATA_DIR, article_id + " *.mp3")) + \
                    glob.glob(os.path.join(DATA_DIR, article_id + ".mp3"))
        audio = "data/" + os.path.basename(mp3_files[0]) if mp3_files else ""

        articles.append({
            "id": article_id,
            "title": title,
            "body": body,
            "audio": audio,
        })

    return articles


def load_map_data() -> dict:
    """Read article_data.json + geocode_cache.json and return geocoded places per article.

    Returns {article_id: [{name, type, lat, lng}, ...]} for articles that have
    at least one successfully geocoded place.
    """
    if not os.path.exists(ARTICLE_DATA_FILE) or not os.path.exists(GEOCODE_CACHE_FILE):
        return {}

    with open(ARTICLE_DATA_FILE, encoding="utf-8") as f:
        article_data = json.load(f)
    with open(GEOCODE_CACHE_FILE, encoding="utf-8") as f:
        cache = json.load(f)

    result = {}
    for article_id, data in article_data.items():
        geocoded = []
        for place in data.get("places", []):
            name = place.get("name", "")
            coords = cache.get(name)
            if coords:
                entry = {
                    "name": name,
                    "type": place.get("type", "other"),
                    "lat": coords[0],
                    "lng": coords[1],
                }
                if place.get("reason"):
                    entry["reason"] = place["reason"]
                geocoded.append(entry)
        if geocoded:
            result[article_id] = geocoded
    return result


def load_category_data() -> dict:
    """Read article_data.json and return {article_id: category} for all processed articles."""
    if not os.path.exists(ARTICLE_DATA_FILE):
        return {}
    with open(ARTICLE_DATA_FILE, encoding="utf-8") as f:
        article_data = json.load(f)
    return {
        article_id: data["sentiment"]["category"]
        for article_id, data in article_data.items()
        if data.get("sentiment", {}).get("category")
    }


def load_prefecture_geo() -> str:
    """Read prefecture_geo.json and return its raw JSON string, or empty FeatureCollection."""
    if not os.path.exists(PREFECTURE_GEO_FILE):
        return '{"type":"FeatureCollection","features":[]}'
    with open(PREFECTURE_GEO_FILE, encoding="utf-8") as f:
        return f.read().strip()


def inject_data(articles, map_data, category_data, prefecture_geo_str):
    with open(HTML_FILE, "r", encoding="utf-8") as f:
        html = f.read()

    # Inject article data
    json_data = json.dumps(articles, ensure_ascii=False)
    replacement = f"/*ARTICLE_DATA*/{json_data}/*END_ARTICLE_DATA*/"
    match = MARKER_RE.search(html)
    if not match:
        print("Error: could not find ARTICLE_DATA markers in index.html", file=sys.stderr)
        sys.exit(1)
    html = html[:match.start()] + replacement + html[match.end():]

    # Inject map data
    map_json = json.dumps(map_data, ensure_ascii=False)
    map_replacement = f"/*MAP_DATA*/{map_json}/*END_MAP_DATA*/"
    map_match = MAP_DATA_RE.search(html)
    if not map_match:
        print("Error: could not find MAP_DATA markers in index.html", file=sys.stderr)
        sys.exit(1)
    html = html[:map_match.start()] + map_replacement + html[map_match.end():]

    # Inject category data
    category_json = json.dumps(category_data, ensure_ascii=False)
    category_replacement = f"/*CATEGORY_DATA*/{category_json}/*END_CATEGORY_DATA*/"
    category_match = CATEGORY_DATA_RE.search(html)
    if not category_match:
        print("Error: could not find CATEGORY_DATA markers in index.html", file=sys.stderr)
        sys.exit(1)
    html = html[:category_match.start()] + category_replacement + html[category_match.end():]

    # Inject prefecture GeoJSON
    pref_replacement = f"/*PREFECTURE_GEO*/{prefecture_geo_str}/*END_PREFECTURE_GEO*/"
    pref_match = PREFECTURE_GEO_RE.search(html)
    if not pref_match:
        print("Error: could not find PREFECTURE_GEO markers in index.html", file=sys.stderr)
        sys.exit(1)
    html = html[:pref_match.start()] + pref_replacement + html[pref_match.end():]

    with open(HTML_FILE, "w", encoding="utf-8") as f:
        f.write(html)

    articles_with_places = len(map_data)
    has_geo = prefecture_geo_str != '{"type":"FeatureCollection","features":[]}'
    print(f"Injected {len(articles)} articles into index.html "
          f"({articles_with_places} with map data, {len(category_data)} with categories, "
          f"prefecture boundaries {'included' if has_geo else 'not found — run download_geodata.py'})")


if __name__ == "__main__":
    articles = scan_articles()
    map_data = load_map_data()
    category_data = load_category_data()
    prefecture_geo_str = load_prefecture_geo()
    inject_data(articles, map_data, category_data, prefecture_geo_str)
