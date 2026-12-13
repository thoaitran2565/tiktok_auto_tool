# Service & API Contracts: Feature 013

**Feature**: `013-vocal-separation-lyrics`  
**Date**: 2026-12-12

## 1. Domain Service Contract (`services/vocal_separation_service.py`)

### `VocalSeparationService.separate_vocals(audio_path: str, output_vocal_path: str, prefer_backend: str = "auto") -> Dict[str, Any]`
- **Inputs**:
  - `audio_path`: Existing extracted mixed audio file path (`temp_audio_*.mp3` or video/audio path).
  - `output_vocal_path`: Destination path inside `outputs/temp/` (`temp_vocal_*.wav`).
  - `prefer_backend`: `"auto"` (default cascade), `"torch_center_dsp"`, `"ffmpeg_vocal_band"`, or `"demucs"`.
- **Behavior**:
  - Guarantees `os.makedirs(os.path.dirname(output_vocal_path), exist_ok=True)`.
  - Produces a clean 16kHz mono WAV containing isolated vocals on success.
  - If separation raises an exception or `output_vocal_path` is missing/empty (`size == 0`), catches cleanly, cleans partial output, and returns `{"success": False, "vocal_audio_path": audio_path, "backend": "original_fallback", "fallback_used": True, ...}`.

## 2. Transcription Entry Contract (`services/extract_lyrics.py`, `services/transcription_service.py`)

- `extract_raw_lyrics(audio_or_video_path: str) -> str`: Accepts either separated vocal `.wav` path or raw audio/video path and returns transcript text via `TranscriptionService.transcribe()`.

## 3. Render Pipeline & Progress Contract (`services/render_pipeline.py`, `services/progress_manager.py`, `templates/index.html`)

- Both `pre_fetch_item()` and `render()` execute:
  1. `audio_extraction` -> `temp_audio_path`
  2. `vocal_separation` -> `temp_vocal_path` (recording `stage_durations["vocal_separation"]`, cleaning `temp_vocal_path` in `_cleanup_prefetch_files()`, finalization cleanup, and exception cleanup)
  3. `speech_transcription` -> transcribes `transcription_audio_path` (`temp_vocal_path` or fallback `temp_audio_path`)
  4. `media_encoding` -> encodes final MP4 strictly using original `temp_audio_path`!
- `templates/index.html` `STAGE_DEFS` matches all 7 stages in `services/progress_manager.py` (`8%, 20%, 45%, 60%, 70%, 95%, 100%`).

## 4. Test Lyrics API Contract (`POST /api/test-lyrics` in `app.py` & `templates/test.html`)

- Runs `VocalSeparationService.separate_vocals(temp_audio_path, temp_vocal_path)` after audio extraction and passes `vocal_audio_path` into `extract_raw_lyrics()`.
- **Additional Response Fields**:
  - `'vocal_backend': str`
  - `'vocal_separation_s': float`
  - `'vocal_fallback': bool`
- Always deletes both `temp_audio_path` and `temp_vocal_path` in `finally:`.
