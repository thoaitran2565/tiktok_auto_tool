import os
import sys
import json
import shutil
import struct
import subprocess
import tempfile
import unicodedata
from unittest import mock
from PIL import Image

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import app as flask_app_mod
from services.config_service import ConfigService
from services.extract_lyrics import format_lyrics_by_code
from services.ffmpeg_encoder import FFmpegEncoderService
from services.queue_service import QueueService
from services.render_pipeline import RenderPipeline


def _read_mp4_top_atoms(mp4_path: str):
    atoms = []
    size = os.path.getsize(mp4_path)
    with open(mp4_path, 'rb') as f:
        pos = 0
        while pos + 8 <= size:
            f.seek(pos)
            header = f.read(8)
            if len(header) < 8:
                break
            atom_size, atom_type = struct.unpack('>I4s', header)
            atoms.append(atom_type.decode('ascii', errors='ignore'))
            if atom_size < 8:
                break
            pos += atom_size
    return atoms


def _extract_frame(mp4_path: str, time_s: float, out_png: str):
    cmd = [
        'ffmpeg', '-y', '-ss', f"{time_s:.2f}", '-i', mp4_path,
        '-frames:v', '1', out_png
    ]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, creationflags=creationflags)
    assert res.returncode == 0 and os.path.exists(out_png), f"Failed extracting frame at {time_s}s"


def _create_dummy_audio(out_mp3: str, duration_s: float = 3.5):
    cmd = [
        'ffmpeg', '-y', '-f', 'lavfi', '-i', f'anullsrc=r=44100:cl=stereo:d={duration_s}',
        '-c:a', 'libmp3lame', out_mp3
    ]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, creationflags=creationflags)
    assert res.returncode == 0 and os.path.exists(out_mp3), "Failed generating dummy audio"


