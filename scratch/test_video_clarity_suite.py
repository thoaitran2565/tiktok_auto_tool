import json
import os
import shutil
import subprocess
import sys
import tempfile
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from services.ffmpeg_encoder import FFmpegEncoderService
from services.render_pipeline import RenderPipeline, compose_full_canvas_pil
from services.slideshow_service import SlideshowService


def _create_rich_textured_photo(path: str, w: int = 720, h: int = 1280, seed_shift: int = 0):
    """Generates a deterministic textured portrait image containing fine lines, checkerboard, and gradients."""
    rng = np.random.default_rng(42 + seed_shift)
    y = np.linspace(40, 230, h, dtype=np.float32)[:, None]
    x = np.linspace(30, 220, w, dtype=np.float32)[None, :]
    r = np.clip((y * 0.7 + ((np.arange(h)[:, None] + np.arange(w)[None, :]) % 16) * 4) + seed_shift * 25, 0, 255)
    g = np.clip((x * 0.8 + (np.sin(np.arange(h)[:, None] * 0.15) * 35 + 40)), 0, 255)
    b = np.clip(255 - y * 0.5 + rng.normal(0, 12, size=(h, w)), 0, 255)
    arr = np.stack([r, g, b], axis=-1).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)
    for k in range(0, h, 80):
        draw.line([(20, k), (w - 20, k + 30)], fill=(255, 255, 255), width=2)
    img.save(path, quality=95)


def _create_dummy_audio(out_mp3: str, duration_s: float = 3.2):
    cmd = [
        'ffmpeg', '-y', '-v', 'error', '-f', 'lavfi',
        '-i', f'anullsrc=r=44100:cl=stereo:d={duration_s}',
        '-c:a', 'libmp3lame', out_mp3
    ]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, creationflags=creationflags)
    assert res.returncode == 0 and os.path.exists(out_mp3)


def _ffprobe_video_stream(mp4_path: str):
    cmd = [
        'ffprobe', '-v', 'error', '-select_streams', 'v:0',
        '-show_entries', 'stream=codec_name,width,height,bit_rate,pix_fmt,color_space',
        '-of', 'json', mp4_path
    ]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    out = subprocess.check_output(cmd, timeout=15, creationflags=creationflags).decode('utf-8')
    return json.loads(out)['streams'][0]


def _extract_frame_mae(mp4_path: str, ref_png_path: str, time_s: float) -> float:
    tmp_png = mp4_path + f".frame_{int(time_s * 100)}.png"
    cmd = ['ffmpeg', '-y', '-v', 'error', '-ss', f"{time_s:.2f}", '-i', mp4_path, '-frames:v', '1', tmp_png]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, creationflags=creationflags)
    assert res.returncode == 0 and os.path.exists(tmp_png)
    try:
        with Image.open(tmp_png) as dec, Image.open(ref_png_path) as ref:
            a = np.asarray(dec.convert("RGB"), dtype=np.float32)
            b = np.asarray(ref.convert("RGB"), dtype=np.float32)
            return float(np.mean(np.abs(a - b)))
    finally:
        if os.path.exists(tmp_png):
            os.remove(tmp_png)


def test_scenario_1_single_image_clarity_profiles():
    print("\n--- Scenario 1: Single-Image Export Clarity Across Performance Profiles ---")
    tmp = tempfile.mkdtemp(prefix="f014_s1_")
    try:
        src_img = os.path.join(tmp, "portrait_720.jpg")
        _create_rich_textured_photo(src_img, 720, 1280)
        canvas = compose_full_canvas_pil(
            image_path=src_img,
            full_lyrics="Đêm nay trời sáng trăng\nNhớ hình bóng em hiền dịu",
            logo_path="logo-text.png",
        )
        canvas_png = os.path.join(tmp, "canvas.png")
        canvas.save(canvas_png, "PNG")

        audio_mp3 = os.path.join(tmp, "audio.mp3")
        _create_dummy_audio(audio_mp3, duration_s=3.0)

        for profile in ("max_speed", "balanced"):
            out_mp4 = os.path.join(tmp, f"single_{profile}.mp4")
            with mock.patch("services.config_service.ConfigService.get_performance_profile", return_value=profile):
                FFmpegEncoderService.probe_best_encoder(force_reprobe=True, profile=profile)
                ok = FFmpegEncoderService.render_static_video(canvas_png, audio_mp3, out_mp4, duration=3.0)
            assert ok and os.path.exists(out_mp4)

            info = _ffprobe_video_stream(out_mp4)
            bitrate = int(info.get("bit_rate", 0))
            mae = _extract_frame_mae(out_mp4, canvas_png, 1.0)
            assert int(info["width"]) == 1080 and int(info["height"]) == 1920
            assert info["pix_fmt"] == "yuv420p"
            assert info.get("color_space") == "bt709", f"Expected bt709 color_space, got {info}"
            assert bitrate >= 800_000, f"[{profile}] Video bitrate too low (blur risk): {bitrate} bps"
            assert mae < 7.0, f"[{profile}] Decoded frame differs too much from crisp canvas: MAE={mae:.2f}"
            print(f"  [{profile}] codec={info['codec_name']}, bitrate={bitrate//1000} kbps, color={info['color_space']}, MAE={mae:.2f}")

        print("Scenario 1 PASSED!")
    finally:
        FFmpegEncoderService.probe_best_encoder(force_reprobe=True, profile="max_speed")
        shutil.rmtree(tmp, ignore_errors=True)


