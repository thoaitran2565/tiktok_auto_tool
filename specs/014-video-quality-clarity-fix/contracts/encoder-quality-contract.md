# Contracts: Encoder Quality & Canvas Resampling (Feature 014)

**Feature**: `014-video-quality-clarity-fix`  
**Date**: 2026-12-13

## 1. Encoder Service Contract (`services/ffmpeg_encoder.py`)

- `FFmpegEncoderService.probe_best_encoder(force_reprobe=False, profile=None)`:
  - Tests hardware candidates using full `preset_args` on a minimal `128x128` source so any unsupported option triggers automatic downgrade to the next working encoder (ending at `libx264`).
  - Returns `preset_args` including explicit quality/QP/CRF/bitrate controls and keyframe interval `-g 48`.
- `FFmpegEncoderService.render_static_video(..., canvas_path, audio_path, output_path, duration, fps=24, encoder_override=None)`:
  - Encodes with active `preset_args`, `-pix_fmt yuv420p`, BT.709 color signaling (`-colorspace bt709 -color_primaries bt709 -color_trc bt709`), and `-movflags +faststart`.
  - On hardware failure, `libx264` fallback MUST still apply crisp quality flags (`-preset veryfast -crf 18 -maxrate 8000k -bufsize 12000k -profile:v high -g 48`), never dropping back to unconfigured blurry `-preset ultrafast`.
- `FFmpegEncoderService.render_slideshow_video(..., slide_canvas_paths, audio_path, output_path, total_duration, transition_duration=0.65, fps=24, overlay_path=None)`:
  - Applies identical high-clarity `preset_args`, BT.709 color signaling, `-movflags +faststart`, and crisp `libx264` fallback while keeping `overlay_path` stationary above horizontal slide transitions.

## 2. Visual Canvas & Slideshow Resampling Contract (`services/render_pipeline.py`, `services/slideshow_service.py`)

- `compose_full_canvas_pil()` & `SlideshowService.fit_image_vertical()`:
  - Execute `Image.Resampling.LANCZOS` scaling BEFORE brightness attenuation (`0.5` single / `0.8` slideshow).
  - Apply gentle `UnsharpMask(radius=1.0, percent=40, threshold=3)` when upscaling a smaller image (`new_w > img_w` or `new_h > img_h`) to avoid soft edges.
- `RenderPipeline.render()` MoviePy fallback:
  - Uses explicit `bitrate='6000k'` and `ffmpeg_params=['-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart']`.
