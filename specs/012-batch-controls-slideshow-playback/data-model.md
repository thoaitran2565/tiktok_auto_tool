# Data Model: Feature 012

**Feature**: `012-batch-controls-slideshow-playback`  
**Date**: 2026-12-12

## 1. Persistent Configuration (`services/config.json`)

Managed via `ConfigService` (`services/config_service.py`):

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `image_folder` | string | `""` | Configured source image directory path |
| `video_folder` | string | `""` | Configured source video directory path |
| `performance_profile` | string | `"max_speed"` | Active FFmpeg encoding speed/quality profile (`"max_speed"` \| `"balanced"`) |
| `multi_image_default` | boolean | `false` | **NEW**: Persisted preference indicating whether batch multi-image mode is ON/OFF across sessions and scans |

**Validation Rules**:
- Missing or legacy `config.json` lacking `multi_image_default` defaults cleanly to `False`.
- Boolean coercion applies on read/write (`bool(data.get('multi_image_default', False))`).

## 2. Video Queue Item (`QueueService._session_data['queue']`)

Existing structure extended cleanly:

| Field | Type | Description |
|-------|------|-------------|
| `id` | int | Queue index identifier |
| `video_path`, `video_name` | string | Source video path & filename |
| `image_path`, `image_name` | string | Primary/single assigned image path & filename |
| `is_multi_image` | bool | Per-item multi-image flag (initialized from `multi_image_default` during scan unless overridden) |
| `image_count` | int | Target number of slideshow images (default `10`, range `2..max`) |
| `image_list` | list[string] | Ordered unique image filenames assigned to this item |
| `status` | string | `"Chờ render"` \| `"Đang render"` \| `"Hoàn thành"` \| `"Lỗi"` \| `"Chờ ảnh mới"` |
| `is_locked` | bool | Locks item after completion |
| `output_file`, `output_folder` | string | Output video filename and resolved folder (`"outputs/standard"`, etc.) |
| `video_url`, `download_url` | string | **NEW in serialized output**: Canonical URL-encoded playback and download routes (hydrated reliably on both `/api/render-single` and `serialize_queue_for_client()`) |

**State Invariants**:
- No image filename may appear twice within an item's `image_list` or across any two active items (`image_name` + `image_list`) in the queue, or intersect `ImageBookmarkService.get_used_images(image_folder)`.
- Batch toggle (`toggle_all_multi_image`) skips items with `is_locked == True` or `status in ('Hoàn thành', 'Đang render')`.

## 3. Video Database Record Playback Projection (`GET /api/get-videos-db`)

Enriched read projection returned to `/manage`:

| Field | Type | Description |
|-------|------|-------------|
| `resolved_folder` | string | Actual folder containing the existing file on disk |
| `play_url` | string | URL-encoded `/outputs/...` route |
| `download_url` | string | URL-encoded `/download/...` route |
| `file_exists` | bool | **NEW**: `True` when a non-empty playable file exists at the resolved disk path; `False` if missing/0-byte |

## 4. Slideshow Render Assets (Ephemeral in `outputs/temp/`)

When `is_multi_image` is active (`len(image_paths) >= 2`):
- `temp_slide_paths`: N × `1080x1920` RGB/PNG dimmed background-only slide frames (NO lyrics, NO logo).
- `temp_overlay_path`: 1 × `1080x1920` RGBA transparent PNG containing fixed corner logo (`logo-text.png`) + fixed centered lyrics canvas (`create_lyrics_image_pil`), composited once at `(0, 0)` on top of the post-transition slideshow stream.
