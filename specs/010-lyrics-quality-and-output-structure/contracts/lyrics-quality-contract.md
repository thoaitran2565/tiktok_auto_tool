# Contract: Lyrics Quality Pipeline & Structured Outputs

**Feature**: `010-lyrics-quality-and-output-structure`  
**Date**: 2026-12-12  

---

## 1. Lyrics Processing & Quality Evaluation Contract (`extract_lyrics.py`)

### `evaluate_lyrics_quality(candidate_text: str, raw_text: str = "") -> Dict[str, Any]`
Evaluates lyric formatting & content suitability:
- Rejects `is_acceptable = False` if:
  1. Empty, whitespace-only, or fails `is_valid_lyrics()` (disclaimer/noise).
  2. Contains AI meta-chatter (`dưới đây là`, `lời bài hát được ngắt`, markdown fences ` ``` `).
  3. Crammed on 1 line: `line_count == 1` AND (`char_count > 55` OR `word_count > 10`).
  4. Fewer than 2 non-empty lines (`line_count < 2`).
  5. Any single line exceeds `65` characters (`max_line_chars > 65`).
  6. Too short: `word_count < 6` AND `len(stripped_no_ws) < 25`.
  7. Over-truncated vs raw text: `raw_word_count >= 12` AND `word_count < raw_word_count * 0.45`.
- Assigns `tier`:
  - `"no_lyrics"` if invalid/empty/disclaimer.
  - `"standard"` if passes content & formatting rules (`line_count >= 2` and `(word_count >= 6 or char_count >= 25)` and not promo/noise/crammed).
  - `"substandard"` otherwise (valid speech words present, e.g., very brief 1-line or `< 6` words).

### `format_lyrics_by_code(raw_lyrics: str) -> str`
Deterministic pure-Python formatter:
1. Removes promo/subscribe phrases.
2. Normalizes spacing and punctuation.
3. Splits sentences at `.?!;…` and breaks long clauses at `,` or balanced word/char chunks (`<= 46` chars per line).
4. Capitalizes each line cleanly and inserts stanza breaks every 4 lines when long.

### `refine_lyrics_hybrid(raw_lyrics: str) -> Dict[str, Any]`
Returns:
```python
{
    "full_lyrics": str,
    "lyric_source": "AI" | "Code" | "None",
    "quality_tier": "standard" | "substandard" | "no_lyrics",
    "quality_report": Dict[str, Any],
    "has_lyrics": bool
}
```
(`clean_lyrics_with_ai(raw_lyrics)` remains backward compatible returning `(full_lyrics, lyric_source)` powered internally by this hybrid flow.)

---

## 2. Canvas & Height-Bound Contract (`services/render_pipeline.py`)

### `create_lyrics_image_pil(text: str, img_width: int = 1080, target_height: int = 1920, font_size: int = 30) -> Image.Image`
- Wraps lines strictly within `max_text_width = img_width - 160` (`920px`) using Pillow `draw.textlength()`.
- Caps rendered height at `max_allowed_height = int(target_height * 0.80)` (`1536px`).
- Appends wrapped lines sequentially from index 0 and breaks cleanly BEFORE exceeding `max_allowed_height`, ensuring whole leading lines remain visible and overflow tail lines are omitted.

---

## 3. Pipeline Paths & HTTP Endpoints Contract

### Temp & Output Subdirectories
- Temp files: `outputs/temp/temp_audio_{id}_{uid}.mp3`, `outputs/temp/temp_canvas_{id}_{uid}.png`, `outputs/temp/temp_slide_{id}_{uid}_{idx}.png`, `outputs/temp/temp_test_audio_{id}_{uid}.mp3`, `outputs/temp/temp_moviepy_{id}_{uid}.m4a`.
- Export videos: `outputs/standard/<file>.mp4`, `outputs/substandard/<file>.mp4`, `outputs/no-lyrics/Cuộc sống chill <ts>.mp4`.

### API Payloads (`app.py`)
- `POST /api/render-single` response includes:
  - `'output_file'`, `'output_folder'` (`'outputs/standard'`, `'outputs/substandard'`, or `'outputs/no-lyrics'`), `'quality_tier'`, `'lyric_source'`, `'video_url'` (`/<output_folder>/<output_file>`), `'download_url'` (`/download/file?folder=...&filename=...`).
- `POST /api/test-lyrics` response includes:
  - `'quality_tier'`, `'quality_report'`, `'lyric_source'` (`'AI'`, `'Code'`, `'None'`).
- Serving & Download Routes:
  - `GET /outputs/<path:filename>` serves nested paths like `/outputs/standard/foo.mp4`, `/outputs/substandard/foo.mp4`, `/outputs/no-lyrics/foo.mp4`, and legacy `/outputs/foo.mp4`.
  - `GET /outputs-no-lyrics/<path:filename>` preserved for legacy DB entries.
  - `GET /download/<path:filepath>` (or `/download/file`) resolves safely inside `outputs/` or `outputs-no-lyrics/` preventing directory traversal.
