#!/usr/bin/env python3
"""Scan for News articles and inject data into index.html."""

import glob
import json
import os
import re
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
HTML_FILE = os.path.join(SCRIPT_DIR, "index.html")
MARKER_RE = re.compile(r"/\*ARTICLE_DATA\*/.*?/\*END_ARTICLE_DATA\*/", re.DOTALL)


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


def inject_data(articles):
    with open(HTML_FILE, "r", encoding="utf-8") as f:
        html = f.read()

    json_data = json.dumps(articles, ensure_ascii=False)
    replacement = f"/*ARTICLE_DATA*/{json_data}/*END_ARTICLE_DATA*/"

    # Find and replace directly to avoid re.sub interpreting backslash sequences
    match = MARKER_RE.search(html)
    if not match:
        print("Error: could not find ARTICLE_DATA markers in index.html", file=sys.stderr)
        sys.exit(1)
    new_html = html[:match.start()] + replacement + html[match.end():]
    count = 1
    if count == 0:
        print("Error: could not find ARTICLE_DATA markers in index.html", file=sys.stderr)
        sys.exit(1)

    with open(HTML_FILE, "w", encoding="utf-8") as f:
        f.write(new_html)

    print(f"Injected {len(articles)} articles into index.html")


if __name__ == "__main__":
    articles = scan_articles()
    inject_data(articles)
