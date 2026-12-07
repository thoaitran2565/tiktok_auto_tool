# Quickstart Validation Guide: Unique Non-Repeating Image Selection with Persistent Bookmark

**Feature**: `009-unique-image-bookmark`  
**Date**: 2026-12-07  

---

## 1. Prerequisites

- Python 3.8+ with Flask, MoviePy, Pillow installed.
- Isolated dummy test directory containing N distinct dummy images (e.g., `scratch/test_bookmark_imgs/` with 5 PNG/JPG files) and dummy video clips so production libraries remain untouched (Constitution Development Workflow gate).

---

## 2. Validation Scenarios

### Scenario 1: Zero Duplicate Selection Across Full Folder Cycle & Restarts
1. Create 5 distinct dummy images (`img_1.jpg`..`img_5.jpg`) in an isolated test folder.
2. Call `ScannerService.get_random_image()` / `QueueService` selection repeatedly across 5 items/renders, recording bookmark after each successful render.
3. Reload `ImageBookmarkService` fresh from disk (simulating server restart).
4. **Verify**:
   - All 5 images are chosen across the 5 renders in random order, with **0 duplicates**.
   - Attempting a 6th automated selection fails cleanly with exhaustion notice (`None` / `exhausted: True`) rather than repeating any of `img_1..img_5`.
   - `data/image_bookmarks.json` (or isolated test store) contains all 5 filenames under the normalized folder path.

### Scenario 2: Render-Completion-Only Persistence & Active Queue Exclusion
1. Initialize a queue with 3 videos and 5 unused images.
2. **Verify**:
   - Each of the 3 queued videos gets a distinct random image (`len(set(assigned)) == 3`).
   - Before any video renders, `used_count` in the bookmark file remains `0`.
   - Trigger reroll or failed render: unused count on disk remains untouched; rerolled item receives one of the unused images without duplicating the other 2 queued items.
   - Complete render for Video 1: verify ONLY Video 1's image (or slideshow `image_list`) is persisted to the bookmark store.

### Scenario 3: Multi-Image Slideshow Strict Pool Exhaustion
1. With 4 unused images remaining, request a 10-image slideshow (`toggle_multi_image` or `reroll_multi_images` or `POST /api/random-images-batch` with `count=10`).
2. **Verify**:
   - Request is rejected cleanly with HTTP `400` (`exhausted: True`) and clear message indicating only 4 unused images remain, never silently padding with used images.

### Scenario 4: UI Bookmark Counter & Manual Reset Lifecycle
1. Open `http://127.0.0.1:5000/` and inspect setup toolbar / summary bar.
2. **Verify**:
   - Counter displays live `Đã dùng: X / Y ảnh (Còn lại: Z)`.
   - After rendering a video, counter increments automatically without page reload.
   - Clicking **"Reset lịch sử ảnh"** calls `POST /api/reset-image-bookmarks`, resets `used_count` back to `0`, increments `cycle_count`, and restores full pool availability (`Z = Y`).
