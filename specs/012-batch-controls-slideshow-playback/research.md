# Research & Architectural Decisions: Feature 012

**Feature**: `012-batch-controls-slideshow-playback`  
**Date**: 2026-12-12

## 1. Root Causes of Inconsistent Video Playback ("xem video cái được cái không")

- **Finding A (Missing MP4 `moov` atom faststart)**: `FFmpegEncoderService.render_static_video()` and `FFmpegEncoderService.render_slideshow_video()` in `services/ffmpeg_encoder.py` invoke FFmpeg without `-movflags +faststart`. Without `+faststart`, the `moov` metadata atom is placed at the tail of the MP4 container, causing browser `<video>` elements to intermittently fail initial buffering or seeking on certain hardware-encoded or larger clips.
- **Finding B (Unicode Normalization & Missing Queue URL Hydration)**: `_resolve_output_relpath()` in `app.py` checks exact string equality `target_name in filenames`. On Windows + web requests, NFC vs NFD Vietnamese diacritic encoding differences can fail exact filename lookup. Additionally, `QueueService.serialize_queue_for_client()` omits `video_url` and `download_url`, so refreshed sessions rely on client-side folder guesses (`output_folder` defaulting to `'outputs'`).
- **Finding C (Missing Frontend `<video>` State Reset & Error Feedback)**: Both `templates/index.html` (`openMediaModal`) and `templates/manage.html` (`playVideo`) assign `.src` directly without calling `.load()` after resetting prior `<video>` playback, catch-guarding `.play()` promises, or showing an `onerror` diagnostic alert when a file in `videos_db.json` has been deleted from disk or fails to decode.
- **Decision**:
  1. Add `'-movflags', '+faststart'` and explicit `'video/mp4'` MIME + `conditional=True` byte-range serving across FFmpeg and Flask routes.
  2. Normalize Unicode (`NFC`) in `_resolve_output_relpath()`, verify non-zero file size (`os.path.getsize > 0`), and populate `video_url`/`download_url`/`file_exists` in serialized queue & DB payloads.
  3. Cleanly tear down and reload `<video>` elements in both modal players and display actionable Vietnamese diagnostics on `error`/`stalled` events.
- **Alternatives Considered**: Converting videos to HLS/DASH chunks; rejected as unnecessary complexity when `-movflags +faststart` + HTTP range serving makes standard H.264/AAC MP4 universally streamable in browsers.

## 2. Keeping Multi-Image Slideshow Lyrics Stationary

- **Finding**: In `services/render_pipeline.py` (`_generate_visual_assets`), when `is_multi_image` is active, both `logo-text.png` and `create_lyrics_image_pil(...)` are pasted directly onto every individual `temp_slide_*.png`. Then `FFmpegEncoderService.render_slideshow_video()` runs `xfade=transition=slideleft` across those pre-composited slides, causing the lyrics and logo on the outgoing slide to slide left off-screen and the incoming slide's lyrics to slide in from the right.
- **Decision**: Separate background slides from foreground overlays:
  1. Generate `temp_slide_paths` containing ONLY dimmed, aspect-fitted background images (`SlideshowService.fit_image_vertical`).
  2. Generate one transparent `1080x1920` RGBA foreground overlay PNG (`temp_overlay_*.png`) containing the fixed corner logo and centered wrapped lyrics.
  3. In `FFmpegEncoderService.render_slideshow_video(..., overlay_path=...)`, run `xfade=transition=slideleft` solely across the background slide streams into `[bg_out]`, then apply a single static `[bg_out][ov_idx:v]overlay=0:0:shortest=1[final_v]` composite stage using `-loop 1 -t <total_duration> -i <overlay_path>`.
- **Rationale**: Foreground overlays stay locked at `(0, 0)` across 100% of frames while retaining full native FFmpeg filtergraph encoding speed; MoviePy fallback already composites `logo_clip` and `lyric_clip` above `slideshow_clip`.
- **Alternatives Considered**: Re-implementing slideshow exclusively in MoviePy Python frame-by-frame loops; rejected because it sacrifices native FFmpeg hardware encoding speed (5-10x slower).

## 3. Batch Multi-Image Toggle, Persistence & Anti-Duplicate Pool Allocation

