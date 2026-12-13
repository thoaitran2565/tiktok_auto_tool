# Quickstart & Validation Guide: Feature 012

**Feature**: `012-batch-controls-slideshow-playback`  
**Prerequisites**: Active Python 3.8+ environment, Pillow, MoviePy, FFmpeg binary available on `PATH`, Flask test client.

## Validation Scenarios

### Scenario 1: Slideshow Stationary Lyrics Overlay & Faststart Playback Readiness
1. Invoke `RenderPipeline._generate_visual_assets(...)` with `is_multi_image=True` and 3 test images + multi-line lyrics + logo.
   - Verify `temp_slide_paths` contains 3 background-only images matching dimmed slide backgrounds.
   - Verify `temp_overlay_path` is a transparent `1080x1920` RGBA PNG containing the logo and lyrics.
2. Encode using `FFmpegEncoderService.render_slideshow_video(..., overlay_path=temp_overlay_path)` and probe frames at transition timestamps (e.g. `t=0.2s` before slide transition and `t=1.2s` mid/post transition).
   - Verify lyrics pixel coordinates remain identical across frames while background regions change horizontally.
   - Verify FFmpeg `-movflags +faststart` produced a valid MP4 playable via Flask `/outputs/...` with `200`/`206` Range response.

### Scenario 2: Batch Multi-Image Toggle, Zero Duplicates & Config Persistence
1. Populate a temporary image folder (e.g. 25 unique images) and 2 dummy queued videos via `QueueService.scan_folders()`.
2. Call `POST /api/toggle-multi-image-all` with `{"enabled": true}` and verify:
   - Response returns `success: true`, `multi_image_default: true`.
   - Each video receives distinct non-overlapping `image_list` entries (zero overlap between Video 0 and Video 1 and bookmark history).
   - `ConfigService.get_multi_image_default()` returns `True` (`services/config.json` updated).
3. Simulate reopening session by calling `QueueService.scan_folders()` again and verify newly scanned items automatically start with `is_multi_image=True`.
4. Reset `multi_image_default` cleanly back to prior test state after test.

### Scenario 3: Capitalization-Aware Code Lyric Line Formatting
1. Call `format_lyrics_by_code("Hôm nay trời nhiều mây Chợt nhớ em thật nhiều Đêm nay anh cô đơn")`.
   - Verify output splits cleanly before `"Chợt"` and `"Đêm"`.
2. Call `format_lyrics_by_code("EM ƠI HÃY QUAY VỀ ĐÂY")` (all-caps).
   - Verify it does NOT split into 6 single-word lines.
3. Call `format_lyrics_by_code("Chiều nay anh qua Hà Nội Nhớ ánh mắt em cười")`.
   - Verify `"Hà Nội"` stays together and line breaks cleanly before `"Nhớ"`.

### Scenario 4: Test Hub Routing & Playback Error Resilience
1. Issue Flask test client `GET /test` -> verify `200 OK` rendering Test Hub with link to `/test/lyrics`.
2. Issue `GET /test/lyrics` -> verify `200 OK` rendering Lyrics Tester UI.
3. Issue `GET /` and `GET /manage` -> verify nav link reads `"Test"` pointing to `/test`.
4. Issue `GET /api/get-videos-db` -> verify entries include `file_exists` boolean and missing files return clean status (`file_exists: false`) while existing files return HTTP `200`/`206` with `video/mp4` MIME and `Accept-Ranges` support.

### Execution Command (Post-Implementation)
```powershell
python -m py_compile app.py services/config_service.py services/extract_lyrics.py services/ffmpeg_encoder.py services/queue_service.py services/render_pipeline.py
python scratch/test_feature_012_suite.py
```
