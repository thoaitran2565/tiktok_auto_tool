# Data Model: Feature 013

**Feature**: `013-vocal-separation-lyrics`  
**Date**: 2026-12-12

## 1. Vocal Separation Result (`VocalSeparationService`)

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `success` | bool | Required | `True` if a separated vocal file was produced cleanly (without needing original fallback) |
| `vocal_audio_path` | string | Non-empty path | Path to `temp_vocal_*.wav` in `outputs/temp/` on success, or original `audio_path` on error fallback |
| `backend` | string | Enum (`"demucs"` \| `"torch_center_dsp"` \| `"ffmpeg_vocal_band"` \| `"original_fallback"`) | Separation backend that produced the track |
| `fallback_used` | bool | Default `False` | `True` when separation failed/was unavailable and original audio was retained |
| `elapsed_s` | float | `>= 0.0` | Processing time in seconds |
| `rms_level` | float | `>= 0.0` | Normalized waveform RMS amplitude of the isolated output |
| `has_vocal_activity` | bool | Required | Indicates measurable vocal signal energy vs instrumental silence |

## 2. Render Pipeline Stage Schema (`services/progress_manager.py`)

Updated 7-stage ordered definition (`sum(weight) == 100`):

1. `audio_extraction` — `"Trích xuất âm thanh"` (order `1`, weight `8`, ceiling `8%`)
2. `vocal_separation` — `"Tách giọng hát (Vocal)"` (order `2`, weight `12`, ceiling `20%`)
3. `speech_transcription` — `"Nhận diện giọng nói (Whisper)"` (order `3`, weight `25`, ceiling `45%`)
4. `lyric_refinement` — `"Làm sạch lời bài hát AI"` (order `4`, weight `15`, ceiling `60%`)
5. `visual_generation` — `"Tạo hình ảnh & lyrics trong suốt"` (order `5`, weight `10`, ceiling `70%`)
6. `media_encoding` — `"Ghép video & mã hóa MP4"` (order `6`, weight `25`, ceiling `95%`)
7. `finalization` — `"Xác thực & dọn dẹp"` (order `7`, weight `5`, ceiling `100%`)

## 3. Ephemeral Prefetch & Render Temp Files (`outputs/temp/`)

- `temp_audio_{item_id}_{run_uid}.mp3`: Full original extracted audio (used for Stage 2 input AND Stage 6 final video muxing).
- `temp_vocal_{item_id}_{run_uid}.wav`: Separated 16kHz mono vocal WAV inside `outputs/temp/` (used solely for Stage 3 transcription input; tracked in `artifact['temp_vocal_path']`, `artifact['vocal_backend']`, and swept by `_cleanup_temp_paths()` + `_cleanup_stale_temp_files()`).
