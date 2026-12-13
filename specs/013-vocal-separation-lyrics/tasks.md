# Tasks: Pre-Transcription Vocal Separation Step

**Input**: Design documents from `/specs/013-vocal-separation-lyrics/`  
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/vocal-separation-contract.md`, `quickstart.md`  
**Organization**: Tasks are ordered by foundational prerequisites, prioritized user stories (`US1` -> `US2` -> `US3`), and verification.

## Format: `- [ ] [ID] [P?] [Story?] Description with file path`

- **[P]**: Can execute in parallel (different files, no dependency on incomplete tasks in the same phase)
- **[Story]**: User story mapping (`[US1]`–`[US3]`)
- All task descriptions include exact target file paths

---

## Phase 1: Foundational Separation Service & Stage Schema

**Purpose**: Create the decoupled vocal separation service and expand the 7-stage progress schema needed by both the render pipeline and UI.

- [X] T001 Create `VocalSeparationService` in `services/vocal_separation_service.py` implementing the offline tiered cascade (`demucs` if installed -> PyTorch STFT Mid/Side soft Wiener center mask + `110 Hz–7500 Hz` bandpass DSP for stereo -> FFmpeg bandpass/afftdn for mono -> fail-safe `original_fallback`), computing `rms_level` & `has_vocal_activity`, writing 16kHz mono `.wav` inside `outputs/temp/`, and returning `{"success", "vocal_audio_path", "backend", "fallback_used", "elapsed_s", "rms_level", "has_vocal_activity"}`
- [X] T002 [P] Update `DEFAULT_STAGES` and `STAGE_CEILINGS` in `services/progress_manager.py` to 7 ordered stages (`weight` sum = `100`) inserting `{"id": "vocal_separation", "label": "Tách giọng hát (Vocal)", "order": 2, "weight": 12}` with ceilings `8, 20, 45, 60, 70, 95, 100`

**Checkpoint**: `VocalSeparationService` standalone module and 7-stage progress tracking schema are ready.

---

## Phase 2: User Story 1 - Isolate Vocals Before Lyrics Extraction in Render Pipeline (Priority: P1) 🎯 MVP

**Goal**: Feed separated vocal audio into speech transcription across both synchronous rendering and background pre-fetching while preserving full original music+vocal audio in final exported videos.

**Independent Test**: Render a stereo mixed music clip through `RenderPipeline.render()` with `extract_raw_lyrics` inspected; verify transcription receives `temp_vocal_*.wav`, final FFmpeg muxing uses `temp_audio_*.mp3` (full mix), and `vocal_separation` runs in both `pre_fetch_item()` and `render()`.

- [X] T003 [US1] Update logging and parameter naming/docstrings in `services/extract_lyrics.py` (`extract_raw_lyrics`) and `services/transcription_service.py` (`TranscriptionService.transcribe`) so audio `.wav`/`.mp3` and video `.mp4` inputs are handled cleanly and descriptively
- [X] T004 [US1] Integrate Stage 2 `vocal_separation` into `RenderPipeline.pre_fetch_item()` and `RenderPipeline.render()` inside `services/render_pipeline.py`: isolate `temp_audio_path` -> `temp_vocal_{item_id}_{run_uid}.wav`, pass `vocal_audio_path` into `extract_raw_lyrics()`, preserve original `temp_audio_path` for Stage 6 encoding/MoviePy muxing, notify `vocal_separation` stage transitions, and record `stage_durations["vocal_separation"]` + pre-fetch artifact `'temp_vocal_path'`/`'vocal_backend'`

**Checkpoint**: User Story 1 operational. Production and pre-fetched renders isolate vocals prior to Whisper while keeping original soundtracks intact.

---

## Phase 3: User Story 2 - Consistent Vocal Separation in Lyrics Testing Tool & Pipeline Progress Visibility (Priority: P1)

**Goal**: Apply identical vocal separation in `/api/test-lyrics` and keep main queue UI + Test Lyrics UI timelines and indicators accurate with full automatic fallback on error.

**Independent Test**: Run `POST /api/test-lyrics` on a mixed audio clip, inspect `/` timeline 7-stage progression and `/test/lyrics` UI feedback, and verify automatic fallback returns original audio if separation raises an error.

- [X] T005 [P] [US2] Update `/api/test-lyrics` in `app.py` to create `outputs/temp/temp_test_vocal_*.wav` via `VocalSeparationService.separate_vocals(temp_audio_path, temp_vocal_path)` before calling `extract_raw_lyrics()`, return `'vocal_backend'`, `'vocal_separation_s'`, and `'vocal_fallback'` in JSON output, and clean up both temp audio and vocal files in `finally:`
- [X] T006 [P] [US2] Update `STAGE_DEFS`, `updatePrefetchUI()`, and `7/7` completion counter text in `templates/index.html` to include `{ id: "vocal_separation", label: "Tách giọng hát (Vocal)", ceiling: 20 }` aligned with `services/progress_manager.py`
- [X] T007 [P] [US2] Update live status messaging (`"Đang tách vocal, nhận diện Whisper & AI..."`) and display optional `vocal_backend` / separation duration badge inside result cards in `templates/test.html`

**Checkpoint**: User Story 2 operational. Main queue timeline and Test Lyrics UI display and utilize vocal separation uniformly.

---

## Phase 4: User Story 3 - Pure Instrumental Detection & Temp Artifact Hygiene (Priority: P2)

**Goal**: Ensure pure instrumental tracks avoid hallucinated lyrics (routing cleanly to `outputs/no-lyrics/` as `"Cuộc sống chill [timestamp]"`) and zero `temp_vocal_*` files leak outside/inside `outputs/temp/` after success, error, or cancellation.

**Independent Test**: Process a pure stereo instrumental fixture and simulated failure/cancelled pre-fetch runs; verify `outputs/temp/` contains zero residual `temp_vocal_*` or `temp_test_vocal_*` files and no partial corrupted files remain.

- [X] T008 [US3] Register `'temp_vocal_'` and `'temp_test_vocal_'` in `RenderPipeline._cleanup_stale_temp_files()`, add `temp_vocal_path` to `_cleanup_prefetch_files()`, finalization cleanup, and `except` cleanup in `services/render_pipeline.py`, and ensure partial `.wav` cleanup on error in `services/vocal_separation_service.py`

**Checkpoint**: User Story 3 operational. Instrumental gating and zero temp leaks verified.

---

## Phase 5: Polish & Cross-Cutting Verification

**Purpose**: Compile-check all updated Python modules and run full isolated E2E + regression suites.

- [X] T009 Verify Python syntax integrity across `app.py`, `services/vocal_separation_service.py`, `services/extract_lyrics.py`, `services/progress_manager.py`, `services/render_pipeline.py`, and `services/transcription_service.py` via `python -m py_compile`
- [X] T010 Create and run `scratch/test_vocal_separation_suite.py` verifying all 4 scenarios in `specs/013-vocal-separation-lyrics/quickstart.md` (stereo center vocal isolation attenuation ratio, full pipeline `temp_vocal_*` transcription + `temp_audio_*` final mux + zero leftover temp cleanup, graceful fallback on backend error, pure instrumental & `/api/test-lyrics` contract), plus re-run `scratch/test_lyrics_quality_and_outputs.py` and `scratch/test_feature_012_suite.py` for regression safety

---

## Dependencies & Execution Order

- **Phase 1 (`T001`–`T002`)**: Must finish before integration; `T001` and `T002` edit separate files and run in parallel.
- **US1 (`T003`–`T004`)**: Depends on `T001` & `T002`; `T003` cleans transcription entry points and `T004` integrates into `services/render_pipeline.py`.
- **US2 (`T005`–`T007`)**: Depends on `T001`–`T002`; `T005` (`app.py`), `T006` (`templates/index.html`), and `T007` (`templates/test.html`) modify separate files and execute in parallel.
- **US3 (`T008`)**: Refines `services/render_pipeline.py` & `services/vocal_separation_service.py` right after `T004`.
- **Phase 5 (`T009`–`T010`)**: Executes after all code edits complete.

## Implementation Strategy

- **MVP First**: Complete `T001`–`T004` (standalone offline vocal separator + 7-stage render & pre-fetch pipeline preservation of original audio mix).
- **Incremental Delivery**: Add Test Lyrics endpoint & UI timeline visibility (`T005`–`T007`), tighten temp cleanup/instrumental hygiene (`T008`), then run full syntax + isolated E2E verification (`T009`–`T010`).
