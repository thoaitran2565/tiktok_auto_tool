import os
import sys
import glob
import math
import wave
import shutil
import subprocess
import tempfile
from unittest import mock
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import app as flask_app_mod
from services.vocal_separation_service import VocalSeparationService
from services.render_pipeline import RenderPipeline
from services.progress_manager import progress_manager, DEFAULT_STAGES


def _write_stereo_wav(path: str, left: np.ndarray, right: np.ndarray, sr: int = 16000):
    stereo = np.stack([np.clip(left, -1.0, 1.0), np.clip(right, -1.0, 1.0)], axis=1)
    pcm = (stereo * 32767.0).astype(np.int16)
    with wave.open(path, 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _create_dummy_video_with_audio(wav_path: str, out_mp4: str):
    cmd = [
        'ffmpeg', '-y', '-v', 'error',
        '-f', 'lavfi', '-i', 'color=c=black:s=320x240:r=24:d=2.5',
        '-i', wav_path,
        '-shortest', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac',
        out_mp4
    ]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, creationflags=creationflags)
    assert res.returncode == 0 and os.path.exists(out_mp4), f"Failed creating test video: {res.stderr}"


def test_scenario_1_center_vocal_isolation():
    print("\n--- Scenario 1: Stereo Center-Vocal Isolation vs Accompaniment ---")
    tmp = tempfile.mkdtemp(prefix="f013_s1_")
    try:
        sr = 16000
        t = np.linspace(0, 2.5, int(sr * 2.5), endpoint=False, dtype=np.float32)
        # Center vocal (1000 Hz) + stereo side accompaniment (440 Hz out of phase + 80 Hz sub-bass)
        vocal_center = 0.35 * np.sin(2 * np.pi * 1000.0 * t)
        side_inst = 0.40 * np.sin(2 * np.pi * 440.0 * t)
        sub_bass = 0.35 * np.sin(2 * np.pi * 80.0 * t)

        left = vocal_center + side_inst + sub_bass
        right = vocal_center - side_inst + sub_bass
        mixed_wav = os.path.join(tmp, "mixed.wav")
        vocal_wav = os.path.join(tmp, "out_vocal.wav")
        _write_stereo_wav(mixed_wav, left, right, sr=sr)

        res = VocalSeparationService.separate_vocals(mixed_wav, vocal_wav)
        assert res["success"] is True, f"Expected separation success: {res}"
        assert res["fallback_used"] is False
        assert res["has_vocal_activity"] is True
        assert os.path.exists(vocal_wav) and os.path.getsize(vocal_wav) > 44

        with wave.open(vocal_wav, 'rb') as wf:
            assert wf.getnchannels() == 1 and wf.getframerate() == 16000
            arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

        spectrum = np.abs(np.fft.rfft(arr))
        freqs = np.fft.rfftfreq(len(arr), d=1.0 / sr)
        e_1000 = float(np.max(spectrum[(freqs >= 980) & (freqs <= 1020)]))
        e_440 = float(np.max(spectrum[(freqs >= 420) & (freqs <= 460)]))
        e_80 = float(np.max(spectrum[(freqs >= 60) & (freqs <= 100)]))

        ratio_vs_bass_db = 20.0 * math.log10(max(e_1000, 1e-6) / max(e_80, 1e-6))
        ratio_vs_side_db = 20.0 * math.log10(max(e_1000, 1e-6) / max(e_440, 1e-6))
        assert ratio_vs_bass_db >= 10.0, f"Sub-bass not sufficiently suppressed: {ratio_vs_bass_db:.1f} dB"
        assert ratio_vs_side_db >= 12.0, f"Stereo side not sufficiently suppressed: {ratio_vs_side_db:.1f} dB"

        print(f"Scenario 1 PASSED! (1000Hz vs 80Hz=+{ratio_vs_bass_db:.1f}dB, vs 440Hz=+{ratio_vs_side_db:.1f}dB)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_scenario_2_pipeline_routing_and_temp_hygiene():
    print("\n--- Scenario 2: Pipeline Routing, Original Audio Retention & Temp Cleanup ---")
    tmp = tempfile.mkdtemp(prefix="f013_s2_")
    try:
        sr = 16000
        t = np.linspace(0, 2.5, int(sr * 2.5), endpoint=False, dtype=np.float32)
        voc = 0.35 * np.sin(2 * np.pi * 1000.0 * t)
        side = 0.35 * np.sin(2 * np.pi * 440.0 * t)
        mixed_wav = os.path.join(tmp, "mixed.wav")
        _write_stereo_wav(mixed_wav, voc + side, voc - side, sr=sr)

        src_dir = os.path.join(tmp, "src")
        out_dir = os.path.join(tmp, "outputs")
        os.makedirs(src_dir, exist_ok=True)
        vid_path = os.path.join(src_dir, "song.mp4")
        img_path = os.path.join(src_dir, "bg.jpg")
        _create_dummy_video_with_audio(mixed_wav, vid_path)
        Image.new("RGB", (540, 960), (40, 80, 140)).save(img_path)

        pipeline = RenderPipeline(output_folder=out_dir)
        captured_transcribe_inputs = []
        captured_mux_audio_inputs = []

        def fake_transcribe(media_path):
            captured_transcribe_inputs.append(media_path)
            return "Đêm nay trăng sáng quá\nChợt nhớ dáng em hiền"

        from services.ffmpeg_encoder import FFmpegEncoderService
        orig_render_static = FFmpegEncoderService.render_static_video

        def spy_render_static(canvas_path, audio_path, output_path, duration, fps=24, encoder_override=None):
            captured_mux_audio_inputs.append(audio_path)
            return orig_render_static(canvas_path, audio_path, output_path, duration, fps, encoder_override)

        progress_manager.init_item(101, "song.mp4", 10.0)
        assert len(DEFAULT_STAGES) == 7 and any(s["id"] == "vocal_separation" for s in DEFAULT_STAGES)

        with mock.patch("services.render_pipeline.extract_raw_lyrics", side_effect=fake_transcribe), \
             mock.patch("services.render_pipeline.refine_lyrics_hybrid", return_value={
                 "full_lyrics": "Đêm nay trăng sáng quá\nChợt nhớ dáng em hiền",
                 "lyric_source": "Code",
                 "quality_tier": "standard",
                 "quality_report": {"is_acceptable": True},
                 "has_lyrics": True,
             }), \
             mock.patch("services.render_pipeline.save_video_db"), \
             mock.patch("services.ffmpeg_encoder.FFmpegEncoderService.render_static_video", side_effect=spy_render_static):
            res = pipeline.render(101, vid_path, img_path)

        assert res["success"] is True, f"Render failed: {res}"
        assert "vocal_separation" in res["stage_durations"]
        assert len(captured_transcribe_inputs) == 1
        assert "temp_vocal_" in os.path.basename(captured_transcribe_inputs[0]) and captured_transcribe_inputs[0].endswith(".wav")
        assert len(captured_mux_audio_inputs) == 1
        assert "temp_audio_" in os.path.basename(captured_mux_audio_inputs[0]) and captured_mux_audio_inputs[0].endswith(".mp3")

        # Verify zero residual files left in outputs/temp/
        leftover = os.listdir(pipeline.temp_folder)
        assert not leftover, f"Temp folder not clean after render: {leftover}"

        # Verify pre-fetch + cancellation also cleans temp_vocal_* cleanly
        vid_pf = os.path.join(src_dir, "song_pf.mp4")
        _create_dummy_video_with_audio(mixed_wav, vid_pf)
        with mock.patch("services.render_pipeline.extract_raw_lyrics", side_effect=fake_transcribe), \
             mock.patch("services.render_pipeline.refine_lyrics_hybrid", return_value={
                 "full_lyrics": "Một hai ba bốn\nNăm sáu bảy tám",
                 "lyric_source": "Code",
                 "quality_tier": "standard",
                 "quality_report": {"is_acceptable": True},
                 "has_lyrics": True,
             }):
            pf = pipeline.pre_fetch_item(102, vid_pf, img_path)
            assert pf["status"] == "ready"
            assert "temp_vocal_path" in pf and os.path.exists(pf["temp_vocal_path"])
            pipeline.clear_prefetch(102)
            assert not os.listdir(pipeline.temp_folder), "Prefetch cancellation leaked temp files!"

        print("Scenario 2 PASSED!")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_scenario_3_graceful_fallback_on_error():
    print("\n--- Scenario 3: Graceful Fallback to Original Audio on Separation Failure ---")
    tmp = tempfile.mkdtemp(prefix="f013_s3_")
    try:
        sr = 16000
        t = np.linspace(0, 2.0, int(sr * 2.0), endpoint=False, dtype=np.float32)
        sig = 0.3 * np.sin(2 * np.pi * 800.0 * t)
        in_wav = os.path.join(tmp, "orig.wav")
        out_vocal = os.path.join(tmp, "bad_vocal.wav")
        _write_stereo_wav(in_wav, sig, sig, sr=sr)

        with mock.patch.object(VocalSeparationService, "is_demucs_available", return_value=False), \
             mock.patch.object(VocalSeparationService, "_separate_with_torch_dsp", side_effect=RuntimeError("DSP err")), \
             mock.patch.object(VocalSeparationService, "_separate_with_ffmpeg_vocal_band", side_effect=RuntimeError("FFmpeg err")):
            res = VocalSeparationService.separate_vocals(in_wav, out_vocal)

        assert res["success"] is False
        assert res["fallback_used"] is True
        assert res["backend"] == "original_fallback"
        assert res["vocal_audio_path"] == in_wav
        assert not os.path.exists(out_vocal), "Partial output should be cleaned on fallback"

        print("Scenario 3 PASSED!")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_scenario_4_instrumental_and_test_lyrics_api():
    print("\n--- Scenario 4: Pure Instrumental Detection & /api/test-lyrics Integration ---")
    tmp = tempfile.mkdtemp(prefix="f013_s4_")
    try:
        sr = 16000
        t = np.linspace(0, 2.5, int(sr * 2.5), endpoint=False, dtype=np.float32)
        # Pure stereo accompaniment + 75 Hz bass, zero center vocal
        side = 0.45 * np.sin(2 * np.pi * 520.0 * t)
        bass = 0.40 * np.sin(2 * np.pi * 75.0 * t)
        inst_wav = os.path.join(tmp, "instrumental.wav")
        inst_vocal = os.path.join(tmp, "inst_vocal.wav")
        _write_stereo_wav(inst_wav, side + bass, -side + bass, sr=sr)

        sep = VocalSeparationService.separate_vocals(inst_wav, inst_vocal)
        assert sep["success"] is True
        assert sep["has_vocal_activity"] is False, f"Expected no vocal activity on pure instrumental: {sep}"

        # Also test /api/test-lyrics HTTP endpoint
        vid_path = os.path.join(tmp, "test_inst.mp4")
        _create_dummy_video_with_audio(inst_wav, vid_path)

        orig_temp_dir = flask_app_mod.app.config["OUTPUT_TEMP_FOLDER"]
        temp_sub = os.path.join(tmp, "flask_temp")
        os.makedirs(temp_sub, exist_ok=True)
        flask_app_mod.app.config["OUTPUT_TEMP_FOLDER"] = temp_sub
        client = flask_app_mod.app.test_client()
        seen_paths = []
        try:
            with mock.patch("app.extract_raw_lyrics", side_effect=lambda p: (seen_paths.append(p), "")[1]):
                resp = client.post("/api/test-lyrics", json={"id": 7, "video_path": vid_path})
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["success"] is True
            assert "vocal_backend" in data and "vocal_separation_s" in data and "vocal_fallback" in data
            assert len(seen_paths) == 1 and "temp_test_vocal_" in os.path.basename(seen_paths[0])
            assert data["has_lyrics"] is False
            assert data["first_line"].startswith("Cuộc sống chill ")
            assert not os.listdir(temp_sub), f"Test temp folder leaked files: {os.listdir(temp_sub)}"
        finally:
            flask_app_mod.app.config["OUTPUT_TEMP_FOLDER"] = orig_temp_dir

        print("Scenario 4 PASSED!")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    test_scenario_1_center_vocal_isolation()
    test_scenario_2_pipeline_routing_and_temp_hygiene()
    test_scenario_3_graceful_fallback_on_error()
    test_scenario_4_instrumental_and_test_lyrics_api()
    print("\nALL FEATURE 013 VOCAL SEPARATION E2E SCENARIOS PASSED!")
