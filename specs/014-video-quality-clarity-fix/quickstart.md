# Quickstart & Validation Guide: Feature 014

**Feature**: `014-video-quality-clarity-fix`  
**Prerequisites**: Python 3.8+, Pillow, NumPy, FFmpeg (with `h264_qsv` / `libx264`), `ffprobe`.

## Validation Scenarios

### Scenario 1: Single-Image Export Bitrate, Color & Visual Edge Sharpness (`max_speed` & `balanced`)
1. Generate a crisp textured `1080x1920` test canvas (gradient + fine edge texture + small photo upscaled cleanly + text lyrics + logo) via `compose_full_canvas_pil()`.
2. Render 3-second static MP4 videos in BOTH `'max_speed'` and `'balanced'` profiles via `FFmpegEncoderService.render_static_video()`.
3. Verify via `ffprobe`:
   - Stream `width=1080`, `height=1920`, `pix_fmt=yuv420p`, `color_space=bt709`.
   - Video stream does NOT collapse to `< 300 kbps` blurry output on rich textured scenes; frame extraction vs source canvas maintains high PSNR / MAE pixel fidelity (`MAE < 6.0` on RGB 0..255 scale!).

### Scenario 2: Multi-Image Slideshow Clarity Across Moving Slide Transitions
1. Prepare 3 rich-texture images (vertical, landscape, small upscaled) via `SlideshowService.fit_image_vertical()` and `RenderPipeline._generate_visual_assets()`.
2. Render a 4-second slideshow MP4 with stationary lyrics overlay via `FFmpegEncoderService.render_slideshow_video()`.
3. Extract frames before and mid-transition (`t=0.2s`, `t=1.5s`), verifying crisp edges, high bitrate budget during motion transitions, and stationary sharp lyric stroke clarity (`MAE` check / bright edge gradient preserved!).

### Scenario 3: High-Quality Software Fallback (`libx264`)
1. Force software fallback path (`encoder_override='libx264'` or mocked hardware error on `render_static_video` / `render_slideshow_video`).
2. Verify fallback encodes cleanly with crisp CRF quality flags and maintains high frame edge similarity without reverting to blurry low-bitrate output.

### Execution Command (Post-Implementation)
```powershell
python -m py_compile app.py services/ffmpeg_encoder.py services/render_pipeline.py services/slideshow_service.py
python scratch/test_video_clarity_suite.py
```
