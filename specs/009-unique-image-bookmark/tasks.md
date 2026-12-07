# Tasks: Unique Non-Repeating Image Selection with Persistent Bookmark

**Input**: Design documents from `/specs/009-unique-image-bookmark/`  
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/bookmark-api-contract.md`, `quickstart.md`  
**Organization**: Tasks are grouped by foundational infrastructure and user stories to enable independent implementation and testing.

## Format: `- [ ] [ID] [P?] [Story?] Description with file path`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (`[US1]`, `[US2]`, `[US3]`)
- Clear action and exact file path in every description

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Ensure target bookmark storage directory and `.gitignore` alignment.

- [X] T001 Verify `data/` directory initialization and ensure `data/image_bookmarks.json` persistence path is configured safely in `services/image_bookmark_service.py` (never touching production folders during tests)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Implement core persistent bookmark store (`ImageBookmarkService`) and fast full-directory image scanner (`ScannerService`).

**⚠️ CRITICAL**: Must complete before user story work begins because all queue selection, rendering persistence, and API endpoints depend on `ImageBookmarkService` and `ScannerService.scan_all_images()`.

- [X] T002 Implement `ImageBookmarkService` in `services/image_bookmark_service.py` with normalized folder keys (`os.path.normcase(os.path.abspath(...))`), `RLock` thread safety, atomic JSON persistence (`.tmp` + `os.replace`) to `data/image_bookmarks.json`, corrupted JSON recovery, `get_used_images()`, `mark_used()`, `reset_folder()`, and `get_stats()` (`total_images`, `used_count`, `active_queued_count`, `remaining_count`, `unassigned_remaining_count`, `cycle_count`, `is_exhausted`)
- [X] T003 Implement `ScannerService.scan_all_images()` using `os.scandir` and strict non-repeating selection helpers in `services/scanner_service.py` that filter `all_images` by excluding both `ImageBookmarkService.get_used_images(img_folder)` and active queue `exclude` filenames (returning `None` / empty without falling back to used images)

**Checkpoint**: Bookmark persistence and full-directory unused-pool randomization ready for service & UI integration.

---

## Phase 3: User Story 1 - Guaranteed Non-Repeating Random Image Selection Across Renders (Priority: P1) 🎯 MVP

**Goal**: Eliminate the 60-image cap and prevent duplicate image selection across the entire active queue, single-image random picker, and multi-image slideshow batching.

**Independent Test**: Load a folder with 5 distinct images and queue 5 videos (or toggle multi-image / reroll). Verify every assigned image is picked uniformly from unused files with 0 duplicates across all items.

### Implementation for User Story 1

- [X] T004 [US1] Update `QueueService.init_queue_from_folders()` and `QueueService.refresh_queue_state()` in `services/queue_service.py` to sample uniformly from all unused images (removing the 60-image pool cap while keeping UI preview carousel capped at 60 unused samples) and mutually exclude images assigned to other active queue items
- [X] T005 [US1] Update `QueueService.toggle_multi_image()`, `update_multi_image_count()`, and `reroll_multi_images()` in `services/queue_service.py` to sample strictly from unused images (excluding bookmarked + other queued items' images) and refuse selection if `len(unused_pool) < requested_count`
- [X] T006 [US1] Update `/api/random-image` and `/api/random-images-batch` endpoints in `app.py` to exclude active queue items alongside bookmark history and return HTTP `400` (`exhausted: true`) when no unused images remain

**Checkpoint**: User Story 1 operational. Every image assignment in single and multi-image flows draws randomly from the full unused pool without duplicates.

---

## Phase 4: User Story 2 - Persistent Bookmark History File Management (Priority: P1)

**Goal**: Persist used images into `data/image_bookmarks.json` ONLY upon confirmed render completion so history survives restarts without wasting unrendered images.

**Independent Test**: Render a single-image or multi-image video, verify `data/image_bookmarks.json` records the rendered filename(s), restart/reload service, and verify those images are excluded on next scan/render; verify failed/cancelled renders do NOT record images.

### Implementation for User Story 2

- [X] T007 [US2] Update `RenderPipeline.render()` Stage 6 (Finalization & Cleanup) in `services/render_pipeline.py` to invoke `ImageBookmarkService.mark_used()` with the background `image_path` (or all `image_paths` in multi-image mode) strictly after confirming the exported `.mp4` exists and is non-empty
- [X] T008 [US2] Update `POST /api/render-single` in `app.py` to validate that `target_item` is not `image_exhausted` before starting render and to return updated `bookmark_stats` on completion

**Checkpoint**: User Story 2 operational. Rendered images persist permanently in `data/image_bookmarks.json` across restarts.

---

## Phase 5: User Story 3 - Pool Exhaustion Handling & Bookmark Lifecycle Visibility (Priority: P2)

**Goal**: Handle pool exhaustion cleanly (pause and warn instead of silently repeating) and display live `Đã dùng / Tổng ảnh` stats plus a **"Reset lịch sử ảnh"** button on the main setup UI.

**Independent Test**: Exhaust all images in a dummy folder, verify the app pauses/warns with exhaustion status, click **"Reset lịch sử ảnh"**, and verify `used_count` resets to `0`, `cycle_count` increments, and rendering can resume cleanly.

### Implementation for User Story 3

- [X] T009 [US3] Implement `GET /api/image-bookmark-stats` and `POST /api/reset-image-bookmarks` endpoints and exhaustion response payloads in `app.py` per `contracts/bookmark-api-contract.md`
- [X] T010 [US3] Update `QueueService.init_queue_from_folders()` and `QueueService.refresh_queue_state()` in `services/queue_service.py` to attach `bookmark_stats`, mark overflow items (`image_exhausted: true`, `status: 'Chờ ảnh mới'`) when `0 < remaining < needed`, and return structured `exhausted: true` warnings when `remaining == 0`
- [X] T011 [US3] Add live bookmark counter badge (`Đã dùng: X / Y ảnh • Còn lại: Z`), exhaustion alert banner, and **"Reset lịch sử ảnh"** button with live refresh handlers in `templates/index.html`

**Checkpoint**: User Story 3 operational. Full visibility, exhaustion safety guards, and 1-click cycle reset work end-to-end in the UI.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Compilation verification and automated E2E quickstart validation on isolated dummy assets.

- [X] T012 [P] Verify Python syntax across `services/image_bookmark_service.py`, `services/scanner_service.py`, `services/queue_service.py`, `services/render_pipeline.py`, and `app.py` via `python -m py_compile`
- [X] T013 Write and run isolated E2E verification script `scratch/test_image_bookmark.py` validating Scenarios 1–4 from `specs/009-unique-image-bookmark/quickstart.md` (zero duplicates across cycle + restart, render-only bookmark write, slideshow strict exhaustion, stats + reset APIs)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: Starts immediately
- **Foundational (Phase 2)**: Depends on Setup (`T001`) - BLOCKS all user stories
- **User Story 1 (Phase 3 - P1)**: Depends on Phase 2 (`T002`, `T003`)
- **User Story 2 (Phase 4 - P1)**: Depends on Phase 2 (`T002`) - integrates into `render_pipeline.py` & `app.py`
- **User Story 3 (Phase 5 - P2)**: Depends on Phase 3 & Phase 4
- **Polish (Phase 6)**: Runs after all user stories complete

### Parallel Opportunities

- `T004`/`T005` (`queue_service.py`) and `T007` (`render_pipeline.py`) touch independent files once Phase 2 is complete
- `T011` (`templates/index.html`) can be built alongside `T009` (`app.py`) once contracts are finalized
- `T012` runs in parallel before/alongside `T013`

---

## Implementation Strategy

### MVP First (User Story 1 & 2)
1. Complete Phase 1 (`T001`) and Phase 2 (`T002`, `T003`: `ImageBookmarkService` + `ScannerService`).
2. Complete Phase 3 (`T004`–`T006`: non-repeating full-directory sampling).
3. Complete Phase 4 (`T007`, `T008`: render-completion bookmark persistence).
4. **Validate**: Run isolated test proving N renders select N distinct images with zero duplicates across restart.

### Incremental Delivery
1. Add User Story 3 (`T009`–`T011`: exhaustion pause/warning UI, counter badge, Reset button).
2. Run complete quickstart validation script (`T012`, `T013`).
