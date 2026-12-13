# Tasks: Batch Controls, Test Hub, Slideshow Lyrics Fix & Playback Reliability

**Input**: Design documents from `/specs/012-batch-controls-slideshow-playback/`  
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/batch-controls-and-fixes-contract.md`, `quickstart.md`  
**Organization**: Tasks are grouped by user story in priority order (`P1` -> `P2` -> `P3`) so each increment is independently implementable and testable.

## Format: `- [ ] [ID] [P?] [Story?] Description with file path`

- **[P]**: Can execute in parallel (different files, no dependency on incomplete tasks in the same phase)
- **[Story]**: User story mapping (`[US1]`–`[US6]`)
- All descriptions include exact target file paths

---

## Phase 1: Foundational Configuration Prerequisite

**Purpose**: Extend persisted configuration settings with `multi_image_default` before implementing batch multi-image allocation and UI synchronization.

- [X] T001 Extend `ConfigService` in `services/config_service.py` to load, validate, and persist boolean `multi_image_default` (default `false`, boolean coercion via `bool(data.get('multi_image_default', False))`) in `services/config.json`, adding `get_multi_image_default()` and `set_multi_image_default(enabled)`
- [X] T002 Update `GET /api/config` in `app.py` to return `'multi_image_default'` and add `POST /api/set-multi-image-default` persisting the boolean setting via `ConfigService`

**Checkpoint**: Configuration persistence layer supports saving and loading `multi_image_default` across restarts.

---

## Phase 2: User Story 1 - Reliable Video Playback Across All Rendered & Archived Videos (Priority: P1) 🎯 MVP

**Goal**: Eliminate intermittent video playback failures ("xem video cái được cái không") by optimizing MP4 streaming layout, Unicode path resolution, range-capable serving, queue URL hydration, and frontend `<video>` state reset + diagnostics.

**Independent Test**: Open `/` and `/manage`, trigger playback across single-image, multi-image, Unicode-named, and relocated subfolder videos sequentially without page reload, plus verify a deleted-file entry displays a clear error message.

- [X] T003 [P] [US1] Add `'-movflags', '+faststart'` and standardized AAC audio flags (`-ar 44100`) to all primary hardware and fallback `libx264` commands in `FFmpegEncoderService.render_static_video()` and `FFmpegEncoderService.render_slideshow_video()` inside `services/ffmpeg_encoder.py`
- [X] T004 [P] [US1] Upgrade `_resolve_output_relpath()` and output/DB routes (`/outputs/<path:filename>`, `/outputs-no-lyrics/<path:filename>`, `/download/<path:filename>`, `/download/no-lyrics/<path:filename>`, `/api/get-videos-db`) in `app.py` to normalize Unicode (`NFC`/`NFD`), reject 0-byte corrupt files, exclude `outputs/temp/`, serve `.mp4` with `conditional=True` and `mimetype='video/mp4'`, and add `'file_exists': bool` to DB entries
- [X] T005 [P] [US1] Hydrate `'video_url'` and `'download_url'` cleanly on completed items inside `QueueService.serialize_queue_for_client()` in `services/queue_service.py` so refreshed queues always retain valid encoded URLs
- [X] T006 [US1] Update modal video players in `templates/index.html` (`openMediaModal`, `closeMediaModal`) and `templates/manage.html` (`playVideo`, `closeModal`, `renderTable`) to reset prior `<video>` state (`pause()`, `removeAttribute('src')`, `load()`), handle `.play()` rejections safely, display missing-file badges (`file_exists === false`), and render actionable Vietnamese error diagnostics on `error` events

**Checkpoint**: User Story 1 functional. Valid videos stream/seek reliably on every consecutive open, and missing files show explicit diagnostics.

---

## Phase 3: User Story 2 - Fixed Overlay Lyrics During Multi-Image Slideshow Transitions (Priority: P1)

**Goal**: Keep lyrics and corner brand logo completely stationary during multi-image slideshows so only background photos slide horizontally.

**Independent Test**: Render a 3-image slideshow with lyrics and logo, inspect video frames before and during slide transitions, and confirm lyrics/logo pixels remain at fixed `(x, y)` coordinates while background regions slide left.

- [X] T007 [P] [US2] Refactor `_generate_visual_assets()`, `pre_fetch_item()`, `_cleanup_prefetch_files()`, and `render()` in `services/render_pipeline.py` so multi-image mode produces background-only dimmed `temp_slide_*.png` frames (`fit_image_vertical`) plus one transparent `1080x1920` RGBA `temp_overlay_*.png` containing corner logo `(target_width - 250 - 100, 260)` and centered lyrics canvas, ensuring all temp files are tracked inside `outputs/temp/` and cleaned up reliably
- [X] T008 [P] [US2] Update `FFmpegEncoderService.render_slideshow_video()` in `services/ffmpeg_encoder.py` to accept optional `overlay_path: Optional[str] = None` and apply `[bg][ov]overlay=0:0:shortest=1[final_v]` statically on top of the completed `xfade=transition=slideleft` stream across both primary encoder and `libx264` fallback paths

**Checkpoint**: User Story 2 functional. Multi-image slideshows animate only background images while lyrics and logo stay locked in position.

---

## Phase 4: User Story 3 - Batch Multi-Image Toggle With Loading Feedback, Persistent Settings & No Duplicate Images (Priority: P1)

**Goal**: Provide a master `"Bật nhiều ảnh hàng loạt"` toggle that enables/disables multi-image mode across all unlocked queue items with loading feedback, zero duplicate images against bookmark history/queue, persistent preference across restarts, and full preservation of per-item overrides.

**Independent Test**: Load a queue, toggle `"Bật nhiều ảnh hàng loạt"` ON (observing loading state and unique image assignments), toggle one item individually OFF to verify override, rescan/reopen to verify saved setting auto-applies, and confirm graceful handling if unused image inventory runs out mid-batch.

- [X] T009 [US3] Implement `QueueService.toggle_all_multi_image(enabled)` in `services/queue_service.py` (skipping `is_locked == True` or `status in ('Hoàn thành', 'Đang render')`, resetting unlocked pool reservations so unique batches draw cleanly from unused images without overlapping `ImageBookmarkService` history or other queued items, handling mid-batch exhaustion gracefully, and saving `multi_image_default`) and auto-apply `ConfigService.get_multi_image_default()` inside `scan_folders()` and `refresh_queue_state()`
- [X] T010 [US3] Add `POST /api/toggle-multi-image-all` and include `'multi_image_default'` in `/api/scan-folders` and `/api/refresh-queue` JSON responses in `app.py`
- [X] T011 [US3] Add the global `"Bật nhiều ảnh hàng loạt"` control (with loading spinner/status indicator while assigning batches across many videos and persisted state restoration on load/scan) in `templates/index.html`, keeping per-row multi-image toggles and modal image controls independently operable

**Checkpoint**: User Story 3 functional. Batch multi-image control updates unlocked queues safely with zero duplicates and persists settings across sessions.

---

## Phase 5: User Story 4 - Completion Notification When Batch Rendering Finishes (Priority: P2)

**Goal**: Notify the user clearly when all renderable videos in a batch finish naturally without falsely triggering on manual pause.

**Independent Test**: Run a batch of 2+ videos to completion and verify summary toast + chime + permitted desktop notification fire; pause mid-batch and confirm completion notification does not fire.

- [X] T012 [US4] Update `startBatchRender()` and `stopBatchRender()` in `templates/index.html` to track manual interruption vs natural completion and completed/failed counts, displaying a non-blocking completion summary banner/toast (with `/manage` quick link), synthesized Web Audio completion tone, and guarded browser `Notification` API alert strictly upon natural completion with zero `'Chờ render'` items left

**Checkpoint**: User Story 4 functional. Natural batch completions notify the user immediately while manual pauses stay quiet.

---

## Phase 6: User Story 5 - Capitalization-Aware Code Lyric Line Formatting (Priority: P2)

**Goal**: Teach `format_lyrics_by_code()` to recognize capitalized phrase-starting words as line-break cues alongside punctuation and balanced line-length wrapping.

**Independent Test**: Run `format_lyrics_by_code()` on unpunctuated capitalized lyric phrases, all-caps shouting lines, and multi-word proper nouns and confirm clean line breaks without 1-word orphans or over-splitting all-caps segments.

- [X] T013 [P] [US5] Implement `_split_by_capital_starters(clause: str)` and integrate it into `format_lyrics_by_code()` inside `services/extract_lyrics.py`, treating unpunctuated capitalized starter words as line boundaries while guarding all-caps text (`>= 60%` uppercase tokens), consecutive Title-Case proper names, and single-word orphans

**Checkpoint**: User Story 5 functional. Code lyric formatter wraps unpunctuated STT phrases accurately by capitalization cues.

---

## Phase 7: User Story 6 - Extensible Test Hub Navigation Page (Priority: P3)

**Goal**: Rename `"Test Lyrics"` nav links to `"Test"`, introduce `/test` as an extensible Test Hub page, and mount the Lyrics Testing tool at `/test/lyrics`.

**Independent Test**: Click `"Test"` on `/` and `/manage`, verify `/test` Test Hub loads with the `"Test Lyrics"` module card, launch `/test/lyrics`, and verify video scan + lyrics test runs properly.

- [X] T014 [P] [US6] Create `templates/test_hub.html` styled consistently with the app dark UI, featuring a `"Test Lyrics"` card linking to `/test/lyrics` and an extensible modular grid container prepared for future test tools
- [X] T015 [US6] Update Flask page routes in `app.py` so `GET /test` renders `templates/test_hub.html` and `GET /test/lyrics` renders `templates/test.html`, leaving `/api/test-scan-videos` and `/api/test-lyrics` backward-compatible
- [X] T016 [US6] Rename header navigation links from `"Test Lyrics"` to `"Test"` (`href="/test"`) in `templates/index.html` and `templates/manage.html`, and add a navigation link back to `/test` (`Test Hub`) in `templates/test.html`

**Checkpoint**: User Story 6 functional. Unified `"Test"` hub navigation cleanly connects `/` and `/manage` -> `/test` -> `/test/lyrics`.

---

## Phase 8: Polish & Cross-Cutting Verification

**Purpose**: Compile-check all modified modules, execute isolated end-to-end verification across all 4 quickstart scenarios, and keep workspace clean.

- [X] T017 Verify Python syntax compilation across `app.py`, `services/config_service.py`, `services/extract_lyrics.py`, `services/ffmpeg_encoder.py`, `services/queue_service.py`, and `services/render_pipeline.py` via `python -m py_compile`
- [X] T018 Write and run `scratch/test_feature_012_suite.py` validating all scenarios from `specs/012-batch-controls-slideshow-playback/quickstart.md` (slideshow stationary overlay coordinates + `-movflags +faststart` HTTP range serving, batch multi-image toggle/persistence/no-duplicates, capitalization lyric splitting edge cases, and `/test` Hub + `/test/lyrics` + `file_exists` responses), and re-run `scratch/test_playback_and_services_cleanup.py` for regression confirmation

---

## Dependencies & Execution Order

- **Phase 1 (`T001`–`T002`)**: Must finish first so `ConfigService.get_multi_image_default()` is available before US3.
- **US1 (`T003`–`T006`)**: Independent; backend subtasks `T003`, `T004`, `T005` run in parallel before frontend modal updates `T006`.
- **US2 (`T007`–`T008`)**: Independent of US1 except touching `services/ffmpeg_encoder.py` (`T003` before `T008` avoids merge collisions in the same file).
- **US3 (`T009`–`T011`)**: Depends on Phase 1 (`T001`–`T002`); sequential across `services/queue_service.py` -> `app.py` -> `templates/index.html`.
- **US4 (`T012`)**: Shares `templates/index.html`, runs after `T006` & `T011`.
- **US5 (`T013`)**: Completely independent in `services/extract_lyrics.py` and can run in parallel with Phases 2–5.
- **US6 (`T014`–`T016`)**: `T014` can run anytime in parallel; `T015` runs on `app.py`; `T016` runs on `templates/index.html`, `manage.html`, `test.html` after earlier template edits.
- **Phase 8 (`T017`–`T018`)**: Runs after all implementation tasks complete.

## Implementation Strategy

- **MVP Increment**: Complete Phase 1 + US1 + US2 + US3 (all `P1` items fixing core playback, slideshow lyrics stability, and batch multi-image workflow).
- **Incremental Delivery**: Follow with `P2` improvements (US4 completion notification, US5 capitalization formatting), then `P3` navigation hub (US6) and full isolated E2E verification (`T017`–`T018`).
