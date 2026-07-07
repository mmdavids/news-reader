#!/usr/bin/env -S uv run
"""Extract places, sentiment, and vocabulary from articles using a local MLX model.

Output: article_data.json — dict mapping article_id ->:
    {
        "places": [{"type": "prefecture", "name": "熊本県"}, ...],
        "sentiment": {"category": "disaster", "tone": "negative"},
        "vocabulary": ["線状降水帯", "崩れる", ...]
    }

Skips articles already present in article_data.json (incremental / resumable).

Usage:
    python3 extract_places.py
    python3 extract_places.py --force   # re-process all articles
"""

import argparse
import glob
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
OUTPUT_FILE = os.path.join(SCRIPT_DIR, "article_data.json")

# MODEL = "mlx-community/Qwen2.5-7B-Instruct-4bit"
MODEL = "mlx-community/Qwen2.5-14B-Instruct-4bit"

# Lightweight model used only for the reason-translation pass.
# Qwen2.5-7B is strongly multilingual and fast enough for single-sentence translation.
TRANSLATION_MODEL = "mlx-community/Qwen2.5-7B-Instruct-4bit"

PLACE_TYPES = [
    "prefecture",    # 都道府県 e.g. 熊本県、東京都
    "city",          # 市 e.g. 日田市
    "town",          # 町 e.g. 小国町
    "village",       # 村 e.g. 白川村
    "district",      # 郡 e.g. 阿蘇郡
    "region",        # 広域地方 e.g. 九州地方、近畿地方
    "river",         # 川・河川
    "mountain",      # 山・山脈
    "lake",          # 湖
    "sea",           # 海・湾・灘
    "island",        # 島
    "neighbourhood", # 区・町丁 e.g. 渋谷区
    "country",       # foreign country e.g. アメリカ、中国、ロシア
    "foreign_city",  # city/region outside Japan e.g. ニューヨーク、ウクライナ東部
    "other",         # a specific named geographic location that doesn't fit the above (NOT generic nouns like 川、神社、道)
]

SENTIMENT_CATEGORIES = [
    "politics", "economy", "disaster", "crime", "society",
    "international", "culture", "sports", "science", "other",
]

SENTIMENT_TONES = ["positive", "negative", "neutral"]

SYSTEM_PROMPT = f"""\
You are an analyst for Japanese news articles. Given an article, extract three things \
and return them as a single JSON object with exactly these three keys:

1. "places": array of objects, each with:
   - "type": one of {json.dumps(PLACE_TYPES, ensure_ascii=False)}
   - "name": the place name exactly as it appears in the article (written in Japanese by a Japanese speaker — do not transliterate or translate)
   - "reason": one short sentence explaining why this place is mentioned in the article. \
MUST be written in English. Do NOT write the reason in Japanese or Chinese. English only.
   Include ALL geographic places mentioned: Japanese prefectures, cities, regions, AND \
foreign countries and cities (use type "country" or "foreign_city" for non-Japanese places).
   No duplicates. Empty array if none.

2. "sentiment": object with exactly:
   - "category": one of {json.dumps(SENTIMENT_CATEGORIES)}
   - "tone": one of {json.dumps(SENTIMENT_TONES)}

3. "vocabulary": flat array of strings — unusual or topic-specific Japanese words \
useful for language learners. Omit common everyday words (e.g. 雨、川、人、言う、ある). \
Include domain-specific terms, less common verbs/nouns, loanwords used in context, etc. \
Use the exact form as it appears in the article.

Return ONLY the JSON object. No explanation, no markdown. All "reason" values MUST be in English.

Example output:
{{
  "places": [
    {{"type": "prefecture", "name": "熊本県", "reason": "Heavy rainfall caused flooding and landslides here."}},
    {{"type": "city", "name": "日田市", "reason": "Over 10 landslides occurred in this city."}},
    {{"type": "region", "name": "九州地方", "reason": "More heavy rain is forecast for this region."}},
    {{"type": "country", "name": "アメリカ", "reason": "US president made a statement about this incident."}},
    {{"type": "foreign_city", "name": "ニューヨーク", "reason": "The suspect was transferred to this city for trial."}}
  ],
  "sentiment": {{"category": "disaster", "tone": "negative"}},
  "vocabulary": ["線状降水帯", "崩れる", "キャンセル", "気象庁", "崩落"]
}}
"""

def load_model():
    try:
        from mlx_lm import load, generate
        return load, generate
    except ImportError:
        print("mlx-lm not installed. Run: pip install mlx-lm", file=sys.stderr)
        sys.exit(1)


def parse_response(response: str) -> dict | None:
    # Strip <think>...</think> block emitted by thinking models before scanning for JSON.
    import re as _re
    cleaned = _re.sub(r"<think>.*?</think>", "", response, flags=_re.DOTALL).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        return json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None


def validate(data: dict) -> dict:
    """Validate and normalise the model's output, returning a clean dict."""
    # Places
    places = []
    for p in data.get("places", []):
        if isinstance(p, dict) and isinstance(p.get("name"), str) and p.get("type") in PLACE_TYPES:
            entry = {"type": p["type"], "name": p["name"]}
            if isinstance(p.get("reason"), str) and p["reason"].strip():
                entry["reason"] = p["reason"].strip()
            places.append(entry)

    # Sentiment
    raw_sentiment = data.get("sentiment", {})
    sentiment = {
        "category": raw_sentiment.get("category") if raw_sentiment.get("category") in SENTIMENT_CATEGORIES else "other",
        "tone": raw_sentiment.get("tone") if raw_sentiment.get("tone") in SENTIMENT_TONES else "neutral",
    }

    # Vocabulary
    vocabulary = [w for w in data.get("vocabulary", []) if isinstance(w, str)]

    return {"places": places, "sentiment": sentiment, "vocabulary": vocabulary}


