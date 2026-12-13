# Tasks: Crisp Full-HD Video Output Quality Fix (Single & Multi-Image)

**Input**: Design documents from `/specs/014-video-quality-clarity-fix/`  
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/encoder-quality-contract.md`, `quickstart.md`  
**Organization**: Tasks are ordered by prioritized user stories (`US1` -> `US2`) and verification.

## Format: `- [ ] [ID] [P?] [Story?] Description with file path`

- **[P]**: Can execute in parallel (different files, no dependency on incomplete tasks in the same phase)
- **[Story]**: User story mapping (`[US1]`–`[US2]`)
- All task descriptions include exact target file paths

---

## Phase 1: User Story 1 - Crisp, High-Definition Single-Image & Multi-Image Video Exports (Priority: P1) 🎯 MVP

**Goal**: Eliminate blurry `~92–133 kbps` compression across both single-image and multi-image videos by enforcing Full-HD quality/rate-control parameters, GOP bounds, and BT.709 color signaling on all hardware and software fallback paths.

**Independent Test**: Render single-image and multi-image videos under both `max_speed` and `balanced` profiles (and software `libx264` fallback), probe with `ffprobe` for `1080x1920`, `yuv420p`, `bt709`, crisp bitrates, and inspect decoded frames against source canvases.

- [X] T001 [US1] Update `FFmpegEncoderService.probe_best_encoder()` in `services/ffmpeg_encoder.py` to enforce explicit Full-HD rate-control `preset_args` for `'max_speed'` and `'balanced'` across `h264_nvenc` (`-preset p4/p6 -tune hq -rc vbr -cq 19/17 -b:v 6000k/8000k -maxrate 10000k/12000k -bufsize 12000k/16000k -profile:v high -g 48`), `h264_qsv` (`-preset faster/medium -global_quality 18/16 -max_qp_i 19/17 -max_qp_p 21/19 -profile:v high -g 48`), `h264_mf` (`-rate_control vbr -b:v 6000k/8000k -maxrate 10000k/12000k -g 48`), and `libx264` (`-preset veryfast/fast -crf 18/16 -maxrate 8000k/10000k -bufsize 12000k/16000k -profile:v high -g 48`), testing each hardware candidate at `128x128` with full `preset_args`
- [X] T002 [US1] Update `FFmpegEncoderService.render_static_video()` and `FFmpegEncoderService.render_slideshow_video()` in `services/ffmpeg_encoder.py` to add BT.709 color metadata (`-colorspace bt709 -color_primaries bt709 -color_trc bt709`) with `-pix_fmt yuv420p` and `-movflags +faststart`, and replace bare `-preset ultrafast` fallback/`encoder_override` parameters with the crisp `libx264` quality preset (`-preset veryfast -crf 18 -maxrate 8000k -bufsize 12000k -profile:v high -g 48`)
- [X] T003 [P] [US1] Update MoviePy fallback encoding inside `RenderPipeline.render()` in `services/render_pipeline.py` to configure `bitrate="6000k"` and crisp H.264 `ffmpeg_params` (`-crf 18 -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 -movflags +faststart`)

**Checkpoint**: User Story 1 operational. Both hardware-accelerated and software fallback exports produce crisp Full-HD MP4 streams for static and slideshow videos.

---

## Phase 2: User Story 2 - Consistent Visual Sharpness Across Source Image Scaling & Canvas Composition (Priority: P2)

**Goal**: Preserve full 8-bit color precision and edge clarity when scaling portrait, landscape, and smaller source images before dimming.

**Independent Test**: Process vertical, landscape, and upscaled smaller images through `compose_full_canvas_pil()` and `SlideshowService.fit_image_vertical()` and inspect edge clarity and aspect ratios.

- [X] T004 [P] [US2] Refactor `compose_full_canvas_pil()` in `services/render_pipeline.py` to perform `Image.Resampling.LANCZOS` resizing at full 8-bit tonal precision BEFORE `ImageEnhance.Brightness(...).enhance(0.5)`, applying gentle `ImageFilter.UnsharpMask(radius=1.0, percent=40, threshold=3)` only when an image was upscaled (`new_w > img_w` or `new_h > img_h`)
- [X] T005 [P] [US2] Refactor `SlideshowService.fit_image_vertical()` in `services/slideshow_service.py` to perform `Image.Resampling.LANCZOS` resizing before `ImageEnhance.Brightness(...).enhance(0.8)`, applying gentle `ImageFilter.UnsharpMask(radius=1.0, percent=40, threshold=3)` when upscaling smaller images

**Checkpoint**: User Story 2 operational. Canvas resizing maintains sharp edges across all photo resolutions.

---

## Phase 3: Polish & Cross-Cutting Verification

**Purpose**: Compile-check modified encoding/visual modules and verify real rendered frame sharpness, bitrates, and backward-compatibility across existing suites.

- [X] T006 Verify Python syntax compilation across `services/ffmpeg_encoder.py`, `services/render_pipeline.py`, `services/slideshow_service.py`, and `app.py` via `python -m py_compile`
- [X] T007 Write and run `scratch/test_video_clarity_suite.py` verifying all scenarios from `specs/014-video-quality-clarity-fix/quickstart.md` (single-image `max_speed` & `balanced` bitrate/`bt709`/frame RGB MAE sharpness, multi-image slideshow transition clarity + stationary lyrics crispness, `libx264` software fallback parity, and upscale sharpness), plus re-run `scratch/test_feature_012_suite.py` and `scratch/test_vocal_separation_suite.py`

---

## Dependencies & Execution Order

- **Phase 1 (`T001`–`T003`)**: `T002` depends on `T001` inside `services/ffmpeg_encoder.py`; `T003` modifies `services/render_pipeline.py` and runs in parallel with `T001`–`T002`.
- **Phase 2 (`T004`–`T005`)**: `T004` (`services/render_pipeline.py`, after `T003`) and `T005` (`services/slideshow_service.py`) execute independently without overlap.
- **Phase 3 (`T006`–`T007`)**: Runs sequentially after Phases 1–2 complete.

## Implementation Strategy

- **MVP First**: Complete `T001`–`T003` first to eliminate low-bitrate compression blur across single-image and slideshow encodes.
- **Incremental Refinement**: Complete `T004`–`T005` for optimal source image scaling fidelity, then execute `T006`–`T007` for quantitative bitrate and frame-sharpness proof.