def test_scenario_2_slideshow_clarity_transitions():
    print("\n--- Scenario 2: Multi-Image Slideshow Clarity & Upscale Preservation ---")
    tmp = tempfile.mkdtemp(prefix="f014_s2_")
    try:
        imgs = []
        dims = [(640, 960), (1280, 720), (1080, 1920)]
        for i, (w, h) in enumerate(dims):
            p = os.path.join(tmp, f"slide_{i}.jpg")
            _create_rich_textured_photo(p, w, h, seed_shift=i * 3)
            imgs.append(p)

        audio_mp3 = os.path.join(tmp, "audio.mp3")
        _create_dummy_audio(audio_mp3, duration_s=3.6)

        pipeline = RenderPipeline(output_folder=tmp)
        mode, _, slide_paths, overlay_path = pipeline._generate_visual_assets(
            item_id=77,
            run_uid="clarity",
            image_path=imgs[0],
            full_lyrics="Lời bài hát sắc nét\nKhông bị mờ khi chuyển ảnh",
            has_lyrics=True,
            is_multi_image=True,
            image_paths=imgs,
        )
        assert mode == "slideshow" and len(slide_paths) == 3 and overlay_path

        out_mp4 = os.path.join(tmp, "slideshow_crisp.mp4")
        FFmpegEncoderService.probe_best_encoder(force_reprobe=True, profile="max_speed")
        ok = FFmpegEncoderService.render_slideshow_video(
            slide_canvas_paths=slide_paths,
            audio_path=audio_mp3,
            output_path=out_mp4,
            total_duration=3.6,
            overlay_path=overlay_path,
        )
        assert ok and os.path.exists(out_mp4)

        info = _ffprobe_video_stream(out_mp4)
        bitrate = int(info.get("bit_rate", 0))
        assert int(info["width"]) == 1080 and int(info["height"]) == 1920
        assert info.get("color_space") == "bt709"
        assert bitrate >= 1_200_000, f"Slideshow bitrate too low during transitions: {bitrate} bps"

        ref_slide0 = Image.open(slide_paths[0]).convert("RGBA")
        ov_img = Image.open(overlay_path).convert("RGBA")
        ref_slide0.paste(ov_img, (0, 0), mask=ov_img)
        ref0_png = os.path.join(tmp, "ref_slide0.png")
        ref_slide0.convert("RGB").save(ref0_png)

        mae0 = _extract_frame_mae(out_mp4, ref0_png, 0.25)
        assert mae0 < 7.0, f"Slideshow frame sharpness degraded: MAE={mae0:.2f}"
        print(f"  [slideshow] codec={info['codec_name']}, bitrate={bitrate//1000} kbps, color={info['color_space']}, MAE_t0={mae0:.2f}")
        print("Scenario 2 PASSED!")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_scenario_3_software_libx264_fallback_clarity():
    print("\n--- Scenario 3: Crisp libx264 Software Fallback Parity ---")
    tmp = tempfile.mkdtemp(prefix="f014_s3_")
    try:
        src_img = os.path.join(tmp, "small_src.jpg")
        _create_rich_textured_photo(src_img, 540, 960, seed_shift=2)
        canvas = compose_full_canvas_pil(src_img, full_lyrics="Kiểm tra fallback libx264", logo_path="")
        canvas_png = os.path.join(tmp, "canvas_x264.png")
        canvas.save(canvas_png, "PNG")

        audio_mp3 = os.path.join(tmp, "audio.mp3")
        _create_dummy_audio(audio_mp3, duration_s=2.5)

        out_mp4 = os.path.join(tmp, "fallback_x264.mp4")
        ok = FFmpegEncoderService.render_static_video(
            canvas_png, audio_mp3, out_mp4, duration=2.5, encoder_override="libx264"
        )
        assert ok and os.path.exists(out_mp4)

        info = _ffprobe_video_stream(out_mp4)
        bitrate = int(info.get("bit_rate", 0))
        mae = _extract_frame_mae(out_mp4, canvas_png, 0.8)
        assert info["codec_name"] == "h264"
        assert info.get("color_space") == "bt709"
        assert bitrate >= 800_000, f"Fallback libx264 bitrate too low: {bitrate}"
        assert mae < 5.0, f"Fallback libx264 frame blurred: MAE={mae:.2f}"
        print(f"  [libx264 fallback] bitrate={bitrate//1000} kbps, MAE={mae:.2f}")
        print("Scenario 3 PASSED!")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    test_scenario_1_single_image_clarity_profiles()
    test_scenario_2_slideshow_clarity_transitions()
    test_scenario_3_software_libx264_fallback_clarity()
    print("\nALL FEATURE 014 VIDEO CLARITY E2E SCENARIOS PASSED!")
