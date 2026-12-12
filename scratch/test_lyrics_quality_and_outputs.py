import os
import sys
import json
import shutil
import tempfile
import unittest.mock as mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import numpy as np
from PIL import Image, ImageDraw
from moviepy import ColorClip, AudioClip

from services.extract_lyrics import (
    strip_promo_chatter,
    format_lyrics_by_code,
    evaluate_lyrics_quality,
    refine_lyrics_hybrid,
)
from services.render_pipeline import (
    create_lyrics_image_pil,
    compose_full_canvas_pil,
    _compute_lyric_pos_y,
    RenderPipeline,
)
import services.render_pipeline as rp_mod
import services.image_bookmark_service as bm_mod
from app import app


def make_dummy_video_with_audio(out_path: str, duration: float = 1.5):
    def make_frame(t):
        # 440Hz sine wave stereo audio
        freq = 440.0
        val = 0.2 * np.sin(2.0 * np.pi * freq * t)
        return np.column_stack([val, val])

    audio = AudioClip(make_frame, duration=duration, fps=44100)
    clip = ColorClip(size=(320, 240), color=(30, 40, 60)).with_duration(duration).with_audio(audio)
    clip.write_videofile(out_path, fps=12, codec="libx264", audio_codec="aac", logger=None)
    clip.close()
    audio.close()


