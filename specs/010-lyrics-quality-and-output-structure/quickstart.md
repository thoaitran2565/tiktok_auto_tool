# Quickstart Validation Guide: Lyrics Quality Pipeline, Render Bug Fixes & Structured Output Directory

**Feature**: `010-lyrics-quality-and-output-structure`  
**Date**: 2026-12-12  

---

## 1. Prerequisites

- Python environment with Flask, MoviePy, Pillow, and FFmpeg installed.
- Isolated test workspace in `scratch/` so production media folders remain untouched.

---

## 2. Validation Scenarios

### Scenario 1: Single-Line Word Wrapping & 80% Max Height Cap
1. Pass a continuous 200-character Vietnamese paragraph with **zero `\n` characters** into `create_lyrics_image_pil()`.
2. **Verify**:
   - Text wraps cleanly onto multiple lines; all text pixels fit inside horizontal safe bounds (`[80px, 1000px]`).
3. Pass an ultra-long 60-line transcript into `create_lyrics_image_pil(text, target_height=1920)`.
4. **Verify**:
   - Returned PIL image height is strictly `<= int(1920 * 0.80)` (`1536px`).
   - Top/beginning lines are intact and readable; trailing overflow lines are cleanly omitted without slicing characters halfway vertically.

### Scenario 2: Quality Gate & Pure-Code Fallback Formatter
1. Call `evaluate_lyrics_quality()` on:
   - Single-line 120-char text -> `is_acceptable: False` (`single_line_crammed`).
   - Too short 3-word clip -> `is_acceptable: False` (`too_short`), `tier: "substandard"`.
   - Clean 6-line formatted lyrics -> `is_acceptable: True`, `tier: "standard"`.
2. Call `format_lyrics_by_code()` on raw Whisper speech containing promo chatter + continuous lyrics.
3. **Verify**:
   - Promo chatter removed; multi-line poetic output produced; all lines `<= 48` chars.
4. Mock Gemini API failure/timeout inside `refine_lyrics_hybrid()` -> verify immediate fallback to `format_lyrics_by_code` (`lyric_source == "Code"`).

### Scenario 3: `file_prefix` Prefetch Pipeline & Temp File Isolation (`outputs/temp/`)
1. Run `pre_fetch_item(0, ...)` followed by `render(0, ...)` (pipelined fast path) using a dummy video clip and dummy image.
2. **Verify**:
   - `artifact["file_prefix"]` is populated and `render()` completes Stage 6 with `success: True` (zero `UnboundLocalError: cannot access local variable 'file_prefix'`).
   - Zero `FileNotFoundError: temp_audio_*.mp3 not found` errors occur even if `clear_prefetch` or concurrent runs execute.
   - Zero `temp_*` or `TEMP_MPY_*` files exist in root directory or outside `outputs/temp/`, and `outputs/temp/` is clean after completion.

### Scenario 4: Structured `outputs/` Subdirectories & Web Playback Routing
1. Verify rendered video routing for:
   - Standard lyrics -> saved under `outputs/standard/`
   - Substandard lyrics -> saved under `outputs/substandard/`
   - Non-lyric video -> saved under `outputs/no-lyrics/Cuộc sống chill [timestamp].mp4`
2. Verify `/api/test-lyrics`, `/outputs/<path:filename>`, `/manage`, and `/` preview/download links work for both new subdirectory paths and legacy entries.
