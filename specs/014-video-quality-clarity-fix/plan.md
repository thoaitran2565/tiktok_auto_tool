# Implementation Plan: Crisp Full-HD Video Output Quality Fix (Single & Multi-Image)

**Branch**: `014-video-quality-clarity-fix` | **Date**: 2026-12-13 | **Spec**: [spec.md](file:///d:/Code/tools/tiktok_auto_render_tool/specs/014-video-quality-clarity-fix/spec.md)

**Input**: Feature specification from `/specs/014-video-quality-clarity-fix/spec.md`

## Summary

Eliminate blurry, overly compressed Full-HD output across both single-image and multi-image slideshow videos caused by unconfigured hardware/software rate-control (measured at `~92–133 kbps` on Intel QuickSync `h264_qsv` exports) and pre-resize brightness dimming. Enforce explicit per-encoder quality/QP/CRF rate-control targets (`-global_quality` + `-max_qp_i`/`-max_qp_p` for QSV, `-cq` + VBR for NVENC, VBR bitrate floor for MediaFoundation, and `-crf 16–18` for `libx264` + MoviePy fallback) plus BT.709 color signaling (`-colorspace bt709`) across `services/ffmpeg_encoder.py` and resize photos at full 8-bit precision (`LANCZOS` + subtle upscale sharpening prior to brightness dimming) in `services/render_pipeline.py` and `services/slideshow_service.py`.

## Technical Context

**Language/Version**: Python 3.11  
**Primary Dependencies**: FFmpeg (`h264_qsv`, `h264_nvenc`, `h264_mf`, `libx264`), Pillow (`PIL`), MoviePy  
**Storage**: Ephemeral canvases in `outputs/temp/`, final MP4s in `outputs/` subdirectories  
**Testing**: Isolated E2E verification (`scratch/test_video_clarity_suite.py` inspecting `ffprobe` bitrates, BT.709 color metadata, and decoded frame pixel MAE sharpness vs source canvas)  
**Target Platform**: Windows desktop (Intel QuickSync, NVIDIA NVENC, MediaFoundation, or CPU `libx264`)  
**Project Type**: Local web application (`services/` + `app.py`)  
**Performance Goals**: Preserve real-time / sub-real-time batch encoding speed via hardware encoders while maintaining crisp 1080x1920 Full HD sharpness  
**Constraints**: Must remain strictly `1080x1920` H.264 `yuv420p` (`+faststart`) compatible with web browsers, TikTok, Shorts, and Reels; must degrade gracefully to `libx264` CRF fallback on driver issues  
**Scale/Scope**: Single-operator batch media rendering

## Constitution Check

*GATE: Evaluated before Phase 0 and after Phase 1 design.*

| Principle | Compliance Check | Status |
|-----------|------------------|--------|
| **I. Pipeline Modularity & Decoupled Core** | All encoder quality profiles and image resizing adjustments reside cleanly inside `FFmpegEncoderService`, `SlideshowService`, and `RenderPipeline`, directly testable outside Flask. | PASS |
| **II. Standard 9:16 Media Formatting & Visual Integrity** | Directly fulfills Principle II by restoring genuine `1080x1920` visual sharpness, readable lyric text strokes, consistent logo edges, and aspect-preserved Lanczos scaling without distortion or compression washout. | PASS |
| **III. Fail-Safe Media & Resource Management (NON-NEGOTIABLE)** | Preserves isolated `outputs/temp/` lifecycle and fallback resilience; probe tests validate full `preset_args` upfront before production encodes. | PASS |
| **IV. Resilient AI & External Service Degradation** | No AI API changes; hardware->software encoder fallback preserves crisp quality parity even on software fallback. | PASS |
| **V. Observability & Asynchronous Processing** | Logging prints active encoder quality profile details during probe and render completion. | PASS |

**Post-Phase 1 Gate Re-check**: Zero violations; all contracts verified against local FFmpeg capabilities.

## Project Structure

### Documentation (this feature)

```text
specs/014-video-quality-clarity-fix/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── checklists/
│   └── requirements.md
└── contracts/
    └── encoder-quality-contract.md
```

### Source Code (repository root)

```text
services/
├── ffmpeg_encoder.py     # Explicit quality/QP/CRF rate-control across QSV, NVENC, MF, libx264 + BT.709 color tags
├── slideshow_service.py  # Resize LANCZOS at full 8-bit precision before 20% dimming + subtle upscale unsharp
└── render_pipeline.py    # Resize LANCZOS before 50% dimming + gentle upscale unsharp + high-quality MoviePy fallback
scratch/
└── test_video_clarity_suite.py  # NEW: Automated clarity/bitrate/color/edge-MAE E2E verification script
```

**Structure Decision**: Localized changes cleanly isolated inside the 3 core rendering/encoding service modules (`ffmpeg_encoder.py`, `slideshow_service.py`, `render_pipeline.py`) without requiring API/UI breaking changes.

## Complexity Tracking

No Constitution violations or exceptional complexity introduced.
