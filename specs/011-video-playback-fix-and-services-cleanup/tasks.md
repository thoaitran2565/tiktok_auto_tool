# Tasks: Web Video Playback Fix & Services Folder Consolidation

**Input**: Design documents from `/specs/011-video-playback-fix-and-services-cleanup/`  
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/playback-and-layout-contract.md`, `quickstart.md`  
**Organization**: Tasks are grouped by foundational path consolidation and user stories to enable clean implementation and independent testing.

## Format: `- [ ] [ID] [P?] [Story?] Description with file path`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (`[US1]`, `[US2]`)
- Include exact file paths in descriptions

---

## Phase 1: Setup & File Relocation (User Story 2 - Consolidate into `services/`, Priority: P1)

**Purpose**: Relocate `extract_lyrics.py`, `config.json`, and `videos_db.json` cleanly into `services/` and update all package imports and file path constants so zero duplicate files remain in root.

**Independent Test**: Confirm `services/extract_lyrics.py`, `services/config.json`, and `services/videos_db.json` exist, root copies are removed, and `ConfigService`, `RenderPipeline`, `app.py`, and `scratch/` scripts import and read from `services/` without errors.

- [X] T001 [US2] Move `extract_lyrics.py`, `config.json`, and `videos_db.json` from repository root into `services/extract_lyrics.py`, `services/config.json`, and `services/videos_db.json` (removing root copies)
- [X] T002 [P] [US2] Update `CONFIG_FILE` in `services/config_service.py` to resolve `os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')`
- [X] T003 [P] [US2] Update `VIDEOS_DB_FILE` in `services/render_pipeline.py` to resolve `os.path.join(os.path.dirname(os.path.abspath(__file__)), 'videos_db.json')` and update import to `from services.extract_lyrics import extract_raw_lyrics, refine_lyrics_hybrid, get_first_line`
- [X] T004 [P] [US2] Update imports in `app.py` (`from services.extract_lyrics import ...`) and existing scripts in `scratch/` (`test_lyrics_quality_and_outputs.py`, `test_no_lyrics_fallback.py`, `validate_optimization.py`)

**Checkpoint**: User Story 2 operational. Repository root is consolidated and all backend modules resolve canonical files inside `services/`.

---

## Phase 2: User Story 1 - Reliable Video Playback & Download After Directory Restructuring (Priority: P1) 🎯 MVP

**Goal**: Eliminate 404 playback errors on relocated/legacy videos across `outputs/` subdirectories and fix inline JavaScript/URL quoting errors when filenames contain apostrophes, spaces, `#`, `?`, or Vietnamese characters.

**Independent Test**: Open `/` and `/manage`, trigger playback and download for videos in `outputs/standard/`, `outputs/substandard/`, `outputs/no-lyrics/`, archive folders (`outputs/ouput-old/`, `outputs/kho/...`), and filenames containing `'`, `#`, `?`. Verify all playback and download routes return HTTP `200`/`206` and modal handlers execute without syntax errors.

- [X] T005 [US1] Implement `_resolve_output_relpath()` in `app.py` (with traversal protection and `outputs/temp/` exclusion) and integrate it into `/outputs/<path:filename>`, `/outputs-no-lyrics/<path:filename>`, `/download/<path:filename>`, `/download/no-lyrics/<path:filename>`, `/api/render-single`, and `/api/get-videos-db` using `urllib.parse.quote` URL segment encoding
- [X] T006 [P] [US1] Refactor video result playback & download buttons in `templates/index.html` to invoke ID-based `openResultVideo(itemId)` and build percent-encoded URLs safely instead of raw string interpolation in `onclick` attributes
- [X] T007 [P] [US1] Refactor video playback & download buttons in `templates/manage.html` to invoke ID-based `playVideoById(vidId)` using server-resolved `vid.play_url` / encoded segment paths safely instead of raw filename interpolation in `onclick`

**Checkpoint**: User Story 1 operational. Every rendered and archived video plays and downloads cleanly across both `/` and `/manage`.

---

## Phase 3: Polish & Cross-Cutting Verification

**Purpose**: Compile checks, regression run of prior suites, and new E2E test verifying relocated `services/` paths and subdirectory/special-character playback.

- [X] T008 [P] Verify Python syntax integrity across `app.py`, `services/extract_lyrics.py`, `services/config_service.py`, `services/render_pipeline.py`, and `services/queue_service.py` via `python -m py_compile`
- [X] T009 Write and execute `scratch/test_playback_and_services_cleanup.py` validating Scenarios 1 & 2 from `specs/011-video-playback-fix-and-services-cleanup/quickstart.md`, and re-run `scratch/test_lyrics_quality_and_outputs.py` for regression safety

---

## Dependencies & Execution Order

- **Phase 1 (`T001`–`T004`)**: Execute `T001` file move first, then `T002`, `T003`, `T004` in parallel.
- **Phase 2 (`T005`–`T007`)**: `T005` (`app.py`) and frontend tasks `T006` (`templates/index.html`) + `T007` (`templates/manage.html`) follow the API contract and can proceed in parallel once Phase 1 updates `app.py` imports.
- **Phase 3 (`T008`–`T009`)**: Runs after all edits complete.
