# Feature Specification: Web Video Playback Fix & Services Folder Consolidation

**Feature Branch**: `011-video-playback-fix-and-services-cleanup`

**Created**: 2026-12-12

**Status**: Draft

**Input**: User description: "1. Vị trí video đã thay đổi nên khi bấm nút xem video kết quả trên web đã bị lỗi, hãy kiểm tra và khắc phục
2. di chuyển file extract_lyrics.py và config.json và videos_db.json vào trong services"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Reliable Video Playback & Download After Directory Restructuring (Priority: P1) 🎯 MVP

When a user clicks **"Xem video"** on the main rendering queue (`/`) or **"Xem"** / **"Tải"** on the video management page (`/manage`), the video plays smoothly in the modal lightbox regardless of which subfolder inside `outputs/` currently holds the video (`outputs/standard/`, `outputs/substandard/`, `outputs/no-lyrics/`, legacy `outputs/`, `outputs/ouput-old/`, `outputs/kho/...`, or moved files). Filenames containing special characters (spaces, Vietnamese diacritics, quotes, `#`, `?`, `&`) are safely URL-encoded and passed via safe ID-based modal handlers so playback never fails with 404 errors or inline JavaScript syntax errors.

**Why this priority**: Directly fixes the broken "Xem video" web playback workflow caused by moving output videos into quality subdirectories and special characters in lyric-based filenames.

**Independent Test**: Open `/` and `/manage`, trigger playback and download for (a) newly rendered videos in `outputs/standard/` and `outputs/no-lyrics/`, (b) legacy entries in `videos_db.json` whose physical files reside in another `outputs/` subfolder (e.g., `outputs/ouput-old/` or `outputs/kho/...`), and (c) filenames containing apostrophes or `#`/`?`. Verify 100% return HTTP `200 OK` (or `206 Partial Content` on seek) and play cleanly in browser `<video>`.

**Acceptance Scenarios**:

1. **Given** a video recorded in `videos_db.json` or rendered into `outputs/standard/`, `outputs/substandard/`, or `outputs/no-lyrics/`, **When** the user clicks "Xem video" on `/` or "Xem" on `/manage`, **Then** the modal opens with a properly URL-encoded source path and plays the video without console errors or 404 failures.
2. **Given** an older database record whose `output_folder` points to root `outputs/` or `outputs-no-lyrics/`, **When** the physical video file has been relocated into a subdirectory inside `outputs/`, **Then** the backend path resolver locates the file across `outputs/` subdirectories (excluding `outputs/temp/`) and serves it successfully for both playback and download.
3. **Given** a rendered video filename containing apostrophes (`'`), `#`, `?`, or Unicode Vietnamese characters, **When** rendered in the UI table and clicked, **Then** the UI looks up the video record safely by ID and URL-encodes the path without breaking JavaScript event handlers.

---

### User Story 2 - Consolidate `extract_lyrics.py`, `config.json`, and `videos_db.json` Inside `services/` (Priority: P1)

All core backend logic and application state files (`extract_lyrics.py`, `config.json`, and `videos_db.json`) are cleanly moved from the repository root into the `services/` directory (`services/extract_lyrics.py`, `services/config.json`, `services/videos_db.json`). Every import, configuration path reader/writer, database reader/writer, and test script references the new `services/` locations seamlessly, with zero duplicate stale copies remaining in the root folder.

**Why this priority**: Keeps the project root directory clean and well-organized by centralizing service modules and runtime JSON stores together under `services/`, eliminating split-brain config or database files.

**Independent Test**: Verify `extract_lyrics.py`, `config.json`, and `videos_db.json` exist inside `services/` and no longer exist in the repository root. Start the application and execute queue scan, render, bookmark, and `/test` lyrics inspection flows; confirm `services/config.json` and `services/videos_db.json` are read and updated accurately with zero import or FileNotFound errors.

**Acceptance Scenarios**:

1. **Given** `extract_lyrics.py` is moved to `services/extract_lyrics.py`, **When** `app.py`, `services/render_pipeline.py`, or any utility script imports lyric functions, **Then** imports resolve cleanly via `services.extract_lyrics` without errors.
2. **Given** `config.json` and `videos_db.json` are moved to `services/config.json` and `services/videos_db.json`, **When** `ConfigService` saves/loads folder settings or `RenderPipeline` / `app.py` reads/writes video records, **Then** all mutations persist strictly to `services/config.json` and `services/videos_db.json` regardless of working directory.
3. **Given** existing test scripts in `scratch/` reference `extract_lyrics`, **When** updated to use `services.extract_lyrics`, **Then** all verification suites continue passing without leftover root files.

