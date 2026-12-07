# Implementation Plan: Unique Non-Repeating Image Selection with Persistent Bookmark

**Branch**: `009-unique-image-bookmark` | **Date**: 2026-12-07 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/009-unique-image-bookmark/spec.md`

## Summary

Replace the capped 60-image random picker with a full-directory, non-repeating random image selection pipeline backed by a persistent JSON bookmark file (`data/image_bookmarks.json`). A dedicated `ImageBookmarkService` tracks used image filenames per normalized image folder path with thread-safe locking and atomic persistence. Active queue items also mutually exclude each other's assigned images in memory, and images are permanently written to the bookmark file only upon successful video rendering (`RenderPipeline.render()` Stage 6). When unused images are exhausted, selection pauses cleanly with an explicit exhaustion alert and exposes a live counter (`Đã dùng / Tổng ảnh`) plus a **"Reset lịch sử ảnh"** control on the main UI.

## Technical Context

**Language/Version**: Python 3.8+ (current environment: Python 3.14 on Windows)  
**Primary Dependencies**: Flask, Python standard library (`os`, `json`, `random`, `threading`), MoviePy, Pillow  
**Storage**: Persistent local JSON file `data/image_bookmarks.json` + in-memory queue state in `QueueService`  
**Testing**: Isolated Python verification scripts in `scratch/` covering dummy image/video folders + Flask test client checks  
**Target Platform**: Windows 11 / Local Flask server  
**Project Type**: Local web dashboard + decoupled media processing services  
**Performance Goals**: Directory enumeration and unused-pool diffing < 50ms even on 25,000+ image folders via `os.scandir` and set difference  
**Constraints**: Zero duplicate images within active queue or across completed renders; strict pause/warning on exhaustion (no silent fallback repeat); thread-safe atomic JSON persistence  
**Scale/Scope**: Supports image folders from 2 images up to 25,000+ images and batch queues of 1–100+ videos  

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **Principle I: Pipeline Modularity & Decoupled Core**: PASS. `ImageBookmarkService` and `ScannerService` operate independently of Flask HTTP requests; `RenderPipeline.render()` calls `ImageBookmarkService.mark_used()` directly so CLI/script runs also record bookmarks cleanly.
- **Principle II: Standard 9:16 Media Formatting & Visual Integrity**: PASS. Visual scaling and 9:16 composition rules are untouched and preserved.
- **Principle III: Fail-Safe Media & Resource Management (NON-NEGOTIABLE)**: PASS. Source image files are never deleted or moved; bookmark persistence uses atomic writes under `RLock` and recovers safely from malformed JSON.
- **Principle IV: Resilient AI & External Service Degradation**: PASS. Unrelated to external AI APIs; AI pipeline integrity preserved.
- **Principle V: Observability & Asynchronous Processing**: PASS. Live bookmark usage stats (`used_count`, `total_images`, `remaining_count`, `is_exhausted`) are exposed via API and updated dynamically on UI; non-blocking `os.scandir` avoids thread stalls.

## Project Structure

### Documentation (this feature)

```text
specs/009-unique-image-bookmark/
├── plan.md              # This file (/speckit-plan output)
├── research.md          # Phase 0 technical decisions
├── data-model.md        # Entity schemas & state diagram
├── quickstart.md        # End-to-end validation scenarios
├── contracts/           # Service & HTTP endpoint contracts
│   └── bookmark-api-contract.md
├── checklists/
│   └── requirements.md
└── tasks.md             # Generated next by /speckit-tasks
```

### Source Code Layout

```text
tiktok_auto_render_tool/
├── app.py                              # Expose bookmark stats/reset endpoints & enforce exhaustion responses
├── data/
│   └── image_bookmarks.json            # Auto-created persistent bookmark store
├── services/
│   ├── image_bookmark_service.py       # NEW: Thread-safe atomic bookmark store & stats manager
│   ├── scanner_service.py              # Full-directory scanning & strict non-repeating random sampling
│   ├── queue_service.py                # Active-queue exclusion, exhaustion states, multi-image checks
│   └── render_pipeline.py              # Mark used image(s) permanently in Stage 6 upon render success
└── templates/
    └── index.html                      # Usage stats counter, exhaustion banner/alerts, Reset button
```

**Structure Decision**: Extends the existing modular `services/` architecture by introducing `ImageBookmarkService` as a standalone service consumed cleanly by `ScannerService`, `QueueService`, `RenderPipeline`, and `app.py`.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| None | Clean modular extension matching Constitution Principles I–V | N/A |
