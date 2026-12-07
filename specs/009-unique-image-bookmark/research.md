# Phase 0 Research: Unique Non-Repeating Image Selection with Persistent Bookmark

**Feature**: `009-unique-image-bookmark`  
**Date**: 2026-12-07  
**Status**: Completed  

---

## Technical Decisions

### Decision 1: Dedicated Persistent Bookmark Domain Service (`ImageBookmarkService`)

- **Context**: Previously, `ScannerService.scan_sample_images(limit=60)` only scanned the first 60 images in a folder, and `random.choice()` / `random.sample()` had zero memory across items or sessions. On folders with thousands of images, most images were unreachable and the first 60 repeated constantly.
- **Decision**: Create `services/image_bookmark_service.py` implementing `ImageBookmarkService` backed by `data/image_bookmarks.json`:
  - Keys entries by normalized directory path: `os.path.normcase(os.path.abspath(img_folder.strip()))` for Windows case-insensitivity and slash normalization.
  - Stores per-folder record: `used_images` (ordered list/set of filenames), `cycle_count`, `last_updated`, `last_reset_at`.
  - Uses `threading.RLock()` and atomic writes (write to `.tmp` then `os.replace`) so concurrent prefetch/render threads never corrupt the bookmark file.
  - Recovers safely if `data/image_bookmarks.json` is corrupted or unreadable (reinitializing cleanly after logging a warning).
- **Rationale**: Conforms to Constitution Principle I (decoupled from Flask), Principle III (fail-safe persistence), and Principle V (thread-safe async compatibility).
- **Alternatives Considered**:
  - *Moving rendered images to another folder on disk*: Mutates user's source asset library unexpectedly and breaks relative/archive workflows.
  - *Storing history inside `videos_db.json`*: Ties image history to rendered video log cleanup (when user deletes old logs, duplicates would return). A dedicated `data/image_bookmarks.json` is cleanly isolated.

---

### Decision 2: Full-Directory Randomization Without 60-File Cap

- **Context**: `ScannerService.scan_sample_images(limit=60)` was introduced for UI thumbnail performance, but reusing it as the random pool capped variety at 60 images.
- **Decision**: Add `ScannerService.scan_all_images(img_folder)` using `os.scandir(img_folder)` (fast C-level directory iterator without `stat()` calls) to enumerate all valid image filenames efficiently in ~5–20ms even for 25,000+ files.
  - Compute the candidate pool by subtracting `bookmarked_images` (from `ImageBookmarkService`) and `active_queue_images` (currently assigned to queued items in `QueueService`).
  - Use `random.sample()` / `random.choice()` uniformly across the entire unused pool.
  - Keep `available_images` sent to the frontend UI carousel capped at 60 **unused** randomly sampled images so browser DOM rendering stays instantaneous.
- **Rationale**: Achieves 100% uniform reachability across every file in large folders while preserving <50ms queue initialization performance.
- **Alternatives Considered**:
  - *Returning all 25,000 filenames to the frontend JSON*: Would bloat HTTP payloads and freeze browser modal rendering.

---

### Decision 3: Render-Completion Bookmark Trigger + Active Queue De-duplication

- **Context**: User clarified that images should ONLY be permanently recorded into the bookmark file upon **successful video render completion**, while active queue items must also never share duplicate images in memory.
- **Decision**:
  - **During Queue Assignment & Editing (`QueueService` / `ScannerService`)**: Collect all filenames currently assigned to non-completed items in `QueueService` (`item['image_name']` and `item['image_list']`) as `active_exclude`. Exclude `bookmarked_set | active_exclude` when picking images for `init_queue_from_folders`, `refresh_queue_state`, `toggle_multi_image`, `update_multi_image_count`, `reroll_multi_images`, `/api/random-image`, and `/api/random-images-batch`.
  - **Upon Render Completion (`RenderPipeline.render` Stage 6)**: Immediately after verifying the rendered `.mp4` output exists and is non-empty, call `ImageBookmarkService.mark_used(img_folder, used_filenames)` (single background image, or all slide images in multi-image mode).
- **Rationale**: Prevents burning image history if the user closes the app, removes items, swaps images, or encounters a mid-render error, while guaranteeing zero overlap across active queue items.
- **Alternatives Considered**:
  - *Marking immediately upon queue scan*: Would permanently waste 100+ unused images if a user simply opens the app to preview a folder and closes without rendering.

---

### Decision 4: Strict Non-Repeating Exhaustion Policy & UI Controls

- **Context**: User clarified that when all images in the source directory are exhausted, the system MUST **pause and warn** rather than silently looping or picking duplicates, and MUST show live usage counters (`Đã dùng / Tổng ảnh`) plus a **"Reset lịch sử ảnh"** button on the main setup toolbar.
- **Decision**:
  - Zero silent fallback to already-bookmarked images anywhere in automated selection (`get_unused_random_image`, `get_unused_random_images_batch`).
  - Expose `GET /api/image-bookmark-stats` and `POST /api/reset-image-bookmarks`.
  - During `init_queue_from_folders` or `refresh_queue_state`:
    - If `remaining_count == 0`, return `exhausted: True` with clear message (`"Đã dùng hết toàn bộ X ảnh chưa từng chọn trong thư mục!"`) and UI offers immediate 1-click Reset.
    - If `0 < remaining_count < requested_videos`, assign unique unused images to as many videos as possible and mark overflow videos with `image_exhausted: True` (`status: 'Chờ ảnh mới'`), surfacing a prominent exhaustion warning banner on the UI and stopping batch render cleanly when an item lacks an image.
  - Display a compact badge (`Đã dùng: X / Y ảnh • Còn lại: Z`) and **"Reset lịch sử ảnh"** button inside `#setupSection` / `#setupSummaryBar` in `templates/index.html`.
- **Rationale**: Guarantees 100% adherence to the strict non-repetition constraint while giving the user effortless visibility and manual cycle reset control.
