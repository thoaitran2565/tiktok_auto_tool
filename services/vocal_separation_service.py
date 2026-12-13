import importlib.util
import os
import shutil
import subprocess
import tempfile
import time
import wave
from typing import Any, Dict, Optional

import numpy as np


class VocalSeparationService:
    """
    Offline vocal isolation service applied prior to Whisper transcription.
    Cascade order:
    1. Demucs (optional neural separator if installed locally)
    2. PyTorch STFT Mid/Side center-vocal Wiener masking + vocal-band DSP (default fast offline)
    3. Native FFmpeg vocal bandpass + denoiser filterchain
    4. Fail-safe fallback to original audio track if separation errors or yields missing output
    """

    TARGET_SAMPLE_RATE = 16000

    @classmethod
    def is_demucs_available(cls) -> bool:
        return importlib.util.find_spec("demucs") is not None

    @classmethod
    def _decode_stereo_pcm16(cls, audio_path: str, sample_rate: int = TARGET_SAMPLE_RATE) -> np.ndarray:
        """Decodes any media file into float32 stereo waveform shaped (2, N) in [-1.0, 1.0]."""
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-i", audio_path,
            "-vn",
            "-ac", "2",
            "-ar", str(sample_rate),
            "-f", "s16le",
            "-acodec", "pcm_s16le",
            "pipe:1"
        ]
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
            creationflags=creationflags
        )
        if res.returncode != 0 or not res.stdout:
            err = res.stderr.decode("utf-8", errors="ignore")
            raise RuntimeError(f"FFmpeg decode failed: {err[:250]}")

        samples = np.frombuffer(res.stdout, dtype=np.int16).astype(np.float32) / 32768.0
        even_len = (len(samples) // 2) * 2
        if even_len == 0:
            raise ValueError("Decoded audio contains zero samples")
        stereo = samples[:even_len].reshape(-1, 2).T  # (2, N)
        return stereo

    @classmethod
    def _write_mono_wav16(cls, out_path: str, mono_wave: np.ndarray, sample_rate: int = TARGET_SAMPLE_RATE) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        clipped = np.clip(mono_wave, -1.0, 1.0)
        pcm = (clipped * 32767.0).astype(np.int16)
        with wave.open(out_path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm.tobytes())

    @classmethod
    def _separate_with_torch_dsp(cls, audio_path: str, output_vocal_path: str) -> Dict[str, Any]:
        """
        Fast offline STFT Mid/Side Wiener center-vocal extraction + 110Hz-7500Hz vocal bandpass.
        Suppresses stereo instrumental accompaniment and sub-bass rumble while preserving center speech/singing.
        """
        import torch

        stereo = cls._decode_stereo_pcm16(audio_path, cls.TARGET_SAMPLE_RATE)
        left = torch.from_numpy(stereo[0])
        right = torch.from_numpy(stereo[1])

        mid = 0.5 * (left + right)
        side = 0.5 * (left - right)

        orig_rms = float(torch.sqrt(torch.mean(mid ** 2)).item())
        side_energy = float(torch.mean(torch.abs(side)).item())
        is_mono_source = side_energy < 1e-4

        n_fft = 1024
        hop_length = 256
        if mid.numel() < n_fft:
            # Extremely short clip fallback: write normalized mid directly
            cls._write_mono_wav16(output_vocal_path, mid.numpy(), cls.TARGET_SAMPLE_RATE)
            return {
                "backend": "torch_center_dsp",
                "rms_level": orig_rms,
                "has_vocal_activity": orig_rms >= 0.008,
            }

        window = torch.hann_window(n_fft, dtype=mid.dtype)
        m_stft = torch.stft(mid, n_fft=n_fft, hop_length=hop_length, window=window, return_complex=True)

        # Frequency weighting across human singing / speech vocal formants (110 Hz .. 7500 Hz)
        freqs = torch.fft.rfftfreq(n_fft, d=1.0 / cls.TARGET_SAMPLE_RATE)
        band_w = torch.ones_like(freqs)
        # Strongly attenuate heavy sub-bass / kick rumble <= 95 Hz, smooth roll-on 95..150 Hz
        very_low = freqs < 95.0
        band_w[very_low] = 0.02
        low_ramp = (freqs >= 95.0) & (freqs < 150.0)
        band_w[low_ramp] = torch.clamp((freqs[low_ramp] - 95.0) / 55.0, min=0.02, max=1.0)
        # Gentle presence emphasis in 300..3600 Hz vocal intelligibility range
        pres_mask = (freqs >= 300.0) & (freqs <= 3600.0)
        band_w[pres_mask] = 1.15
        # Attenuate metallic shimmer / hi-hats above 7200 Hz
        high_mask = freqs > 7200.0
        band_w[high_mask] = torch.clamp(1.0 - (freqs[high_mask] - 7200.0) / 900.0, min=0.05, max=1.0)
        band_w = band_w.unsqueeze(1)

        if is_mono_source:
            vocal_stft = m_stft * band_w
        else:
            s_stft = torch.stft(side, n_fft=n_fft, hop_length=hop_length, window=window, return_complex=True)
            mag_m2 = (m_stft.abs() ** 2)
            mag_s2 = (s_stft.abs() ** 2)
            # Soft Wiener center-channel dominance mask
            center_mask = torch.clamp((mag_m2 - 0.90 * mag_s2) / (mag_m2 + mag_s2 + 1e-8), min=0.03, max=1.0)
            vocal_stft = m_stft * center_mask * band_w

        vocal_wave = torch.istft(
            vocal_stft,
            n_fft=n_fft,
            hop_length=hop_length,
            window=window,
            length=mid.shape[0]
        ).numpy()

        rms = float(np.sqrt(np.mean(np.square(vocal_wave))))
        peak = float(np.max(np.abs(vocal_wave))) if vocal_wave.size else 0.0

        # Normalize clearly audible vocals without amplifying noise floor on pure instrumental silences
        if peak > 0.03:
            gain = min(4.0, 0.88 / peak)
            vocal_wave = vocal_wave * gain
            rms_out = float(np.sqrt(np.mean(np.square(vocal_wave))))
        else:
            rms_out = rms

        cls._write_mono_wav16(output_vocal_path, vocal_wave, cls.TARGET_SAMPLE_RATE)

        ratio = (rms / max(orig_rms, 1e-6)) if orig_rms > 1e-5 else 1.0
        has_activity = bool(rms >= 0.008 and (is_mono_source or ratio >= 0.08))
        return {
            "backend": "torch_center_dsp",
            "rms_level": round(rms_out, 5),
            "has_vocal_activity": has_activity,
        }

    @classmethod
    def _separate_with_ffmpeg_vocal_band(cls, audio_path: str, output_vocal_path: str) -> Dict[str, Any]:
        """Native FFmpeg fallback applying center-sum + vocal frequency filterchain."""
        os.makedirs(os.path.dirname(os.path.abspath(output_vocal_path)), exist_ok=True)
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-i", audio_path,
            "-vn",
            "-af", "highpass=f=110,lowpass=f=7500,afftdn=nf=-25",
            "-ac", "1",
            "-ar", str(cls.TARGET_SAMPLE_RATE),
            "-c:a", "pcm_s16le",
            output_vocal_path
        ]
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, creationflags=creationflags)
        if res.returncode != 0 or not os.path.exists(output_vocal_path) or os.path.getsize(output_vocal_path) <= 44:
            err = res.stderr.decode("utf-8", errors="ignore")
            raise RuntimeError(f"FFmpeg vocal filter failed: {err[:250]}")

        with wave.open(output_vocal_path, "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(np.square(arr)))) if arr.size else 0.0
        return {
            "backend": "ffmpeg_vocal_band",
            "rms_level": round(rms, 5),
            "has_vocal_activity": rms >= 0.008,
        }

    @classmethod
    def _separate_with_demucs(cls, audio_path: str, output_vocal_path: str) -> Dict[str, Any]:
        """Optional Demucs neural separation when explicitly available in environment."""
        tmp_demucs_dir = tempfile.mkdtemp(prefix="demucs_out_")
        try:
            cmd = [
                "python", "-m", "demucs",
                "--two-stems", "vocals",
                "-o", tmp_demucs_dir,
                audio_path
            ]
            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=240, creationflags=creationflags)
            if res.returncode != 0:
                raise RuntimeError(res.stderr.decode("utf-8", errors="ignore")[:300])

            vocals_file = None
            for dp, _, fns in os.walk(tmp_demucs_dir):
                for fn in fns:
                    if fn.lower() == "vocals.wav":
                        vocals_file = os.path.join(dp, fn)
                        break
                if vocals_file:
                    break

            if not vocals_file or not os.path.exists(vocals_file):
                raise FileNotFoundError("Demucs did not emit vocals.wav")

            # Downmix Demucs vocals.wav cleanly to 16kHz mono WAV
            os.makedirs(os.path.dirname(os.path.abspath(output_vocal_path)), exist_ok=True)
            conv_cmd = [
                "ffmpeg", "-y", "-v", "error", "-i", vocals_file,
                "-ac", "1", "-ar", str(cls.TARGET_SAMPLE_RATE), "-c:a", "pcm_s16le", output_vocal_path
            ]
            subprocess.run(conv_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, creationflags=creationflags)
            with wave.open(output_vocal_path, "rb") as wf:
                arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
            rms = float(np.sqrt(np.mean(np.square(arr)))) if arr.size else 0.0
            return {
                "backend": "demucs",
                "rms_level": round(rms, 5),
                "has_vocal_activity": rms >= 0.008,
            }
        finally:
            shutil.rmtree(tmp_demucs_dir, ignore_errors=True)

    @classmethod
    def _cleanup_partial(cls, path: str) -> None:
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

    @classmethod
    def separate_vocals(
        cls,
        audio_path: str,
        output_vocal_path: str,
        prefer_backend: str = "auto"
    ) -> Dict[str, Any]:
        """
        Isolates human vocals from extracted source audio into `output_vocal_path`.
        Always guarantees safe fallback to `audio_path` on backend unavailability or error.
        """
        t0 = time.time()
        if not audio_path or not os.path.exists(audio_path) or os.path.getsize(audio_path) == 0:
            return {
                "success": False,
                "vocal_audio_path": audio_path,
                "backend": "original_fallback",
                "fallback_used": True,
                "elapsed_s": 0.0,
                "rms_level": 0.0,
                "has_vocal_activity": False,
                "error": "Missing or empty input audio"
            }

        backends = []
        if prefer_backend == "demucs":
            backends = [cls._separate_with_demucs, cls._separate_with_torch_dsp, cls._separate_with_ffmpeg_vocal_band]
        elif prefer_backend == "ffmpeg_vocal_band":
            backends = [cls._separate_with_ffmpeg_vocal_band]
        elif prefer_backend == "torch_center_dsp":
            backends = [cls._separate_with_torch_dsp, cls._separate_with_ffmpeg_vocal_band]
        else:
            if cls.is_demucs_available():
                backends.append(cls._separate_with_demucs)
            backends.extend([cls._separate_with_torch_dsp, cls._separate_with_ffmpeg_vocal_band])

        last_err = None
        for runner in backends:
            try:
                meta = runner(audio_path, output_vocal_path)
                if os.path.exists(output_vocal_path) and os.path.getsize(output_vocal_path) > 44:
                    elapsed = round(time.time() - t0, 3)
                    print(
                        f"🎤 [VocalSeparation] Tách vocal xong ({meta['backend']}) trong {elapsed:.2f}s "
                        f"(rms={meta['rms_level']:.4f}, vocal={meta['has_vocal_activity']})"
                    )
                    return {
                        "success": True,
                        "vocal_audio_path": output_vocal_path,
                        "backend": meta["backend"],
                        "fallback_used": False,
                        "elapsed_s": elapsed,
                        "rms_level": meta["rms_level"],
                        "has_vocal_activity": meta["has_vocal_activity"],
                    }
            except Exception as ex:
                last_err = str(ex)
                cls._cleanup_partial(output_vocal_path)
                runner_name = getattr(runner, "__name__", "vocal_backend")
                print(f"⚠️ [VocalSeparation] {runner_name} fallback ({last_err[:120]})...")

        elapsed = round(time.time() - t0, 3)
        cls._cleanup_partial(output_vocal_path)
        print(f"⚠️ [VocalSeparation] Dùng lại âm thanh gốc (fallback) sau {elapsed:.2f}s")
        return {
            "success": False,
            "vocal_audio_path": audio_path,
            "backend": "original_fallback",
            "fallback_used": True,
            "elapsed_s": elapsed,
            "rms_level": 0.0,
            "has_vocal_activity": True,
            "error": last_err or "Separation failed"
        }
