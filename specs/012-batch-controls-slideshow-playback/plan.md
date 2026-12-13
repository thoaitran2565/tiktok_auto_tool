# Implementation Plan: Batch Controls, Test Hub, Slideshow Lyrics Fix & Playback Reliability

**Branch**: `012-batch-controls-slideshow-playback` | **Date**: 2026-12-12 | **Spec**: [spec.md](file:///d:/Code/tools/tiktok_auto_render_tool/specs/012-batch-controls-slideshow-playback/spec.md)

**Input**: Feature specification from `/specs/012-batch-controls-slideshow-playback/spec.md`

## Summary

Deliver 6 cohesive reliability and usability improvements across the TikTok Auto Render Tool:
1. **Batch Completion Notification**: Display an in-app summary toast/banner (plus optional browser `Notification` + synthesized chime) when `startBatchRender()` finishes all renderable items without manual cancellation.
2. **Batch Multi-Image Toggle + Persistence**: Add a global master multi-image switch (`POST /api/toggle-multi-image-all`) with loading UI feedback, persisting `multi_image_default` in `services/config.json` via `ConfigService`, preserving per-item overrides, and enforcing zero-duplicate allocation against `ImageBookmarkService`.
3. **Web Video Playback Reliability**: Add `-movflags +faststart` and explicit `video/mp4` byte-range serving, normalize Unicode (`NFC`/`NFD`) and hydrate queue/DB URLs + `file_exists`, and reset `<video>` media state with actionable `onerror` diagnostics in both `templates/index.html` and `templates/manage.html`.
4. **Test Hub Navigation**: Rename `"Test Lyrics"` nav links to `"Test"` -> `GET /test` serving `templates/test_hub.html`, moving the lyrics tester view to `GET /test/lyrics` (`templates/test.html`).
5. **Stationary Lyrics Overlay on Slideshow Videos**: Keep background slides purely image-based (`temp_slide_*.png`) and overlay a single static transparent `1080x1920` RGBA layer (`temp_overlay_*.png`, corner logo + lyrics) onto the post-`xfade` background stream in FFmpeg (`render_slideshow_video`) and MoviePy fallback.
6. **Capitalization-Aware Code Lyric Formatting**: Add `_split_by_capital_starters()` inside `services/extract_lyrics.py` (`format_lyrics_by_code()`) to detect unpunctuated phrase-starting uppercase words while guarding all-caps phrases, multi-word proper nouns, and 1-word orphans.

## Technical Context

**Language/Version**: Python 3.11 + Vanilla HTML5/CSS3/ES2020 JavaScript  
**Primary Dependencies**: Flask (HTTP server + range responses), FFmpeg subprocess (`h264_nvenc` / `h264_qsv` / `h264_mf` / `libx264`), MoviePy, Pillow, Faster-Whisper, Google GenAI SDK  
**Storage**: Local JSON files (`services/config.json`, `services/videos_db.json`, `image_bookmarks.json`) and local filesystem (`outputs/` subdirectories)  
**Testing**: Isolated E2E Python verification scripts (`scratch/test_feature_012_suite.py` + `py_compile`) using temporary folders, dummy generated media, and Flask `app.test_client()`  
**Target Platform**: Windows local desktop web application (Chromium/Edge)  
**Project Type**: Local web application (Flask backend + decoupled `services/` domain modules + Jinja2/HTML frontend)  
**Performance Goals**: Instant (`<200ms`) video modal load via `-movflags +faststart`; fast multi-video batch toggle (`<500ms` for 20+ items); native FFmpeg hardware encoding speed preserved for stationary overlay slideshows  
**Constraints**: Strict zero-duplicate image assignment against bookmark history & active queue; never leak `outputs/temp/`; block directory traversal (`..`)  
**Scale/Scope**: Single-operator desktop batch pipeline (typically 5–100 queued videos per session, thousands of archived videos in `videos_db.json`)

## Constitution Check

*GATE: Evaluated both before Phase 0 and after Phase 1 design.*

| Principle | Compliance Check | Status |
|-----------|------------------|--------|
| **I. Pipeline Modularity & Decoupled Core** | Multi-image overlay composition (`RenderPipeline`, `FFmpegEncoderService`), batch queue pool logic (`QueueService`), config persistence (`ConfigService`), and capitalization lyric splitting (`services/extract_lyrics.py`) remain standalone, decoupled Python modules testable without Flask. | PASS |
| **II. Standard 9:16 Media Formatting & Visual Integrity** | All slides and static overlay layers remain strictly `1080x1920` with 20% dimming (`0.8` brightness), stationary corner logo `(W-250-100, 260)`, and centered lyrics bounded safely (`<=80%` height cap). | PASS |
| **III. Fail-Safe Media & Resource Management (NON-NEGOTIABLE)** | Temporary `temp_overlay_*.png` and `temp_slide_*.png` live strictly inside `outputs/temp/` and are cleaned up via `_cleanup_temp_paths`; `outputs/temp/` remains blocked from web serving; missing files report explicit status instead of silent errors. | PASS |
| **IV. Resilient AI & External Service Degradation** | Requirement 6 directly strengthens local code-only lyric formatting (`format_lyrics_by_code`) so transcription lacking punctuation renders cleanly with zero API dependence. | PASS |
| **V. Observability & Asynchronous Processing** | Batch multi-image toggle acquires locks cleanly on the server, exposes loading states in UI, and surfaces batch completion summaries cleanly upon finish. | PASS |

**Post-Phase 1 Gate Re-check**: All design artifacts (`research.md`, `data-model.md`, `contracts/batch-controls-and-fixes-contract.md`, `quickstart.md`) satisfy Principles I–V with zero violations requiring complexity justification.

## Project Structure

### Documentation (this feature)

```text
specs/012-batch-controls-slideshow-playback/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── checklists/
│   └── requirements.md
├── contracts/
│   └── batch-controls-and-fixes-contract.md
└── tasks.md             # Created next by /speckit-tasks
```

### Source Code (repository root)

```text
app.py                              # Routes (/test Hub, /test/lyrics, /api/toggle-multi-image-all, range/Unicode video serving)
services/
├── config_service.py               # Persist multi_image_default in services/config.json
├── config.json                     # Runtime configuration (updated schema with multi_image_default)
├── extract_lyrics.py               # Capitalization-aware _split_by_capital_starters + format_lyrics_by_code
├── ffmpeg_encoder.py               # -movflags +faststart + static overlay compositing in render_slideshow_video
├── queue_service.py                # toggle_all_multi_image, auto-apply multi_image_default, hydrate video_url/download_url
└── render_pipeline.py              # Separate background slides vs static RGBA temp_overlay_*.png + cleanup
templates/
├── index.html                      # Global multi-image toggle w/ loading, completion notification, safe video modal, "Test" nav btn
├── manage.html                     # Safe player reload/error diagnostics, file_exists indicator, "Test" nav btn
├── test_hub.html                   # NEW: Extensible Test Hub page (/test) featuring "Test Lyrics" launcher
└── test.html                       # Lyrics tester (/test/lyrics) with back link to /test Hub
scratch/
└── test_feature_012_suite.py       # NEW: Isolated E2E verification suite covering all 4 quickstart scenarios
```

**Structure Decision**: Retain the repository's unified Flask + `services/` + `templates/` layout established by prior features, isolating new modular views (`templates/test_hub.html`) cleanly without breaking existing API callers.

## Complexity Tracking

No Constitution violations or exceptional complexity patterns introduced.