- **Decision**:
  1. Extend `ConfigService` (`services/config.json`) with boolean `multi_image_default` (default `False`), plus `get_multi_image_default()` and `set_multi_image_default(enabled)`.
  2. Update `QueueService.scan_folders()` and `QueueService.refresh_queue_state()` to apply `ConfigService.get_multi_image_default()` automatically to unlocked/new items using the non-duplicate unused image pool.
  3. Add `QueueService.toggle_all_multi_image(enabled: bool)` exposed at `POST /api/toggle-multi-image-all`:
     - Persists `multi_image_default = enabled` via `ConfigService`.
     - Computes locked images (`used_bookmarks | locked_items_images`), then resets and reallocates images cleanly across unlocked items so previously assigned single images on unlocked items don't unnecessarily block building 10-image batches for those same items.
     - Assigns strict non-overlapping batches (or single images when `enabled=False`), stopping gracefully if unused images are exhausted and returning `updated_count`, `exhausted_count`, serialized `queue`, and updated `bookmark_stats`.
  4. Keep `QueueService.toggle_multi_image(item_id, enabled)`, `update_multi_image_count`, and `reroll_multi_images` fully operational for per-item overrides.
- **Rationale**: Single-call batch endpoint prevents N parallel HTTP race conditions that would corrupt queue image uniqueness locks and minimizes UI lag (single loading indicator for N videos).

## 4. Batch Completion Notification Strategy

- **Decision**: Track batch completion counters (`completed`, `failed`, `processed`) and manual-stop status inside `startBatchRender()` (`templates/index.html`). When the loop finishes with zero remaining `'Chờ render'` items and was NOT manually aborted by `stopBatchRender()`, display:
  - A prominent non-blocking completion toast/banner in the UI showing summary counts and a quick link to `/manage`.
  - A subtle synthesized Web Audio chime (guarded in try/catch, zero external audio file assets needed).
  - An optional desktop notification via the standard browser `Notification` API (permission requested cleanly on clicking `Bắt Đầu Render` if `'default'`, fired if `'granted'`).
- **Alternatives Considered**: Blocking `window.alert()`; rejected as intrusive and steals focus; toast + optional desktop notification informs background users cleanly without freezing the UI.

## 5. Extensible Test Hub (`/test` & `/test/lyrics`)

- **Decision**:
  - Rename the navigation button `"Test Lyrics"` to `"Test"` (`href="/test"`) in `templates/index.html` and `templates/manage.html`.
  - Serve a new modular Test Hub template `templates/test_hub.html` at `GET /test` displaying a grid of available test tools (starting with a prominent `"Test Lyrics"` card linking to `/test/lyrics`, plus placeholder structure for upcoming test modules).
  - Serve `templates/test.html` (the existing lyrics tester) at `GET /test/lyrics`, adding a convenient back link to `/test` (`Test Hub`). Keep existing `/api/test-scan-videos` and `/api/test-lyrics` endpoints untouched.

## 6. Capitalization-Aware Code Lyric Line Formatting

- **Decision**: Add `_split_by_capital_starters(clause: str) -> List[str]` inside `services/extract_lyrics.py`, invoked inside `format_lyrics_by_code()` prior to `_split_long_clause()`:
  - Skip capitalization splitting if text is predominantly uppercase (`>= 60%` of multi-letter alphabetic tokens are all-caps, e.g., `"EM ƠI QUAY VỀ"`).
  - Iterate tokens sequentially: start a new line before token `w_i` (`i >= 1`) when `w_i`'s leading alphabetic character is uppercase (`isupper()`) AND:
    - The current buffer has `>= 2` tokens, AND
    - Either the previous token was not capitalized OR (`curr` has `>= 3` tokens and the next token `w_{i+1}` exists and begins lowercase — indicating `w_i` starts a clause like `"... trời nhiều mây | Chợt nhớ em ..."` rather than a 2-word proper noun like `"Hà Nội"`), AND
    - Remaining words from `i` onward number `>= 2` (avoiding 1-word trailing orphans).
- **Rationale**: Handles unpunctuated Whisper Vietnamese verse transitions naturally while protecting proper nouns, acronyms, all-caps lines, and single-word orphans.
