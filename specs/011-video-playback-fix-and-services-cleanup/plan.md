# Implementation Plan: Web Video Playback Fix & Services Folder Consolidation

**Branch**: `011-video-playback-fix-and-services-cleanup` | **Date**: 2026-12-12 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/011-video-playback-fix-and-services-cleanup/spec.md`

## Summary

Resolve web video playback errors caused by subdirectory relocation and unescaped special characters in filenames by adding a traversal-safe `outputs/` subdirectory fallback resolver in `app.py`, percent-encoding returned playback/download URLs, and replacing inline string-interpolated `onclick` handlers in `templates/index.html` and `templates/manage.html` with safe ID-based lookups. Simultaneously consolidate `extract_lyrics.py`, `config.json`, and `videos_db.json` cleanly into `services/` with updated package imports and `__file__`-relative path resolution across all modules and verification scripts.

## Technical Context

**Language/Version**: Python 3.8+ (current environment: Python 3.14 on Windows)  
**Primary Dependencies**: Flask (`send_from_directory`), standard library (`os`, `urllib.parse`), Vanilla JS/HTML templates  
**Storage**: `services/config.json`, `services/videos_db.json`, `outputs/{standard,substandard,no-lyrics,ouput-old,kho}/`  
**Testing**: Flask `test_client()` verification script in `scratch/` + syntax compilation + existing test suite regression check  
**Target Platform**: Windows 11 / Local Flask server  
**Project Type**: Local web dashboard + decoupled Python `services/` package  
**Performance Goals**: Playback resolution `< 5ms` for direct hit; rapid bounded fallback search skipping `outputs/temp/`  
**Constraints**: Zero traversal outside `outputs/`; zero leftover duplicates in root for the 3 moved files; backward compatibility with legacy DB paths  
**Scale/Scope**: Handles hundreds of archived/newly rendered videos in `videos_db.json` and active queue playback  

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **Principle I: Pipeline Modularity & Decoupled Core**: PASS. Moving `extract_lyrics.py`, `config.json`, and `videos_db.json` inside `services/` strengthens service cohesion while keeping processing decoupled from Flask.
- **Principle II: Standard 9:16 Media Formatting & Visual Integrity**: PASS. Unchanged media formatting standards.
- **Principle III: Fail-Safe Media & Resource Management (NON-NEGOTIABLE)**: PASS. Path resolver strictly blocks `..` traversal and skips `outputs/temp/`; file moves clean root safely without data loss.
- **Principle IV: Resilient AI & External Service Degradation**: PASS. `services/extract_lyrics.py` retains all hybrid quality gate & code fallback capabilities.
- **Principle V: Observability & Asynchronous Processing**: PASS. `/api/get-videos-db` and `/api/render-single` expose cleanly resolved URLs for UI playback and downloads.

## Project Structure

### Documentation (this feature)

```text
specs/011-video-playback-fix-and-services-cleanup/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── playback-and-layout-contract.md
├── checklists/
│   └── requirements.md
└── tasks.md
```

### Source Code Layout

```text
tiktok_auto_render_tool/
├── app.py                              # Updated imports + safe subfolder video resolver + encoded URLs
├── services/
│   ├── extract_lyrics.py               # MOVED from root
│   ├── config.json                     # MOVED from root
│   ├── videos_db.json                  # MOVED from root
│   ├── config_service.py               # Updated CONFIG_FILE -> services/config.json
│   └── render_pipeline.py              # Updated VIDEOS_DB_FILE -> services/videos_db.json & extract_lyrics import
├── templates/
│   ├── index.html                      # ID-based safe video modal trigger & URL encoding
│   └── manage.html                     # ID-based safe video playback & download URL resolution
└── scratch/
    └── *.py                            # Updated extract_lyrics imports + verification test for 011
```

**Structure Decision**: Direct consolidation inside `services/` paired with minimal, defensive updates to Flask routes and template click handlers.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| None | Strictly adheres to Constitution Principles I–V | N/A |