def test_scenario_1_slideshow_fixed_lyrics_and_faststart():
    print("\n--- Scenario 1: Fixed Slideshow Lyrics Overlay & Faststart Encoding ---")
    tmp_dir = tempfile.mkdtemp(prefix="f012_s1_")
    try:
        img_paths = []
        colors = [(210, 30, 30), (30, 190, 40), (30, 60, 220)]
        for i, c in enumerate(colors):
            p = os.path.join(tmp_dir, f"bg_{i}.png")
            Image.new("RGB", (720, 1280), c).save(p)
            img_paths.append(p)

        audio_path = os.path.join(tmp_dir, "silence.mp3")
        _create_dummy_audio(audio_path, duration_s=3.6)

        pipeline = RenderPipeline(output_folder=tmp_dir)
        lyrics = "Hôm nay trời nhiều mây\nChợt nhớ em thật nhiều"
        mode, _, slide_paths, overlay_path = pipeline._generate_visual_assets(
            item_id=99,
            run_uid="t012",
            image_path=img_paths[0],
            full_lyrics=lyrics,
            has_lyrics=True,
            is_multi_image=True,
            image_paths=img_paths,
        )

        assert mode == "slideshow"
        assert len(slide_paths) == 3
        assert overlay_path and os.path.exists(overlay_path)

        # Verify background slides contain NO baked-in white text pixels (max brightness ~ 0.8 * 220 = 176)
        with Image.open(slide_paths[0]) as s0:
            center_crop = s0.crop((100, 700, 980, 1200))
            extrema = center_crop.getextrema()
            assert all(hi < 210 for (_, hi) in extrema), f"Slide should NOT contain bright white lyrics: {extrema}"

        # Verify overlay PNG IS transparent outside lyrics/logo and HAS bright lyrics pixels inside
        with Image.open(overlay_path) as ov:
            assert ov.mode == "RGBA" and ov.size == (1080, 1920)
            alpha = ov.split()[3]
            assert alpha.getpixel((10, 10)) == 0, "Top-left background should remain transparent"
            assert alpha.getextrema()[1] > 200, "Overlay must contain opaque lyrics/logo text"

        out_mp4 = os.path.join(tmp_dir, "slideshow_fixed_lyrics.mp4")
        ok = FFmpegEncoderService.render_slideshow_video(
            slide_canvas_paths=slide_paths,
            audio_path=audio_path,
            output_path=out_mp4,
            total_duration=3.6,
            overlay_path=overlay_path,
        )
        assert ok and os.path.exists(out_mp4) and os.path.getsize(out_mp4) > 0

        # Verify -movflags +faststart placed moov atom BEFORE mdat
        atoms = _read_mp4_top_atoms(out_mp4)
        assert "moov" in atoms and "mdat" in atoms, f"Unexpected MP4 atoms: {atoms}"
        assert atoms.index("moov") < atoms.index("mdat"), f"Expected faststart moov before mdat, got {atoms}"

        # Verify frames at t=0.2s (Red bg) vs t=2.9s (Blue bg): background changes, lyrics pixels stay stationary
        f1 = os.path.join(tmp_dir, "f1.png")
        f2 = os.path.join(tmp_dir, "f2.png")
        _extract_frame(out_mp4, 0.2, f1)
        _extract_frame(out_mp4, 2.9, f2)
        with Image.open(f1) as im1, Image.open(f2) as im2:
            # Top-left background changed from reddish to bluish
            p1 = im1.getpixel((40, 40))
            p2 = im2.getpixel((40, 40))
            assert p1[0] > p1[2] + 60, f"Expected red slide at 0.2s, got {p1}"
            assert p2[2] > p2[0] + 60, f"Expected blue slide at 2.9s, got {p2}"

            # Count coordinates of bright white text pixels (>225 across R,G,B) in central lyric band
            def bright_coords(im):
                coords = set()
                w, h = im.size
                px = im.load()
                for y in range(600, 1400, 2):
                    for x in range(150, 930, 2):
                        r, g, b = px[x, y][:3]
                        if r > 225 and g > 225 and b > 225:
                            coords.add((x, y))
                return coords

            c1 = bright_coords(im1)
            c2 = bright_coords(im2)
            assert len(c1) > 50 and len(c2) > 50, "Lyrics text should be clearly visible on both frames"
            overlap = len(c1 & c2) / max(1, min(len(c1), len(c2)))
            assert overlap > 0.90, f"Lyrics pixels drifted instead of staying fixed! overlap={overlap:.2f}"

        print("Scenario 1 PASSED! (moov before mdat, fixed lyrics overlap={:.1%})".format(overlap))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_scenario_2_batch_multi_image_toggle_and_persistence():
    print("\n--- Scenario 2: Batch Multi-Image Toggle, Persistence & Zero Duplicates ---")
    tmp_dir = tempfile.mkdtemp(prefix="f012_s2_")
    orig_cfg = ConfigService.load_config()
    orig_session = (QueueService.get_session_folders(), QueueService.get_queue())
    try:
        img_dir = os.path.join(tmp_dir, "images")
        vid_dir = os.path.join(tmp_dir, "videos")
        os.makedirs(img_dir)
        os.makedirs(vid_dir)

        for i in range(25):
            Image.new("RGB", (64, 64), (i * 9 % 255, 80, 120)).save(os.path.join(img_dir, f"pic_{i:02d}.jpg"))
        for j in range(2):
            with open(os.path.join(vid_dir, f"clip_{j}.mp4"), "wb") as f:
                f.write(b"fakevideo" * 100)

        ConfigService.set_multi_image_default(False)
        client = flask_app_mod.app.test_client()

        with mock.patch("services.image_bookmark_service.ImageBookmarkService.get_used_images", return_value=set()):
            res_scan = client.post("/api/load-folders", json={"image_folder": img_dir, "video_folder": vid_dir})
            assert res_scan.status_code == 200
            d_scan = res_scan.get_json()
            assert d_scan["success"] is True
            assert d_scan["multi_image_default"] is False
            assert all(item["is_multi_image"] is False for item in d_scan["queue"])

            res_on = client.post("/api/toggle-multi-image-all", json={"enabled": True})
            assert res_on.status_code == 200
            d_on = res_on.get_json()
            assert d_on["success"] is True
            assert d_on["multi_image_default"] is True
            assert d_on["updated_count"] == 2
            assert ConfigService.get_multi_image_default() is True

            q0, q1 = d_on["queue"]
            assert q0["is_multi_image"] is True and q1["is_multi_image"] is True
            assert len(q0["image_list"]) == 10 and len(q1["image_list"]) == 10
            assert set(q0["image_list"]).isdisjoint(set(q1["image_list"])), "Duplicate images found across queued items!"

            # Rescan simulates reopening tool and checks auto-apply of saved setting
            res_rescan = client.post("/api/load-folders", json={"image_folder": img_dir, "video_folder": vid_dir})
            d_rescan = res_rescan.get_json()
            assert d_rescan["multi_image_default"] is True
            assert all(item["is_multi_image"] is True and len(item["image_list"]) == 10 for item in d_rescan["queue"])

            # Single-item override OFF stays supported alongside batch toggle
            res_single_off = client.post("/api/toggle-multi-image", json={"id": 0, "enabled": False})
            assert res_single_off.status_code == 200
            assert res_single_off.get_json()["is_multi_image"] is False

            # Batch OFF restores single images cleanly
            res_off = client.post("/api/toggle-multi-image-all", json={"enabled": False})
            assert res_off.status_code == 200
            d_off = res_off.get_json()
            assert d_off["multi_image_default"] is False
            assert ConfigService.get_multi_image_default() is False
            assert all(item["is_multi_image"] is False and len(item["image_list"]) == 0 for item in d_off["queue"])

        print("Scenario 2 PASSED!")
    finally:
        ConfigService.save_config(
            orig_cfg.get("image_folder", ""),
            orig_cfg.get("video_folder", ""),
            performance_profile=orig_cfg.get("performance_profile"),
            multi_image_default=orig_cfg.get("multi_image_default", False),
        )
        QueueService.set_session_folders(*orig_session[0])
        with QueueService._lock:
            QueueService._session_data["queue"] = orig_session[1]
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_scenario_3_capitalization_lyric_formatter():
    print("\n--- Scenario 3: Capitalization-Aware Code Lyric Formatting ---")
    case1 = format_lyrics_by_code("Hôm nay trời nhiều mây Chợt nhớ em thật nhiều Đêm nay anh cô đơn")
    lines1 = [ln for ln in case1.split("\n") if ln.strip()]
    assert lines1 == [
        "Hôm nay trời nhiều mây",
        "Chợt nhớ em thật nhiều",
        "Đêm nay anh cô đơn",
    ], f"Unexpected case1 lines: {lines1}"

    case2 = format_lyrics_by_code("EM ƠI HÃY QUAY VỀ ĐÂY")
    lines2 = [ln for ln in case2.split("\n") if ln.strip()]
    assert len(lines2) == 1, f"All-caps text must not over-split into single-word lines: {lines2}"

    case3 = format_lyrics_by_code("Chiều nay anh qua Hà Nội Nhớ ánh mắt em cười")
    lines3 = [ln for ln in case3.split("\n") if ln.strip()]
    assert lines3 == [
        "Chiều nay anh qua Hà Nội",
        "Nhớ ánh mắt em cười",
    ], f"Proper noun should remain unbroken: {lines3}"

    case4 = format_lyrics_by_code("Mà trời mưa rơi Nhưng ngày em không")
    lines4 = [ln for ln in case4.split("\n") if ln.strip()]
    assert lines4 == [
        "Mà trời mưa rơi",
        "Nhưng ngày em không",
    ], f"Unexpected case4 lines: {lines4}"

    print("Scenario 3 PASSED!")


