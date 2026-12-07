# Contract: Unique Image Bookmark & Selection APIs

**Feature**: `009-unique-image-bookmark`  
**Date**: 2026-12-07  

---

## 1. Domain Service Contract (`ImageBookmarkService`)

### File: `services/image_bookmark_service.py`

#### `ImageBookmarkService.get_used_images(img_folder: str) -> Set[str]`
Returns the set of filenames recorded as already rendered for `img_folder`.

#### `ImageBookmarkService.mark_used(img_folder: str, image_names: List[str]) -> Dict[str, Any]`
Thread-safely records one or more image filenames into `data/image_bookmarks.json` for `img_folder` (deduplicated) and persists atomically via temp file + `os.replace`. Returns updated stats.

#### `ImageBookmarkService.reset_folder(img_folder: str) -> Dict[str, Any]`
Clears `used_images` for `img_folder`, increments `cycle_count`, records `last_reset_at`, persists atomically, and returns updated stats.

#### `ImageBookmarkService.get_stats(img_folder: str, all_images: Optional[List[str]] = None, active_exclude: Optional[Set[str]] = None) -> Dict[str, Any]`
Computes `total_images`, `used_count`, `active_queued_count`, `remaining_count`, `unassigned_remaining_count`, `cycle_count`, and `is_exhausted`.

---

## 2. Scanner Selection Contract (`ScannerService`)

### `ScannerService.scan_all_images(img_folder: str) -> List[str]`
Enumerates all valid `.png/.jpg/.jpeg/.webp` files inside `img_folder` using `os.scandir`.

### `ScannerService.get_random_image(img_folder: str, exclude: Optional[List[str]] = None) -> Optional[str]`
- Computes `unused = [f for f in scan_all_images(img_folder) if f not in (used_set | set(exclude or []))]`.
- Returns `random.choice(unused)` if `unused` is non-empty, else `None` (**never** falls back to already-used images).

### `ScannerService.get_random_images_batch(img_folder: str, count: int = 10, exclude: Optional[List[str]] = None) -> Tuple[List[str], int]` (or strict batch method)
- Samples strictly from `unused_pool = [f for f in all_images if f not in (used_set | set(exclude or []))]`.
- If `len(unused_pool) < count`, returns `[]` or partial error rather than filling remaining slots with duplicate/used images.
- Backward-compatible contract note: Callers inside `QueueService` and `app.py` check unused availability and return explicit error message + `exhausted: True` when insufficient unused images remain.

---

## 3. HTTP Endpoints Contract (`app.py`)

### `GET /api/image-bookmark-stats`
Query params: optional `image_folder` (defaults to session/configured folder).
**Response (200 OK)**:
```json
{
  "success": true,
  "stats": {
    "image_folder": "D:\\Ảnh\\Ảnh đã tải",
    "total_images": 1200,
    "used_count": 45,
    "active_queued_count": 8,
    "remaining_count": 1155,
    "unassigned_remaining_count": 1147,
    "cycle_count": 1,
    "is_exhausted": false
  }
}
```

### `POST /api/reset-image-bookmarks`
Request JSON: optional `{ "image_folder": "..." }`.
Resets bookmark history for the target folder and (if queue has `image_exhausted` or pending items needing fresh images) allows rescanning cleanly.
**Response (200 OK)**:
```json
{
  "success": true,
  "message": "Đã đặt lại lịch sử chọn ảnh! Bắt đầu vòng lặp mới với toàn bộ 1200 ảnh.",
  "stats": {
    "total_images": 1200,
    "used_count": 0,
    "remaining_count": 1200,
    "cycle_count": 2,
    "is_exhausted": false
  }
}
```

### Updated Behavior on Existing Endpoints
- `POST /api/load-folders`:
  - Returns `bookmark_stats` and `exhausted_warning` in response.
  - If `remaining_count == 0`, returns `400` with `exhausted: true`, `stats`, and prompt to reset or add images.
  - If `0 < remaining_count < len(videos)`, assigns distinct unused images to first `remaining_count` items, marks overflow items `image_exhausted: true` / `status: 'Chờ ảnh mới'`, and sets `exhausted_warning: true`.
- `POST /api/refresh-queue`:
  - Assigns distinct unused images to newly discovered videos and returns updated `bookmark_stats` and `exhausted_warning`.
- `GET /api/random-image` and `POST /api/random-images-batch`:
  - Strictly excludes bookmarked images AND active queue images (excluding caller's `exclude` + active queue). Returns `400` with `exhausted: true` if pool exhausted.
- `POST /api/toggle-multi-image`, `POST /api/update-multi-count`, `POST /api/reroll-multi-images`:
  - Strictly checks unused pool excluding bookmarked + other active queue items; returns `400` with `exhausted: true` if insufficient unused images remain.
- `POST /api/render-single`:
  - Refuses render (`400`, `exhausted: true`) if `target_item` lacks a valid image (`image_exhausted` or missing `image_path`).
  - Upon `result.success`, includes updated `bookmark_stats` in JSON response so UI updates counters live.
