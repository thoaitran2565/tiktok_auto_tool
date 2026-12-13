# API & UI Contracts: Feature 012

**Feature**: `012-batch-controls-slideshow-playback`  
**Date**: 2026-12-12

## 1. Configuration API Extensions (`app.py`)

### `GET /api/config`
Returns persisted defaults including `multi_image_default`:
```json
{
  "success": true,
  "image_folder": "D:\\Media\\Images",
  "video_folder": "D:\\Media\\Videos",
  "performance_profile": "max_speed",
  "multi_image_default": false
}
```

### `POST /api/set-multi-image-default` (optional helper if toggled with empty queue)
- **Request**: `{ "enabled": true }`
- **Response (`200`)**: `{ "success": true, "multi_image_default": true }`

## 2. Batch Multi-Image Toggle API (`app.py` + `services/queue_service.py`)

### `POST /api/toggle-multi-image-all`
Toggles multi-image mode across all unlocked queue items and persists `multi_image_default` into `services/config.json`.
- **Request**: `{ "enabled": true }`
- **Response (`200`)**:
```json
{
  "success": true,
  "multi_image_default": true,
  "updated_count": 12,
  "skipped_locked_count": 1,
  "exhausted_count": 0,
  "exhausted_warning": false,
  "message": "Đã bật nhiều ảnh hàng loạt cho 12 video.",
  "queue": [ ...serialized items... ],
  "bookmark_stats": { ... }
}
```
- **Error (`400`)**: Returned if folders are not initialized yet (still persists `multi_image_default` if requested via `/api/set-multi-image-default`, or instructs user to scan folders first).
- **Partial Exhaustion Behavior**: If unused image pool runs out while allocating batches to unlocked items, returns `200` with `exhausted_warning: true`, `exhausted_count > 0`, cleanly marking unfulfilled items as `'Chờ ảnh mới'` (`image_exhausted: true`) without duplicating any already assigned image.

## 3. Queue Serialization & Scan Contract (`POST /api/scan-folders`, `GET /api/refresh-queue`)

- Response payload adds top-level `'multi_image_default': bool`.
- Newly scanned items inherit `ConfigService.get_multi_image_default()`.
- Serialized completed items always include populated `'video_url'` and `'download_url'` resolved cleanly via `_resolve_output_relpath` / `_encode_url_path`.

## 4. Video Serving & Library Contract (`app.py`)

- `GET /outputs/<path:filename>`, `GET /outputs-no-lyrics/<path:filename>`, `GET /download/<path:filename>`, `GET /download/no-lyrics/<path:filename>`:
  - Normalize Unicode (`NFC`/`NFD`) when matching filenames across subdirectories.
  - Exclude `outputs/temp/` and traversal paths (`..`).
  - Serve `.mp4` files with `mimetype='video/mp4'` and `conditional=True` (`Accept-Ranges: bytes` / `206 Partial Content`).
  - Reject 0-byte incomplete files as unplayable (`404`).
- `GET /api/get-videos-db`:
  - Includes `'file_exists': bool` alongside `'resolved_folder'`, `'play_url'`, and `'download_url'`.

## 5. Test Hub Navigation Contract

- `GET /test` -> Renders `templates/test_hub.html` (Test Hub page with `"Test Lyrics"` card linking to `/test/lyrics` + extensible grid layout for future test modules).
- `GET /test/lyrics` -> Renders `templates/test.html` (Existing Lyrics Testing UI, preserving `/api/test-scan-videos` and `/api/test-lyrics`, plus back button to `/test` Test Hub).
- `templates/index.html` & `templates/manage.html`: Top bar button text changed from `"Test Lyrics"` to `"Test"` pointing to `/test`.

## 6. Batch Completion Notification Contract (`templates/index.html`)

- Triggered inside `startBatchRender()` ONLY when:
  - User did NOT press `"Dừng Lại"` (`manualStop === false`), AND
  - Loop finishes processing all eligible items with 0 remaining `'Chờ render'` items (and did not halt due to unhandled queue interruption).
- Displays toast/banner summary with:
  - Total completed count (`hoàn thành`), failed count (`lỗi`), and a direct CTA to `/manage` (`"Xem Video Kết Quả"`).
  - Optional browser `Notification` (when `'granted'`) and Web Audio chime.

## 7. Multi-Image Slideshow Overlay Contract (`RenderPipeline` & `FFmpegEncoderService`)

- `FFmpegEncoderService.render_slideshow_video(slide_canvas_paths, audio_path, output_path, total_duration, transition_duration=0.65, fps=24, overlay_path=None)`:
  - When `overlay_path` is supplied and exists: composites `overlay_path` statically at `(0, 0)` above the post-`xfade` background stream.
  - All FFmpeg MP4 muxing commands (`render_static_video`, `render_slideshow_video`, and fallback `libx264` commands) MUST include `'-movflags', '+faststart'`.

## 8. Capitalization-Aware Code Formatter Contract (`services/extract_lyrics.py`)

- `format_lyrics_by_code(raw_lyrics: str, max_line_chars: int = 44) -> str`:
  - Applies `strip_promo_chatter()`, punctuation/newline splitting, `_split_by_capital_starters()`, and `_split_long_clause()` / `_split_words_balanced()`.
  - Capitalization splitting preserves all-caps lines untouched and avoids single-word orphans or splitting consecutive capitalized proper names needlessly.
