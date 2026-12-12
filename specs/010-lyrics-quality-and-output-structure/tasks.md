# Tasks: Lyrics Quality Pipeline, Render Bug Fixes & Structured Output Directory

**Input**: Design documents from `/specs/010-lyrics-quality-and-output-structure/`  
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/lyrics-quality-contract.md`, `quickstart.md`  
**Organization**: Tasks are grouped by foundational infrastructure and user stories to enable independent implementation and testing.

## Format: `- [ ] [ID] [P?] [Story?] Description with file path`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (`[US1]`, `[US2]`, `[US3]`)
- Include exact file paths in descriptions

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Initialize structured output and centralized temporary directory layout inside `outputs/`.

- [X] T001 Configure structured directory constants (`outputs/standard`, `outputs/substandard`, `outputs/no-lyrics`, `outputs/temp`) and auto-creation + stale root/top-level temp file cleanup in `services/render_pipeline.py` and `app.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Pure-code lyrics formatter and deterministic lyrics quality evaluator that decouple the pipeline from unreliable API output.

**⚠️ CRITICAL**: Must complete before user stories so both rendering and `/test` inspection share the exact same quality evaluation and code fallback behavior.

- [X] T002 Implement `format_lyrics_by_code(raw_lyrics)` in `extract_lyrics.py` to strip Vietnamese promo/subscribe chatter, normalize spacing/punctuation, split sentences at `.?!;…` and long clauses into balanced lines (`<= 46` chars per line), capitalize lines, and group every 4 lines into stanzas
- [X] T003 Implement `evaluate_lyrics_quality(candidate_text, raw_text)` in `extract_lyrics.py` checking objective thresholds (`line_count >= 2`, no single-line cramming `> 55 chars or > 10 words` on 1 line, `max_line_chars <= 65`, `word_count >= 6 or char_count >= 25`, zero AI meta-chatter/disclaimers, and `>= 45%` word retention when `raw_word_count >= 12`), outputting `LyricsEvaluationResult` (`is_acceptable`, `tier`: `"standard" | "substandard" | "no_lyrics"`, `reasons`, counts)

**Checkpoint**: Quality evaluation and pure-code formatting ready for hybrid pipeline integration.

---

## Phase 3: User Story 1 - Reliable Crash-Free Rendering with Multi-Line Wrapped & Height-Bounded Lyrics (Priority: P1) 🎯 MVP

**Goal**: Eliminate `UnboundLocalError` (`file_prefix`) and `temp_audio_*.mp3 not found` crashes, implement pixel-width word wrapping, and enforce an 80% vertical height cap prioritizing leading lines.

**Independent Test**: Render a pipelined batch of 3+ videos including unwrapped single-paragraph lyrics and 50-line long lyrics. Verify zero `file_prefix` or `temp_audio` errors, clean horizontal wrapping within `[80px, 1000px]`, and vertical lyric height `<= 1536px` (`80%` of `1920px`) with whole leading lines intact.

### Implementation for User Story 1

- [X] T004 [US1] Fix `UnboundLocalError` on `file_prefix` in `services/render_pipeline.py` by storing `file_prefix`, `quality_tier`, and `quality_report` in `pre_fetch_item()`'s `artifact`, restoring them in `render()` under `if prefetched:`, and initializing safe fallback defaults at the top of `render()`
- [X] T005 [US1] Eliminate `temp_audio_0.mp3 not found` race conditions in `services/render_pipeline.py` by generating run-unique temp filenames (`temp_audio_{item_id}_{uid}.mp3`, canvas, slides, and MoviePy `temp_audiofile`) strictly inside `outputs/temp/`, protecting active render paths from `clear_prefetch()`, and validating `temp_audio_path` existence and non-zero size after Stage 1 and before Stage 5
- [X] T006 [US1] Rewrite `create_lyrics_image_pil()` in `services/render_pipeline.py` to wrap words accurately by pixel width (`draw.textlength <= img_width - 160` with character-wrap fallback for unbroken tokens) and cap rendered height strictly at `int(target_height * 0.80)` (`1536px`), accumulating whole lines top-down and stopping cleanly before exceeding 80% height

**Checkpoint**: User Story 1 operational. Batch rendering is crash-free, wrapped within margins, and visually bounded at 80% height.

---

## Phase 4: User Story 2 - Hybrid Lyrics Quality Gate & Pure-Code Formatter Fallback (Priority: P1)

**Goal**: Reduce external API waiting/dependency by evaluating Gemini API results against quality criteria and falling back immediately to `format_lyrics_by_code` whenever API fails, times out (8s), or produces defective formatting.

**Independent Test**: Pass failed API, timed-out API, single-line API text, and clean multi-line AI text through `refine_lyrics_hybrid()`. Verify defective API outputs trigger `format_lyrics_by_code` (`lyric_source = "Code"`) while clean AI outputs pass as `"AI"`.

