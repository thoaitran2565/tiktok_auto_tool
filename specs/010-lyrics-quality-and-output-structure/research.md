# Phase 0 Research: Lyrics Quality Pipeline, Render Bug Fixes & Structured Output Directory

**Feature**: `010-lyrics-quality-and-output-structure`  
**Date**: 2026-12-12  
**Status**: Completed  

---

## Root Cause Diagnosis & Technical Decisions

### Root Cause 1: Single-Line Lyrics Rendering (`create_lyrics_image_pil`)
- **Finding**: `draw.multiline_text()` in Pillow ONLY splits at explicit `\n` characters. Whenever Gemini AI timed out (15s fallback to Whisper `raw_lyrics`, which is a continuous paragraph without `\n`) or returned an unwrapped line, Pillow drew the entire text horizontally off the right edge of the `1080px` canvas on 1 line.
- **Decision**: Implement pixel-exact word-wrapping in `create_lyrics_image_pil()` inside `services/render_pipeline.py` using `draw.textlength(..., font=font)` constrained to `max_text_width = img_width - 2 * margin_x` (`920px`). Unbroken single tokens exceeding `max_text_width` are character-wrapped cleanly.
- **Rationale**: Guarantees 100% of text stays inside horizontal margins regardless of upstream source or formatting.

---

### Root Cause 2: `UnboundLocalError: cannot access local variable 'file_prefix'` & `temp_audio_0.mp3 not found`
- **Finding A (`file_prefix`)**: In `services/render_pipeline.py`, `pre_fetch_item()` computed `file_prefix` in Stage 3 (lines 269/273) but omitted `"file_prefix"` from the `artifact` dictionary (lines 329–348). When `render()` took the `if prefetched:` fast path (used by item #2+ in batch mode), `file_prefix` was never bound in `render()`, causing Stage 6 (`'title': file_prefix` at line 768) to crash with `UnboundLocalError`.
- **Finding B (`temp_audio_0.mp3 not found`)**: Both `pre_fetch_item()` and `render()` used identical deterministic paths (`temp_audio_{item_id}.mp3`). When a prefetch thread ran slowly or `QueueService` called `clear_prefetch(item_id)` while a thread was mid-flight or timed out after `join(timeout=30)`, one thread deleted the shared file while another thread tried to encode with it.
- **Decision**:
  1. Persist `"file_prefix"`, `"quality_tier"`, and `"quality_report"` inside `pre_fetch_item()`'s `artifact`, restore them in `if prefetched:`, and guarantee safe fallback initialization at the top of `render()`.
  2. Assign run-unique temporary filenames (`f"temp_audio_{item_id}_{run_uid}.mp3"`, canvas, slide, and MoviePy `temp_audiofile`) inside `outputs/temp/`, wait safely or cancel stale prefetch, and assert `os.path.exists(temp_audio_path) and os.path.getsize(temp_audio_path) > 0` after extraction and before FFmpeg encoding.
- **Rationale**: Eliminates both crash modes completely across concurrent and pipelined batch execution.

---

### Root Cause 3: Overflowing Full-Screen Lyrics Height
- **Finding**: `create_lyrics_image_pil()` previously set `max_allowed_height = int(target_height * 0.9)` (`1728px`) and cropped vertically via `txt_img.crop(...)`, which covered nearly the full screen and sliced halfway through bottom lines.
- **Decision**: Reduce cap to `max_allowed_height = int(target_height * 0.80)` (`1536px` out of `1920px`) and build the rendered line list top-down, checking `draw.multiline_textbbox(...)` after each candidate line and stopping cleanly BEFORE adding any line that pushes total rendered height over `80%`.
- **Rationale**: Preserves whole top/beginning lines intact while cleanly hiding trailing overflow lines.

---

### Decision 4: Lyrics Quality Gate (`evaluate_lyrics_quality`) & Pure-Code Formatter (`format_lyrics_by_code`)
- **Context**: Relying solely on Gemini AI (with a slow 15s timeout and no validation of returned formatting) caused single-line fallbacks, slow stalls, and occasional malformed outputs.
- **Decision**:
  - Implement `format_lyrics_by_code(raw_lyrics)` in `extract_lyrics.py`: strips common Vietnamese promo/subscribe spam, normalizes punctuation/whitespace, splits at sentence boundaries (`.`, `?`, `!`, `;`, `…`), splits long clauses at `,` or natural balanced chunk lengths (~6–9 words / <= 46 chars), capitalizes each line cleanly, and separates stanzas every 4 lines.
  - Implement `evaluate_lyrics_quality(text, raw_text="")` checking:
    1. Valid non-disclaimer text (not empty/noise/AI refusal).
    2. No single-line cramming (`line_count == 1` with length > 55 chars or > 10 words).
    3. At least 2 non-empty lines (`line_count >= 2`).
    4. Balanced line length (`max_line_chars <= 65`).
    5. Meaningful minimum content (`word_count >= 6` or `char_count >= 25`).
    6. Zero AI meta-chatter/markdown artifacts and minimum word retention (`>= 45%` of raw words if `raw_words >= 12`).
  - Hybrid execution flow:
    - Reduce Gemini API timeout from 15s to **8.0s**.
    - Evaluate API response with `evaluate_lyrics_quality`. If accepted, use AI output (`source = "AI"`).
    - If API fails, times out, lacks API key, or fails quality check -> automatically run `format_lyrics_by_code(raw_lyrics)` (`source = "Code"`).
    - Re-evaluate final lyrics to assign output tier: `"standard"` (`outputs/standard/`), `"substandard"` (`outputs/substandard/`), or `"no_lyrics"` (`outputs/no-lyrics/`).

---

### Decision 5: Centralized Subdirectory Layout Inside `outputs/`
- **Decision**: Reorganize all output artifacts inside `outputs/`:
  - `outputs/standard/` — standard quality lyric videos
  - `outputs/substandard/` — substandard lyric videos needing manual check
  - `outputs/no-lyrics/` — chill instrumental/non-lyric videos
  - `outputs/temp/` — ALL temporary artifacts (`temp_audio_*`, `temp_canvas_*`, `temp_slide_*`, `temp_test_audio_*`, `temp_moviepy_*`)
  - Automatically sweep stale `temp_*` and `TEMP_MPY_*` artifacts from project root and top-level `outputs/` into cleanup on startup/pipeline init.
  - Keep `/outputs/<path:filename>` and `/outputs-no-lyrics/<path:filename>` plus updated download routes (`/download/subpath/<path:filename>`) backward-compatible so legacy `videos_db.json` entries continue playing and downloading smoothly.
