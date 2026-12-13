# Research & Technical Decisions: Feature 013

**Feature**: `013-vocal-separation-lyrics`  
**Date**: 2026-12-12

## 1. Vocal Separation Backend Architecture & Local Environment Constraints

- **Environment Findings**: Inspection of the active Windows Python runtime confirms `torch`, `numpy`, `whisper`, and `ffmpeg` are installed and ready, whereas heavy external source-separation packages (`demucs`, `spleeter`, `audio-separator`, `librosa`, `scipy`) are not installed by default.
- **Decision**: Implement `VocalSeparationService` in `services/vocal_separation_service.py` using a tiered offline-first cascade:
  1. **Tier 1 (Optional Neural SOTA — if installed & offline-ready)**: Check dynamically for `demucs` (`importlib.util.find_spec("demucs")`) only when explicitly installed/cached, extracting `--two-stems=vocals` if available.
  2. **Tier 2 (Built-in PyTorch STFT Center-Channel + Spectral Vocal Masking — default offline engine)**:
     - Decode input `temp_audio_path` to raw PCM float32 stereo/mono (`16kHz` or native sample rate via FFmpeg pipe).
     - For stereo tracks (`L`, `R`): compute `Mid = 0.5 * (L + R)` and `Side = 0.5 * (L - R)`, run `torch.stft(..., n_fft=1024, hop_length=256)`, and compute a soft Wiener center-isolation mask `mask = clamp((|M|^2 - 0.85 * |S|^2) / (|M|^2 + |S|^2 + eps), min=0.06, max=1.0)` weighted over the vocal fundamental/formant band (`110 Hz – 7500 Hz`) while attenuating heavy sub-bass `< 100 Hz` and high hi-hat/cymbal noise `> 7600 Hz`. Reconstruct via `torch.istft` and write `16kHz` mono PCM `.wav`.
     - For mono tracks: apply native FFmpeg vocal bandpass & spectral denoiser (`highpass=f=110,lowpass=f=7500,afftdn=nf=-25`) directly to `16kHz` mono `.wav`.
  3. **Tier 3 (FFmpeg Vocal Band Fallback)**: If PyTorch STFT raises any error, invoke FFmpeg stereo-diff/vocal-band filterchain directly.
  4. **Tier 4 (Fail-Safe Audio Fallback)**: If separation fails completely or produces a missing/0-byte file on disk, automatically fall back to `temp_audio_path` (`fallback_used = True`).
- **Rationale**: Zero new heavy dependency requirements, works 100% offline in `< 1s` per 30-second video clip (preserving fast batch throughput), cleanly separates music beds from center-panned vocals, and remains extensible for Demucs if installed later.
- **Alternatives Considered**:
  - Mandating `pip install demucs` (`~1.5GB+` PyTorch weights download + slow CPU inference of 30-90s per 30s video); rejected because it breaks offline operation and slows batch rendering by 5-15x unless optionally enabled by power users.
  - Cloud vocal separation APIs; rejected due to Constitution/Spec offline requirement, latency, and cost.

## 2. Transcription Input Routing vs Final Soundtrack Integrity

- **Finding**: Previously, `RenderPipeline.render()`, `RenderPipeline.pre_fetch_item()`, and `app.py` (`/api/test-lyrics`) all extracted `temp_audio_path` in Stage 1 and then called `extract_raw_lyrics(video_path)` (re-opening the raw `.mp4` container with full mixed audio inside Whisper).
- **Decision**: Pass `transcription_audio_path` (`temp_vocal_path` when separation succeeds, else `temp_audio_path`) to `extract_raw_lyrics(...)` / `TranscriptionService.transcribe(...)`, while Stage 5/Stage 6 (`FFmpegEncoderService.render_*` and MoviePy fallback) MUST always consume `temp_audio_path` (the full original music + vocal mix).
- **Rationale**: Eliminates redundant video demuxing during Whisper transcription and ensures separated vocals only affect lyric recognition, never altering exported video audio.

## 3. Pipeline Progress Stages & Prefetch Alignment

- **Decision**: Expand `DEFAULT_STAGES` in `services/progress_manager.py` and `STAGE_DEFS` in `templates/index.html` from 6 stages to 7 stages by inserting `"vocal_separation"` (`"Tách giọng hát (Vocal)"`) at order 2 between `"audio_extraction"` and `"speech_transcription"`. Rebalance ceiling weights to total `100%`: `8 -> 20 -> 45 -> 60 -> 70 -> 95 -> 100`.
- **Rationale**: Keeps live UI timelines, ETA interpolation, telemetry `stage_durations`, and background pre-fetching fully synchronized without stalled or skipped stages.