def run_tests():
    tmp_root = tempfile.mkdtemp(prefix="lyrics_q_test_")
    tmp_out = os.path.join(tmp_root, "outputs")
    tmp_db = os.path.join(tmp_root, "videos_db.json")
    tmp_bm = os.path.join(tmp_root, "bookmarks.json")
    tmp_img = os.path.join(tmp_root, "bg.jpg")

    with Image.new("RGB", (800, 1000), color=(100, 120, 140)) as im:
        im.save(tmp_img)

    orig_db_file = rp_mod.VIDEOS_DB_FILE
    orig_bm_file = bm_mod.DEFAULT_BOOKMARK_FILE
    rp_mod.VIDEOS_DB_FILE = tmp_db
    bm_mod.DEFAULT_BOOKMARK_FILE = tmp_bm

    try:
        # ------------------------------------------------------------------
        # Scenario 1: Pixel Word Wrapping + 80% Max Height Cap + Logo Clear
        # ------------------------------------------------------------------
        print("--- Scenario 1: Word Wrap & 80% Vertical Height Cap ---")
        long_single_line = (
            "Đêm nay em nhớ anh thật nhiều em ngước lên hỏi sao trên trời "
            "vì sao hai ta phải chia lìa nhau giữa cơn mưa lạnh giá kéo dài mãi không thôi "
            "mà lòng vẫn cứ thương nhớ bóng dáng ngày xưa ấy"
        )
        assert "\n" not in long_single_line
        pil_wrapped = create_lyrics_image_pil(long_single_line, img_width=1080, target_height=1920, font_size=30)
        assert pil_wrapped.size[0] == 1080
        # Height must exceed a 1-line height (~95px) proving wrapping occurred!
        assert pil_wrapped.size[1] > 140, f"Expected wrapped multi-line height > 140, got {pil_wrapped.size[1]}"
        assert pil_wrapped.size[1] <= int(1920 * 0.80), f"Height exceeded 80% cap: {pil_wrapped.size[1]}"

        # Unbroken non-spaced token test
        unbroken = "A" * 120
        pil_unbroken = create_lyrics_image_pil(unbroken, img_width=1080, target_height=1920, font_size=30)
        assert pil_unbroken.size[1] > 120, "Unbroken token did not character-wrap across lines!"

        # Ultra-long 60-line lyrics test -> strictly <= 80% height (1536px) & logo clearance
        mega_lyrics = "\n".join([f"Dòng lời bài hát thứ {i + 1} ngân vang giữa đêm thâu" for i in range(60)])
        pil_mega = create_lyrics_image_pil(mega_lyrics, img_width=1080, target_height=1920, font_size=30)
        assert pil_mega.size[1] <= 1536, f"Expected height <= 1536px (80%), got {pil_mega.size[1]}"
        pos_y = _compute_lyric_pos_y(1920, pil_mega.size[1])
        assert pos_y >= 360 and pos_y + pil_mega.size[1] <= 1920, f"Unsafe pos_y={pos_y} for h={pil_mega.size[1]}"

        composed = compose_full_canvas_pil(tmp_img, full_lyrics=mega_lyrics)
        assert composed.size == (1080, 1920)
        print(f"Scenario 1 PASSED! (wrapped_h={pil_wrapped.size[1]}px, mega_h={pil_mega.size[1]}px <= 1536px, pos_y={pos_y})")

        # ------------------------------------------------------------------
        # Scenario 2: Quality Evaluator & Pure-Code Formatter Fallback
        # ------------------------------------------------------------------
        print("\n--- Scenario 2: Quality Evaluator & Code Formatter ---")
        # Single-line crammed API response -> rejected
        ev_crammed = evaluate_lyrics_quality(long_single_line, long_single_line)
        assert ev_crammed["is_acceptable"] is False and "single_line_crammed" in ev_crammed["reasons"]

        # Too short snippet -> tier substandard
        ev_short = evaluate_lyrics_quality("Alo alo", "Alo alo")
        assert ev_short["is_acceptable"] is False and ev_short["tier"] == "substandard"

        # Clean formatted text -> accepted standard
        clean_sample = "Đêm nay em nhớ anh nhiều\nEm ngước lên hỏi sao trời\nVì sao hai ta xa nhau\nGiữ mãi kỷ niệm ban đầu"
        ev_clean = evaluate_lyrics_quality(clean_sample, clean_sample)
        assert ev_clean["is_acceptable"] is True and ev_clean["tier"] == "standard"

        # Promo stripping + code formatting
        raw_with_promo = "Hãy subscribe cho kênh Ghiền Mì Gõ để không bỏ lỡ những video hấp dẫn. " + long_single_line
        code_formatted = format_lyrics_by_code(raw_with_promo)
        assert "subscribe" not in code_formatted.lower() and "ghiền mì gõ" not in code_formatted.lower()
        code_lines = [l for l in code_formatted.split("\n") if l.strip()]
        assert len(code_lines) >= 3, f"Expected >= 3 lines from format_lyrics_by_code, got {code_lines}"
        assert all(len(l) <= 50 for l in code_lines), f"Line exceeded length cap: {code_lines}"

        # Hybrid fallback when Gemini fails / times out
        with mock.patch("services.extract_lyrics._call_gemini_api", return_value=("", False)):
            res_code = refine_lyrics_hybrid(raw_with_promo)
            assert res_code["lyric_source"] == "Code"
            assert res_code["quality_tier"] == "standard"
            assert res_code["has_lyrics"] is True

        # Hybrid fallback when Gemini returns single-line crammed output
        with mock.patch("services.extract_lyrics._call_gemini_api", return_value=(long_single_line, True)):
            res_rejected = refine_lyrics_hybrid(long_single_line)
            assert res_rejected["lyric_source"] == "Code", "Should reject single-line AI output and switch to Code!"
            assert res_rejected["quality_tier"] == "standard"

        # Pure promo text -> becomes no_lyrics cleanly
        with mock.patch("services.extract_lyrics._call_gemini_api", return_value=("", False)):
            res_promo = refine_lyrics_hybrid("Hãy subscribe cho kênh La La School để nhận các video mới.")
            assert res_promo["quality_tier"] == "no_lyrics" and res_promo["has_lyrics"] is False

        print("Scenario 2 PASSED!")

        # ------------------------------------------------------------------
        # Scenario 3 & 4: Prefetch file_prefix Fix, outputs/temp/, & Subfolders
        # ------------------------------------------------------------------
        print("\n--- Scenario 3 & 4: Pipeline Prefetch, Temp Isolation & Quality Routing ---")
        pipeline = RenderPipeline(output_folder=tmp_out)
        for sub in ("standard", "substandard", "no-lyrics", "temp"):
            assert os.path.isdir(os.path.join(tmp_out, sub)), f"Missing subfolder {sub}"

        # Case A: Pre-fetched pipelined render with standard lyrics (Code fallback)
        vid_a = os.path.join(tmp_root, "src_standard.mp4")
        make_dummy_video_with_audio(vid_a, duration=1.5)
        with mock.patch("services.render_pipeline.extract_raw_lyrics", return_value=long_single_line), \
             mock.patch("services.extract_lyrics._call_gemini_api", return_value=("", False)):
            art = pipeline.pre_fetch_item(0, vid_a, tmp_img)
            assert art["status"] == "ready"
            assert "file_prefix" in art and art["file_prefix"]
            assert os.path.dirname(art["temp_audio_path"]) == pipeline.temp_folder

            out_a = pipeline.render(0, vid_a, tmp_img)
            assert out_a["success"] is True, f"Prefetch render failed: {out_a}"
            assert out_a["output_folder"] == "outputs/standard"
            assert out_a["quality_tier"] == "standard"
            assert out_a["lyric_source"] == "Code"
            assert os.path.exists(out_a["output_path"])
            assert "standard" in out_a["output_path"]

        # Case B: Substandard short speech -> outputs/substandard/
        vid_b = os.path.join(tmp_root, "src_substandard.mp4")
        make_dummy_video_with_audio(vid_b, duration=1.2)
        with mock.patch("services.render_pipeline.extract_raw_lyrics", return_value="Alo một hai"), \
             mock.patch("services.extract_lyrics._call_gemini_api", return_value=("", False)):
            out_b = pipeline.render(1, vid_b, tmp_img)
            assert out_b["success"] is True
            assert out_b["output_folder"] == "outputs/substandard"
            assert out_b["quality_tier"] == "substandard"
            assert os.path.exists(out_b["output_path"])

        # Case C: Empty / instrumental audio -> outputs/no-lyrics/Cuộc sống chill [ts].mp4
        vid_c = os.path.join(tmp_root, "src_nolyrics.mp4")
        make_dummy_video_with_audio(vid_c, duration=1.2)
        with mock.patch("services.render_pipeline.extract_raw_lyrics", return_value=""):
            out_c = pipeline.render(2, vid_c, tmp_img)
            assert out_c["success"] is True
            assert out_c["output_folder"] == "outputs/no-lyrics"
            assert out_c["quality_tier"] == "no_lyrics"
            assert out_c["output_file"].startswith("Cuộc sống chill ")
            assert os.path.exists(out_c["output_path"])

        # Verify temp folder is spotless after all renders & root outputs has NO loose files!
        temp_leftovers = os.listdir(pipeline.temp_folder)
        assert len(temp_leftovers) == 0, f"Temp folder had leftovers: {temp_leftovers}"
        top_level_files = [f for f in os.listdir(tmp_out) if os.path.isfile(os.path.join(tmp_out, f))]
        assert len(top_level_files) == 0, f"Loose files in top-level outputs: {top_level_files}"

        # Verify HTTP serving & nested download routes via Flask test client
        client = app.test_client()
        with mock.patch.dict(app.config, {"OUTPUT_FOLDER": tmp_out}):
            rel_std = os.path.basename(out_a["output_path"])
            play_res = client.get(f"/outputs/standard/{rel_std}")
            assert play_res.status_code == 200
            play_res.close()
            dl_res = client.get(f"/download/standard/{rel_std}")
            assert dl_res.status_code == 200
            dl_res.close()

        print("Scenario 3 & 4 PASSED!")
        print("\nALL 4 QUALITY & OUTPUT STRUCTURE E2E SCENARIOS PASSED!")
    finally:
        rp_mod.VIDEOS_DB_FILE = orig_db_file
        bm_mod.DEFAULT_BOOKMARK_FILE = orig_bm_file
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    run_tests()
