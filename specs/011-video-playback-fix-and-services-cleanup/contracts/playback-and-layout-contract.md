# Contract: Playback Routing & Services File Layout

**Feature**: `011-video-playback-fix-and-services-cleanup`  
**Date**: 2026-12-12  

---

## 1. Backend Media Serving & Download Contract (`app.py`)

### `_resolve_output_relpath(requested_path: str) -> Optional[str]`
- Normalizes slashes and validates against directory traversal outside `outputs/`.
- Checks direct `outputs/<requested_path>` first.
- Falls back to scanning non-`temp` subdirectories inside `outputs/` (priority: `standard`, `substandard`, `no-lyrics`, `ouput-old`, then `os.walk` excluding `temp`) matching `os.path.basename(requested_path)`.
- Returns relative path inside `outputs/` (with forward slashes) if found, else `None`.

### Routes
- `GET /outputs/<path:filename>`: Serves resolved relative file inside `outputs/` (supporting HTTP Range requests natively via `send_from_directory`).
- `GET /outputs-no-lyrics/<path:filename>`: Checks legacy `outputs-no-lyrics/` if present, otherwise falls back to `_resolve_output_relpath(f"no-lyrics/{filename}")` -> any matching `outputs/` file.
- `GET /download/<path:filename>` & `GET /download/no-lyrics/<path:filename>`: Uses the same safe resolver with `as_attachment=True`.

### API Payload URL Encoding
- `POST /api/render-single` returns URL-encoded `video_url` and `download_url`:
  `f"/{encoded_folder}/{urllib.parse.quote(output_file, safe='')}"`
- `GET /api/get-videos-db` returns `videos` array where each item preserves existing fields and adds `play_url` and `download_url` (URL-encoded, resolved cleanly against physical location if moved!).

---

## 2. Frontend Safe Playback Contract (`index.html`, `manage.html`)

- **Main Queue (`templates/index.html`)**:
  - Clicking "Xem video" calls `openResultVideo(itemId)` looking up `item` in `rawQueueData` rather than inline string interpolation.
- **Management Page (`templates/manage.html`)**:
  - Clicking "Xem" calls `playVideoById(vidId)` looking up `vid` in `allVideos` and using `vid.play_url` (or properly encoded URL via `encodePathSegments()`).

---

## 3. Consolidated `services/` File Contract

- `services/extract_lyrics.py`: Exports `extract_raw_lyrics`, `refine_lyrics_hybrid`, `clean_lyrics_with_ai`, `format_lyrics_by_code`, `evaluate_lyrics_quality`, `strip_promo_chatter`, `is_valid_lyrics`, `get_first_line`, `process_video_to_perfect_lyrics`.
- `services/config_service.py`: `CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')`.
- `services/render_pipeline.py`: `VIDEOS_DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'videos_db.json')`.
- Root directory contains NO copies of `extract_lyrics.py`, `config.json`, or `videos_db.json`.
