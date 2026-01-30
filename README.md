# News Browser

Local HTML-based browser for News articles with audio playback.

## Project structure

```
news-browser/
├── index.html         # Single-page app (open in browser)
├── build.py           # Python script to scan articles and inject data into index.html
└── data/              # Article files directory
    ├── *.txt          # Article text files (first line = title, rest = body)
    ├── *.jpg          # Article images
    └── *.mp3          # Article audio recordings (filename includes title)
```

## File naming convention

All article files use the pattern `YYYYMMDDXXXXX` where:
- `YYYYMMDD` is the publication date
- `XXXXX` is a numeric ID

Each article has three associated files:
- `YYYYMMDDXXXXX.txt` -- article text (first line is the title)
- `YYYYMMDDXXXXX.jpg` -- article image
- `YYYYMMDDXXXXX <title>.mp3` -- audio recording (filename contains the article title)

## How it works

### build.py

The HTML file cannot dynamically read local files due to browser security restrictions (`file://` CORS). Instead, `build.py` scans the `data/` subdirectory for `*.txt` files, reads their content, finds matching `.mp3` files, and injects the article data as JSON into `index.html` between `/*ARTICLE_DATA*/` and `/*END_ARTICLE_DATA*/` markers. Image and audio paths in the injected data are prefixed with `data/`.

Run after adding or removing articles:
```
python3 build.py
```

The script uses string replacement (not regex `.sub()`) to avoid backslash interpretation issues with `\n` in JSON strings.

### index.html

A self-contained single-page app with no external dependencies. All CSS and JS are inline.

**Features:**

- **Month navigation** -- articles grouped by month, with arrow buttons to navigate. Articles within a month are grouped by day, newest first.
- **Search** -- free-text search filters across all articles regardless of month. Search terms are highlighted in both title and body text. Month navigation is hidden during search.
- **Image lightbox** -- clicking an article image opens it fullscreen in a dark overlay. Click anywhere to dismiss.
- **Per-article audio** -- each article has a play/stop button for its audio recording.
- **Playlist** -- "Play all" button queues all currently displayed articles' audio. A fixed bottom bar shows playback controls (prev, play/pause, next), current track title and position. Repeat mode cycles through: play to end, repeat all, repeat one. The playlist is automatically cleared on month change or new search.
- **Help tooltip** -- hover over the `?` icon in the header for usage instructions.

**Key implementation details:**

- Article data is stored in `RAW_ARTICLES` as a JSON array between marker comments. The `build.py` script replaces everything between these markers.
- The `escapeHtml()` function sanitizes text before insertion. The `highlight()` function wraps search matches in `<mark>` tags after escaping, so HTML injection is not possible.
- Audio playback has two independent systems: per-article buttons (`toggleAudio`) and the playlist (`plPlay`). They share the same `currentAudio`/`currentBtn` state for the per-article buttons only; the playlist uses its own `plAudio` state.

