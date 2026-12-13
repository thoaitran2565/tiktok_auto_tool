# Research & Root-Cause Findings: Feature 014

**Feature**: `014-video-quality-clarity-fix`  
**Date**: 2026-12-13

## 1. Root Cause of Blurry Output Across All Single-Image & Multi-Image Videos

- **Diagnostic Evidence (`ffprobe` on recent exports in `outputs/standard/`)**:
  - Recent Full HD (`1080x1920`) exports encoded via active `h264_qsv` reported video stream bitrates of **`92,349 bps` to `133,090 bps`** (`~92–133 kbps`). Older exports (`outputs/ouput-old/`) ranged `226–244 kbps`.
  - Root cause in `services/ffmpeg_encoder.py`: `FFmpegEncoderService.probe_best_encoder()` only configured `preset` names (e.g., `['-preset', 'veryfast']` for QSV, `['-preset', 'p4', '-tune', 'll']` for NVENC, `['-rate_control', 'cbr']` for MediaFoundation, `['-preset', 'ultrafast', '-tune', 'fastdecode']` for `libx264` and fallback) with **zero rate-control / quality / QP targets** (`-global_quality`, `-max_qp_i`/`-max_qp_p`, `-cq`, `-crf`, `-b:v`).
  - Under Intel QuickSync (`h264_qsv`) on Windows, omitting quality/bitrate flags defaults to ultra-aggressive quantization (~100 kbps) for `1080x1920`, severely blurring textures, typography borders, and motion slide transitions across both 1-image and multi-image videos.
- **Measured Fix Validation (`ffmpeg` benchmark on 1080x1920 textured canvas)**:
  - Adding QSV constant-quality ICQ + max QP clamps (`-global_quality 18 -max_qp_i 19 -max_qp_p 21 -profile:v high -g 48`) boosted `h264_qsv` fidelity cleanly into **`~5.96 – 8.22 Mbps`** range on rich detail while still keeping adaptive static-frame compression efficient.
- **Decision**:
  1. Replace bare preset lists in `FFmpegEncoderService.probe_best_encoder()` and `render_static_video()` / `render_slideshow_video()` (including `libx264` software fallback) with explicit per-backend Full-HD rate-control presets across both `'max_speed'` and `'balanced'` profiles:
     - **`h264_qsv`**: `max_speed`: `-preset faster -global_quality 18 -max_qp_i 19 -max_qp_p 21 -profile:v high -g 48`; `balanced`: `-preset medium -global_quality 16 -max_qp_i 17 -max_qp_p 19 -profile:v high -g 48`.
     - **`h264_nvenc`**: `max_speed`: `-preset p4 -tune hq -rc vbr -cq 19 -b:v 6000k -maxrate 10000k -bufsize 12000k -profile:v high -g 48`; `balanced`: `-preset p6 -tune hq -rc vbr -cq 17 -b:v 8000k -maxrate 12000k -bufsize 16000k -profile:v high -g 48`.
     - **`h264_mf`**: `max_speed`: `-rate_control vbr -b:v 6000k -maxrate 10000k -g 48`; `balanced`: `-rate_control vbr -b:v 8000k -maxrate 12000k -g 48`.
     - **`libx264` (and MoviePy/FFmpeg fallback)**: `max_speed`: `-preset veryfast -crf 18 -maxrate 8000k -bufsize 12000k -profile:v high -g 48`; `balanced`: `-preset fast -crf 16 -maxrate 10000k -bufsize 16000k -profile:v high -g 48`.
  2. Probe `test_cmd` using `128x128` + full `preset_args` so any incompatible hardware driver flag automatically falls back to `libx264` high-clarity encoding.
  3. Enforce BT.709 color tags (`-colorspace bt709 -color_primaries bt709 -color_trc bt709`) alongside `-pix_fmt yuv420p` and `-movflags +faststart`.
- **Alternatives Considered**: Simply bumping `-b:v 10000k` CBR; rejected because pure CBR wastes space on static segments yet still risks frame-0 QP spikes unless paired with ICQ/CRF + `max_qp` bounds.

## 2. Canvas Resampling Order & Upscale Sharpness

- **Finding**: In `compose_full_canvas_pil()` (`services/render_pipeline.py`), `ImageEnhance.Brightness(0.5)` runs *before* `pil_img.resize(..., Image.Resampling.LANCZOS)`. Reducing 8-bit luminance levels from `[0..255]` down to `[0..127]` before Lanczos interpolation halves tonal precision prior to filtering and softens gradients. Furthermore, low-resolution source images upscaled to `1080x1920` can look soft without subtle unsharp detail recovery.
- **Decision**:
  1. Resize source photos at full 8-bit tonal precision (`Image.Resampling.LANCZOS`) FIRST in both `compose_full_canvas_pil()` (`services/render_pipeline.py`) and `SlideshowService.fit_image_vertical()` (`services/slideshow_service.py`).
  2. When source dimensions were upscaled to fill `1080x1920`, apply a gentle subtle unsharp pass (`ImageFilter.UnsharpMask(radius=1.0, percent=40, threshold=3)`) before applying brightness dimming (`0.5` / `0.8`).
  3. Update MoviePy fallback in `RenderPipeline.render()` with explicit crisp H.264 parameters (`bitrate='6000k'`, `ffmpeg_params=['-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart']`).
- **Alternatives Considered**: Switching output resolution to 4K `2160x3840`; rejected because Constitution Principle II requires `1080x1920` and crisp `1080x1920` at CQ 16–18 already matches native TikTok display resolution without bloat.