_CJK_RE = __import__("re").compile(r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]")

def _is_cjk_dominant(text: str) -> bool:
    """Return True if >30% of characters are CJK (Japanese/Chinese)."""
    if not text:
        return False
    cjk = len(_CJK_RE.findall(text))
    return cjk / len(text) > 0.30


TRANSLATE_SYSTEM = (
    "You are a professional translator. "
    "Translate the following sentence into English. "
    "Output ONLY the translated English sentence — no explanation, no quotes, no extra text."
)


def translate_reason(reason: str, trans_model, trans_tokenizer, generate_fn) -> str:
    """Translate a single reason sentence to English using the translation model."""
    messages = [
        {"role": "system", "content": TRANSLATE_SYSTEM},
        {"role": "user", "content": reason},
    ]
    prompt = trans_tokenizer.apply_chat_template(
        messages, tokenize=False, add_generation_prompt=True
    )
    result = generate_fn(
        trans_model,
        trans_tokenizer,
        prompt=prompt,
        max_tokens=256,
        verbose=False,
    ).strip()
    # If the model still returned CJK, fall back to the original rather than silently corrupt
    return result if result and not _is_cjk_dominant(result) else reason


def process_article(text: str, model, tokenizer, generate_fn) -> dict:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": text},
    ]
    prompt = tokenizer.apply_chat_template(
        messages, tokenize=False, add_generation_prompt=True
    )
    response = generate_fn(
        model,
        tokenizer,
        prompt=prompt,
        max_tokens=4096,
        verbose=False,
    )
    parsed = parse_response(response)
    if parsed is None:
        print(f"  WARNING: failed to parse model response", file=sys.stderr)
        return {"places": [], "sentiment": {"category": "other", "tone": "neutral"}, "vocabulary": [], "parse_failed": True}
    return validate(parsed)


def scan_articles() -> list[dict]:
    articles = []
    for txt_file in sorted(glob.glob(os.path.join(DATA_DIR, "*.txt")), reverse=True):
        article_id = os.path.basename(txt_file)[:-4]
        try:
            with open(txt_file, "r", encoding="utf-8") as f:
                content = f.read().strip()
        except OSError as e:
            print(f"WARNING: skipping {txt_file}: {e}", file=sys.stderr)
            continue
        parts = content.split("\n", 1)
        title = parts[0].strip()
        body = parts[1].strip() if len(parts) > 1 else ""
        articles.append({"id": article_id, "title": title, "body": body})
    return articles


def main():
    parser = argparse.ArgumentParser(description="Extract places, sentiment, and vocabulary from articles.")
    parser.add_argument("--force", action="store_true", help="Re-process all articles, ignoring cache.")
    parser.add_argument("--limit", type=int, default=None, metavar="N", help="Process at most N articles.")
    args = parser.parse_args()

    if os.path.exists(OUTPUT_FILE) and not args.force:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            results = json.load(f)
    else:
        results = {}

    articles = scan_articles()
    todo = [a for a in articles if a["id"] not in results]
    if args.limit is not None:
        todo = todo[: args.limit]

    if not todo:
        print("All articles already processed. Use --force to reprocess.")
        return

    print(f"Loading extraction model: {MODEL}")
    load_fn, generate_fn = load_model()
    model, tokenizer = load_fn(MODEL)
    print(f"Model loaded. Processing {len(todo)} article(s)...\n")

    for i, article in enumerate(todo, 1):
        text = f"{article['title']}\n\n{article['body']}"
        data = process_article(text, model, tokenizer, generate_fn)
        results[article["id"]] = data

        print(f"[{i}/{len(todo)}] {article['id']} — {article['title'][:40]}")
        print(f"  sentiment : {data['sentiment']['category']} / {data['sentiment']['tone']}")
        print(f"  places    : {[p['name'] for p in data['places']]}")
        print(f"  vocabulary: {data['vocabulary']}")
        print()

        tmp_file = OUTPUT_FILE + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        os.replace(tmp_file, OUTPUT_FILE)

    # --- Translation pass ---
    # Check if any reasons need translating before loading a second model.
    needs_translation = [
        (aid, p)
        for aid, d in results.items()
        for p in d.get("places", [])
        if _is_cjk_dominant(p.get("reason", ""))
    ]

    if needs_translation:
        # Unload extraction model before loading translation model.
        del model, tokenizer

        if MODEL == TRANSLATION_MODEL:
            print(f"Loading translation model: {TRANSLATION_MODEL}")
        trans_model, trans_tokenizer = load_fn(TRANSLATION_MODEL)
        print(f"Translating {len(needs_translation)} CJK reason(s)...\n")

        changed_ids = set()
        for aid, p in needs_translation:
            original = p["reason"]
            p["reason"] = translate_reason(original, trans_model, trans_tokenizer, generate_fn)
            print(f"  {original!r}")
            print(f"  -> {p['reason']!r}")
            changed_ids.add(aid)

        tmp_file = OUTPUT_FILE + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        os.replace(tmp_file, OUTPUT_FILE)

    print(f"Done. Results written to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