def test_scenario_4_test_hub_and_playback_db_routes():
    print("\n--- Scenario 4: Test Hub Routing, Unicode/Range Playback & DB file_exists ---")
    client = flask_app_mod.app.test_client()

    r_home = client.get("/")
    r_manage = client.get("/manage")
    r_hub = client.get("/test")
    r_lyrics = client.get("/test/lyrics")

    assert r_home.status_code == 200 and r_manage.status_code == 200
    assert r_hub.status_code == 200 and r_lyrics.status_code == 200

    home_html = r_home.get_data(as_text=True)
    manage_html = r_manage.get_data(as_text=True)
    hub_html = r_hub.get_data(as_text=True)
    lyrics_html = r_lyrics.get_data(as_text=True)

    assert 'href="/test"' in home_html and ">Test<" in home_html
    assert 'href="/test"' in manage_html and "Test Lyrics" not in manage_html
    assert 'href="/test/lyrics"' in hub_html and "Test Hub" in hub_html
    assert 'href="/test"' in lyrics_html and "Test Hub" in lyrics_html

    tmp_out = tempfile.mkdtemp(prefix="f012_s4_")
    try:
        os.makedirs(os.path.join(tmp_out, "standard"), exist_ok=True)
        nfc_name = unicodedata.normalize("NFC", "Bài hát tiếng Việt thử nghiệm.mp4")
        nfd_req = unicodedata.normalize("NFD", nfc_name)
        real_mp4 = os.path.join(tmp_out, "standard", nfc_name)
        with open(real_mp4, "wb") as f:
            f.write(b"\x00\x00\x00\x18ftypmp42" + b"0" * 512)

        mock_db = [
            {
                "id": "v_ok",
                "filename": nfd_req,
                "title": "Ok",
                "output_folder": "outputs/standard",
                "status": "Chờ duyệt",
                "has_lyrics": True,
                "created_at": "2026-12-12 16:00:00",
            },
            {
                "id": "v_missing",
                "filename": "khong_ton_tai.mp4",
                "title": "Missing",
                "output_folder": "outputs/standard",
                "status": "Chờ duyệt",
                "has_lyrics": True,
                "created_at": "2026-12-12 16:00:01",
            },
        ]
        orig_out_dir = flask_app_mod.app.config["OUTPUT_FOLDER"]
        flask_app_mod.app.config["OUTPUT_FOLDER"] = tmp_out
        try:
            with mock.patch("app.load_video_db", return_value=mock_db):
                r_db = client.get("/api/get-videos-db")
                assert r_db.status_code == 200
                vids = r_db.get_json()["videos"]
                assert vids[0]["file_exists"] is True
                assert vids[1]["file_exists"] is False

                r_range = client.get(vids[0]["play_url"], headers={"Range": "bytes=0-63"})
                assert r_range.status_code in (200, 206), f"Unexpected range status: {r_range.status_code}"
                assert "video/mp4" in r_range.content_type
                assert r_range.headers.get("Accept-Ranges") == "bytes"
                r_range.close()

                r_miss = client.get(vids[1]["play_url"])
                assert r_miss.status_code == 404
        finally:
            flask_app_mod.app.config["OUTPUT_FOLDER"] = orig_out_dir

        print("Scenario 4 PASSED!")
    finally:
        shutil.rmtree(tmp_out, ignore_errors=True)


if __name__ == "__main__":
    test_scenario_1_slideshow_fixed_lyrics_and_faststart()
    test_scenario_2_batch_multi_image_toggle_and_persistence()
    test_scenario_3_capitalization_lyric_formatter()
    test_scenario_4_test_hub_and_playback_db_routes()
    print("\nALL FEATURE 012 E2E SCENARIOS PASSED!")