### Implementation for User Story 2

- [X] T007 [US2] Implement `refine_lyrics_hybrid(raw_lyrics)` (with 8.0s Gemini timeout, quality-gate check, and immediate fallback to `format_lyrics_by_code`) and keep `clean_lyrics_with_ai()` & `process_video_to_perfect_lyrics()` backward compatible in `extract_lyrics.py`
- [X] T008 [US2] Integrate `refine_lyrics_hybrid()` into `pre_fetch_item()` and `render()` Stage 3 in `services/render_pipeline.py` to classify `quality_tier` (`standard`, `substandard`, `no_lyrics`) and `lyric_source` (`AI`, `Code`, `None`)
- [X] T009 [P] [US2] Update `POST /api/test-lyrics` in `app.py` and source/quality badge display in `templates/test.html` to reflect `'AI'`, `'Code'`, `'None'` sources and `'standard' | 'substandard' | 'no_lyrics'` tier feedback

**Checkpoint**: User Story 2 operational. Every video receives reliable multi-line lyrics even when Gemini AI is unavailable or returns poor formatting.

---

## Phase 5: User Story 3 - Centralized Temporary Directory & Quality-Classified Subfolders Inside `outputs/` (Priority: P2)

**Goal**: Isolate all scratch files inside `outputs/temp/` and route every exported video into `outputs/standard/`, `outputs/substandard/`, or `outputs/no-lyrics/` with full UI playback/download and legacy compatibility.

**Independent Test**: Render 3 sample videos (standard lyrics, substandard lyrics, no-lyrics). Verify zero temp artifacts in project root or top-level `outputs/`, verify MP4 placement inside matching `outputs/` subfolder, and confirm playback/download works in `/` and `/manage` (plus legacy entries).

### Implementation for User Story 3

- [X] T010 [US3] Route final exported MP4 paths in `services/render_pipeline.py` strictly into `outputs/standard/`, `outputs/substandard/`, or `outputs/no-lyrics/` according to `quality_tier` and persist `output_folder`, `quality_tier`, and `lyric_source` in `videos_db.json`
- [X] T011 [US3] Move `POST /api/test-lyrics` scratch audio path in `app.py` to `outputs/temp/` and update download/serving routes (`/outputs/<path:filename>`, `/download/...`, legacy `/outputs-no-lyrics/<path:filename>`) in `app.py` to serve new subdirectories safely alongside legacy records
- [X] T012 [P] [US3] Update quality tier badges (`Lyrics Đạt Chuẩn`, `Lyrics Chưa Chuẩn`, `Không lời`), filter tabs/labels if applicable, and nested video/download URL resolution in `templates/index.html` and `templates/manage.html`

**Checkpoint**: User Story 3 operational. Clean `outputs/` folder hierarchy, spotless root workspace, and full UI observability.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Python compilation checks, cleanup verification, and full E2E quickstart validation suite.

- [X] T013 [P] Verify Python syntax across `extract_lyrics.py`, `services/render_pipeline.py`, and `app.py` via `python -m py_compile`
- [X] T014 Write and run isolated E2E verification script `scratch/test_lyrics_quality_and_outputs.py` covering Scenarios 1–4 from `specs/010-lyrics-quality-and-output-structure/quickstart.md` (`file_prefix` prefetch render, unique `outputs/temp/` audio isolation, word-wrapping + 80% height cap, quality evaluator + code fallback, and `outputs/{standard,substandard,no-lyrics}/` routing)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: Starts immediately
- **Foundational (Phase 2)**: Depends on Setup (`T001`) - BLOCKS all user stories
- **User Story 1 (Phase 3 - P1)**: Depends on Phase 1 & Phase 2
- **User Story 2 (Phase 4 - P1)**: Depends on Phase 2 (`T002`, `T003`)
- **User Story 3 (Phase 5 - P2)**: Depends on Phase 3 & Phase 4
- **Polish (Phase 6)**: Runs after all implementation tasks complete

### Parallel Opportunities

- `T009` (`test.html`) and `T012` (`index.html`, `manage.html`) UI tasks can run alongside backend routing/pipeline refinements once API contract payloads are set
- `T013` compilation check runs ahead of/parallel to test script execution `T014`

---

## Implementation Strategy

### MVP First (User Story 1 & 2)
1. Complete `T001`–`T003` (directory layout + pure-code formatter + quality evaluator).
2. Complete `T004`–`T006` (`file_prefix` & `temp_audio` fixes, word wrap, 80% height cap).
3. Complete `T007`–`T009` (hybrid 8s AI + code pipeline).
4. **Validate**: Verify pipelined batch renders complete cleanly with wrapped <= 80% lyrics.

### Incremental Delivery
1. Complete `T010`–`T012` (`outputs/{standard,substandard,no-lyrics,temp}/` routing & UI playback/badges).
2. Run complete verification suite (`T013`, `T014`).
