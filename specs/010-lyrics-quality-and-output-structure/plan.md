# Implementation Plan: Lyrics Quality Pipeline, Render Bug Fixes & Structured Output Directory

**Branch**: `010-lyrics-quality-and-output-structure` | **Date**: 2026-12-12 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/010-lyrics-quality-and-output-structure/spec.md`

## Summary

Fix critical rendering failures (`UnboundLocalError` on `file_prefix` in pre-fetched renders and concurrent `temp_audio` collisions), implement pixel-accurate horizontal word-wrapping and an 80% vertical height cap with whole-line top-down priority in Pillow lyric rendering, introduce a pure-Python local lyrics formatter (`format_lyrics_by_code`) backed by an objective lyrics quality gate (`evaluate_lyrics_quality`) to reduce API dependency, isolate all temporary files into `outputs/temp/`, and route exported videos cleanly into `outputs/standard/`, `outputs/substandard/`, and `outputs/no-lyrics/` with updated UI badges and backward-compatible HTTP playback/download routes.

## Technical Context

**Language/Version**: Python 3.8+ (current environment: Python 3.14 on Windows)  
**Primary Dependencies**: Flask, Pillow, MoviePy, FFmpeg, Whisper, Google GenAI SDK  
**Storage**: Structured `outputs/{standard,substandard,no-lyrics,temp}/` + `videos_db.json`  
**Testing**: Isolated end-to-end verification suite in `scratch/test_lyrics_quality_and_outputs.py`  
**Target Platform**: Windows 11 / Local Flask server  
**Project Type**: Local web application + decoupled media pipeline services  
**Performance Goals**: Pure-code formatting `< 10ms`; Gemini API wait capped at `8.0s`; zero wasted renders from uninitialized variables  
**Constraints**: Max lyric height `<= 80%` (`1536px`) of `1920px` canvas; zero temp files in project root or `outputs/` root; backward compatibility for legacy `videos_db.json`  
**Scale/Scope**: Single-item, pre-fetched pipelined batch rendering, and `/test` lyrics inspection workflows  

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **Principle I: Pipeline Modularity & Decoupled Core**: PASS. Quality evaluation, code-based formatting, canvas wrapping, and directory routing reside in `extract_lyrics.py` and `services/render_pipeline.py`, testable without HTTP server.
- **Principle II: Standard 9:16 Media Formatting & Visual Integrity**: PASS. Maintains 1080x1920 9:16 canvas, logo placement, brightness reduction, word-wrapped readable UTF-8 lyrics, and 80% max vertical height cap.
- **Principle III: Fail-Safe Media & Resource Management (NON-NEGOTIABLE)**: PASS. Unique per-run scratch paths in `outputs/temp/` prevent race deletions; all temporary audio, canvas, slide, and MoviePy files are cleaned up reliably.
- **Principle IV: Resilient AI & External Service Degradation**: PASS. Reduces AI wait to 8s and immediately replaces failed/timed-out/low-quality API text with deterministic pure-code formatting.
- **Principle V: Observability & Asynchronous Processing**: PASS. Exposes `quality_tier`, `lyric_source`, `quality_report`, and structured logs across pre-fetch, render pipeline, `/test`, `/` queue, and `/manage`.

## Project Structure

### Documentation (this feature)

```text
specs/010-lyrics-quality-and-output-structure/
├── plan.md              # This file (/speckit-plan output)
├── research.md          # Root cause analysis & architectural decisions
├── data-model.md        # Evaluation result & directory layout entities
├── quickstart.md        # 4 end-to-end validation scenarios
├── contracts/
│   └── lyrics-quality-contract.md
├── checklists/
│   └── requirements.md
└── tasks.md             # Generated next by /speckit-tasks
```

### Source Code Layout

```text
tiktok_auto_render_tool/
├── extract_lyrics.py           # Quality evaluator, pure-code formatter, hybrid 8s refine flow
├── services/
│   └── render_pipeline.py      # Fix file_prefix & temp_audio races, word wrap, 80% height cap, outputs/ subdirs
├── app.py                      # Update routes, download endpoints, /api/test-lyrics, cleanup stale temp files
└── templates/
    ├── index.html              # Quality tier badges & nested outputs/* preview/download URLs
    ├── manage.html             # Filter/badge support for standard, substandard, no-lyrics + legacy paths
    └── test.html               # Display quality tier & source ('AI' vs 'Code' vs 'None')
```

**Structure Decision**: Direct enhancement of the existing modular service layer (`extract_lyrics.py`, `services/render_pipeline.py`) and thin presentation layer (`app.py`, `templates/*`).

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| None | Clean resolution strictly following Constitution Principles I–V | N/A |