---

### Edge Cases

- **Subdirectory filename collision during fallback lookup**: When searching `outputs/` subdirectories for a moved legacy file, exact relative path match MUST take top priority before falling back to subfolder search, and `outputs/temp/` MUST always be excluded from playback resolution.
- **Path traversal prevention**: Video resolution and serving endpoints MUST reject any path escaping `outputs/` or `outputs-no-lyrics/` (`..` traversal attempts).
- **Special characters in HTML `onclick` handlers**: Lyric-derived filenames often contain `'`, `"`, `%`, `?`, `#`, `&`, or trailing dots. UI handlers must pass item IDs rather than raw unescaped strings inside inline `onclick` attributes and apply `encodeURIComponent` cleanly on URLs.
- **Working directory independence for `services/config.json` & `services/videos_db.json`**: Resolving file paths relative to `services/` (`os.path.dirname(os.path.abspath(__file__))`) ensures scripts invoked from any CWD read the single canonical `services/config.json` and `services/videos_db.json`.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Backend serving and download routes (`/outputs/<path:filename>`, `/outputs-no-lyrics/<path:filename>`, `/download/<path:filename>`, `/download/no-lyrics/<path:filename>`) MUST resolve both exact paths inside `outputs/` and relocated files across `outputs/` subdirectories (including `standard/`, `substandard/`, `no-lyrics/`, `ouput-old/`, `kho/`, excluding `outputs/temp/`) while guarding against path traversal.
- **FR-002**: Backend render and video listing APIs (`/api/render-single`, `/api/get-videos-db`) MUST return properly URL-encoded playback and download URLs (using `urllib.parse.quote` per path segment) and refresh `resolved_folder` when an entry's physical location resides in a different `outputs/` subfolder.
- **FR-003**: Frontend video tables and modals in `templates/index.html` and `templates/manage.html` MUST look up item/video records safely by ID (`openResultVideo(itemId)`, `playVideoById(vidId)`) and URL-encode filename segments via `encodeURIComponent()`, eliminating broken clicks on quotes, spaces, `#`, `?`, or relocated paths.
- **FR-004**: System MUST move `extract_lyrics.py` to `services/extract_lyrics.py`, removing the root copy and updating all imports across `app.py`, `services/render_pipeline.py`, and test scripts in `scratch/`.
- **FR-005**: System MUST move `config.json` to `services/config.json` and update `ConfigService` (`services/config_service.py`) to resolve `CONFIG_FILE` directly inside `services/`, removing the root `config.json` copy.
- **FR-006**: System MUST move `videos_db.json` to `services/videos_db.json` and update `VIDEOS_DB_FILE` (`services/render_pipeline.py`) to resolve directly inside `services/`, removing the root `videos_db.json` copy.

### Key Entities

- **ResolvedMediaPath**: Normalized relative directory and URL-safe resource path locating an exported MP4 across `outputs/` subdirectories while excluding `outputs/temp/`.
- **ServiceModuleLayout**: Consolidated structure placing `extract_lyrics.py`, `config.json`, and `videos_db.json` inside `services/` as the single canonical location.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of "Xem video" / "Xem" playback actions across both newly rendered videos (`outputs/standard/`, `outputs/substandard/`, `outputs/no-lyrics/`) and relocated/legacy `videos_db.json` entries return HTTP `200`/`206` and play cleanly without 404 or JS syntax errors.
- **SC-002**: 0% errors when playing or downloading videos whose filenames contain apostrophes, spaces, `#`, `?`, `&`, or Vietnamese Unicode characters.
- **SC-003**: `services/extract_lyrics.py`, `services/config.json`, and `services/videos_db.json` serve as the sole active copies in the project (0 duplicate files in repo root), and all existing + new automated verification checks pass 100%.

## Assumptions

- Removing the original root copies of `extract_lyrics.py`, `config.json`, and `videos_db.json` cleanly via `git`/file move is desired so there is only one source of truth inside `services/`.
- All video exports continue residing under `outputs/` subdirectories per Feature 010 (`outputs/standard/`, `outputs/substandard/`, `outputs/no-lyrics/`, plus existing archive subfolders `outputs/kho/`, `outputs/ouput-old/`).
