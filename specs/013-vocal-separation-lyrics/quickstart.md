# Quickstart & Validation Guide: Feature 013

**Feature**: `013-vocal-separation-lyrics`  
**Prerequisites**: Python 3.8+, `torch`, `numpy`, `ffmpeg`, `whisper`, Flask test client.

## Validation Scenarios

### Scenario 1: Stereo Center-Vocal Separation Isolates Singing Over Background Music
1. Synthesize a 3-second stereo WAV/MP3 with:
   - Center channel (`L == R`): `1000 Hz` + `2000 Hz` vocal-band tone representing singing voice.
   - Side stereo accompaniment (`L = +S`, `R = -S`): loud `150 Hz` bass + `440 Hz` stereo synth chords.
2. Call `VocalSeparationService.separate_vocals(mixed_path, vocal_out_path)`.
   - Verify `res["success"] is True`, `res["fallback_used"] is False`, `os.path.exists(vocal_out_path)` and size > 0.
   - Analyze FFT/spectrum of `vocal_out_path` and verify center vocal frequencies remain strongly preserved while stereo Side energy is substantially attenuated (`>= 10 dB` suppression ratio).

### Scenario 2: Pipeline Stage Execution, Original Audio Retention & Temp Cleanup
1. Mock `extract_raw_lyrics` in `RenderPipeline.render()` and run a full render on a dummy stereo mixed video inside a temporary output directory.
   - Verify `extract_raw_lyrics` was called with a `temp_vocal_*.wav` file inside `outputs/temp/` (NOT the original `.mp4`), while FFmpeg final encoding muxed `temp_audio_*.mp3` (full mix).
   - Verify `outputs/temp/` has ZERO leftover `temp_vocal_*` or `temp_audio_*` files after completion AND after simulated stage errors or pre-fetch cancellation.
   - Verify progress stages tracked `"vocal_separation"` (`stage_durations["vocal_separation"] >= 0`).

### Scenario 3: Graceful Fallback on Error / Empty Separation
1. Simulate an error inside vocal separation backend (or invalid/unreadable intermediate) during `VocalSeparationService.separate_vocals(...)` and inside `RenderPipeline.render()`.
   - Verify `fallback_used is True`, `vocal_audio_path == temp_audio_path`, and render completes successfully without failing the batch.

### Scenario 4: Pure Instrumental Track & `/api/test-lyrics` Integration
1. Synthesize pure stereo side-panned instrumental music + deep bass (`80 Hz`) with no center vocal tone.
   - Run through `VocalSeparationService.separate_vocals()` -> verify dramatic energy attenuation & `has_vocal_activity` accuracy.
2. Call Flask test client `POST /api/test-lyrics` on a temporary video with mocked Whisper/Gemini.
   - Verify response includes `'vocal_backend'`, `'vocal_separation_s'`, `'vocal_fallback'`, and no temp audio/vocal files remain in `outputs/temp/`.

### Execution Command (Post-Implementation)
```powershell
python -m py_compile app.py services/vocal_separation_service.py services/extract_lyrics.py services/progress_manager.py services/render_pipeline.py services/transcription_service.py
python scratch/test_vocal_separation_suite.py
```
