# Implementation Plan: Pre-Transcription Vocal Separation Step

**Branch**: `013-vocal-separation-lyrics` | **Date**: 2026-12-12 | **Spec**: [spec.md](file:///d:/Code/tools/tiktok_auto_render_tool/specs/013-vocal-separation-lyrics/spec.md)

**Input**: Feature specification from `/specs/013-vocal-separation-lyrics/spec.md`

## Summary

Insert a dedicated offline vocal separation stage (`vocal_separation` — `"Tách giọng hát (Vocal)"`) right after audio extraction and prior to speech-to-text lyrics transcription across both the main `RenderPipeline` (including background pre-fetching) and the `/test/lyrics` endpoint. The new decoupled `VocalSeparationService` isolates vocals via a multi-tier cascade (optional installed `demucs`, built-in fast PyTorch STFT center-channel + spectral vocal-band masking DSP, native FFmpeg vocal-band fallback, and safe fallback to original audio on failure) while strictly keeping the original mixed soundtrack in the final rendered video and enforcing complete cleanup inside `outputs/temp/`.

## Technical Context

**Language/Version**: Python 3.11 + HTML5/JS frontend  
**Primary Dependencies**: PyTorch (`torch`), NumPy (`numpy`), FFmpeg subprocess, Whisper (`openai-whisper`), MoviePy, Flask  
**Storage**: Ephemeral audio artifacts in `outputs/temp/` (auto-cleaned)  
**Testing**: Isolated E2E verification (`scratch/test_vocal_separation_suite.py` + `py_compile` + prior regression suites) using synthesized stereo/mono fixtures and Flask `app.test_client()`  
**Target Platform**: Windows local desktop Python + FFmpeg environment (offline-capable)  
**Project Type**: Local web application (`app.py`, decoupled `services/`, `templates/`)  
**Performance Goals**: Built-in PyTorch/FFmpeg separation completes in `< 1.5s` for typical 30s short-form videos on CPU so batch rendering speed stays high  
**Constraints**: 100% offline capable with zero required cloud APIs or mandatory extra downloads; final exported MP4 MUST mux full original audio mix; all temporary vocal tracks strictly confined to `outputs/temp/`  
**Scale/Scope**: Single-operator batch pipeline (5–100 videos per session)

## Constitution Check

*GATE: Evaluated both before Phase 0 and after Phase 1 design.*

| Principle | Compliance Check | Status |
|-----------|------------------|--------|
| **I. Pipeline Modularity & Decoupled Core** | `VocalSeparationService` (`services/vocal_separation_service.py`) encapsulates audio separation completely outside Flask, independently testable via Python/CLI scripts. | PASS |
| **II. Standard 9:16 Media Formatting & Visual Integrity** | Video dimensions (`1080x1920`), dimming, logo, and lyric rendering remain untouched; final video audio continues using the full mixed soundtrack. | PASS |
| **III. Fail-Safe Media & Resource Management (NON-NEGOTIABLE)** | All `temp_vocal_*.wav` and `temp_test_vocal_*.wav` artifacts live inside `outputs/temp/` and are deleted in `finalization`, `except` handlers, `finally:` blocks, `_cleanup_prefetch_files()`, and startup `_cleanup_stale_temp_files()`. | PASS |
| **IV. Resilient AI & External Service Degradation** | Multi-tier fallback (`demucs` if present -> `torch_center_dsp` -> `ffmpeg_vocal_band` -> `original_fallback`) ensures zero pipeline failures when separation fails or optional packages are absent. | PASS |
| **V. Observability & Asynchronous Processing** | Adds `vocal_separation` as stage 2 of 7 in `ProgressManager`, `RenderPipeline` telemetry, background `pre_fetch_item()`, UI `STAGE_DEFS`, and `/api/test-lyrics` reporting. | PASS |

**Post-Phase 1 Gate Re-check**: Design artifacts satisfy all 5 Constitutional Principles with zero violations.

## Project Structure

### Documentation (this feature)

```text
specs/013-vocal-separation-lyrics/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── checklists/
│   └── requirements.md
├── contracts/
│   └── vocal-separation-contract.md
└── tasks.md             # Generated next by /speckit-tasks
```

### Source Code (repository root)

```text
services/
├── vocal_separation_service.py   # NEW: Tiered offline vocal separator (Demucs / PyTorch STFT Center-Mask DSP / FFmpeg fallback)
├── extract_lyrics.py             # Forward audio/vocal file path transparently to TranscriptionService
├── transcription_service.py      # Ensure clean logging/docstrings for audio-or-video input paths
├── progress_manager.py           # Expand DEFAULT_STAGES & STAGE_CEILINGS to 7 ordered stages incl. vocal_separation
└── render_pipeline.py            # Integrate Stage 2 vocal separation in pre_fetch_item() & render(), preserve full original audio muxing, clean temp_vocal_*
app.py                            # Update /api/test-lyrics to run VocalSeparationService before extract_raw_lyrics & clean temp vocal
templates/
├── index.html                    # Update STAGE_DEFS & updatePrefetchUI() for 7 stages incl. vocal_separation
└── test.html                     # Show vocal separation indicator & timing/backend info in Test Lyrics UI
scratch/
└── test_vocal_separation_suite.py # NEW: Isolated E2E verification suite for Feature 013
```

**Structure Decision**: Add one focused service module (`services/vocal_separation_service.py`) following the repository's `services/` singleton/classmethod pattern, integrating cleanly with existing `RenderPipeline`, `ProgressManager`, `/api/test-lyrics`, and UI timelines.

## Complexity Tracking

No Constitution violations or exceptional complexity required.
