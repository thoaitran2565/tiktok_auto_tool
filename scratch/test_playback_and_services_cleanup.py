import os
import sys
import json
import shutil
import tempfile
import unittest.mock as mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import app, _resolve_output_relpath, _encode_url_path
from services.config_service import ConfigService, CONFIG_FILE
from services.render_pipeline import VIDEOS_DB_FILE, load_video_db
import services.extract_lyrics as el_mod


def run_tests():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    print("--- Scenario 1: Consolidated services/ Files & Zero Root Duplicates ---")
    for legacy_root_file in ("extract_lyrics.py", "config.json", "videos_db.json"):
        p = os.path.join(repo_root, legacy_root_file)
        assert not os.path.exists(p), f"Legacy copy still exists at root: {p}"

    for new_service_file in ("extract_lyrics.py", "config.json", "videos_db.json"):
        p = os.path.join(repo_root, "services", new_service_file)
        assert os.path.isfile(p), f"Missing consolidated file in services/: {p}"

    assert os.path.abspath(CONFIG_FILE) == os.path.join(repo_root, "services", "config.json")
    assert os.path.abspath(VIDEOS_DB_FILE) == os.path.join(repo_root, "services", "videos_db.json")
    assert hasattr(el_mod, "refine_lyrics_hybrid") and hasattr(el_mod, "format_lyrics_by_code")

    cfg = ConfigService.load_config()
    assert isinstance(cfg, dict) and "video_folder" in cfg
    print("Scenario 1 PASSED!")

    print("\n--- Scenario 2: Web Playback Across Subfolders, Legacy Moves & Special Chars ---")
    tmp_out = tempfile.mkdtemp(prefix="playback_test_")
    try:
        for sub in ("standard", "substandard", "no-lyrics", "ouput-old", "kho/Chưa đăng", "temp"):
            os.makedirs(os.path.join(tmp_out, sub), exist_ok=True)

        # Create dummy video files in various subfolders + 1 forbidden file in temp/
        special_name = "It's a 100% chill & fine song (v1).mp4"
        legacy_moved_name = "Bao nhiêu mua được tình yêu.mp4"
        nolyrics_name = "Cuộc sống chill 1799999999.mp4"
        temp_only_name = "temp_audio_99.mp3"

        with open(os.path.join(tmp_out, "standard", special_name), "wb") as f:
            f.write(b"MP4DATA_SPECIAL")
        with open(os.path.join(tmp_out, "ouput-old", legacy_moved_name), "wb") as f:
            f.write(b"MP4DATA_LEGACY_MOVED")
        with open(os.path.join(tmp_out, "no-lyrics", nolyrics_name), "wb") as f:
            f.write(b"MP4DATA_CHILL")
        with open(os.path.join(tmp_out, "temp", temp_only_name), "wb") as f:
            f.write(b"TEMP_DATA")

        client = app.test_client()
        with mock.patch.dict(app.config, {"OUTPUT_FOLDER": tmp_out}):
            # 1. Special characters encoded URL in standard/
            encoded_play = _encode_url_path("outputs/standard", special_name)
            r1 = client.get(encoded_play)
            assert r1.status_code == 200 and r1.data == b"MP4DATA_SPECIAL"
            r1.close()

            encoded_dl = _encode_url_path("download", "standard", special_name)
            d1 = client.get(encoded_dl)
            assert d1.status_code == 200 and d1.data == b"MP4DATA_SPECIAL"
            d1.close()

            # 2. Relocated legacy file requested by old root /outputs/<filename>
            r2 = client.get(_encode_url_path("outputs", legacy_moved_name))
            assert r2.status_code == 200 and r2.data == b"MP4DATA_LEGACY_MOVED"
            r2.close()

            # 3. Legacy /outputs-no-lyrics/<filename> routed to outputs/no-lyrics/
            r3 = client.get(_encode_url_path("outputs-no-lyrics", nolyrics_name))
            assert r3.status_code == 200 and r3.data == b"MP4DATA_CHILL"
            r3.close()

            # 4. Forbidden temp/ and traversal paths must return None / 404
            assert _resolve_output_relpath(f"temp/{temp_only_name}") is None
            assert _resolve_output_relpath(temp_only_name) is None
            assert _resolve_output_relpath("../app.py") is None
            r4 = client.get(f"/outputs/temp/{temp_only_name}")
            assert r4.status_code == 404
            r4.close()

            # 5. /api/get-videos-db enriches play_url & download_url cleanly
            mock_db = [
                {
                    "id": "vid_test_1",
                    "filename": special_name,
                    "title": special_name,
                    "output_folder": "outputs/standard",
                    "has_lyrics": True,
                    "status": "Chờ duyệt",
                    "created_at": "2026-12-12 12:40:00",
                },
                {
                    "id": "vid_test_2",
                    "filename": legacy_moved_name,
                    "title": legacy_moved_name,
                    "output_folder": "outputs",
                    "has_lyrics": True,
                    "status": "Chờ duyệt",
                    "created_at": "2026-12-07 22:00:00",
                },
            ]
            with mock.patch("app.load_video_db", return_value=mock_db):
                db_res = client.get("/api/get-videos-db")
                assert db_res.status_code == 200
                db_data = json.loads(db_res.data)
                assert db_data["success"] is True
                v1, v2 = db_data["videos"]
                assert "%27" in v1["play_url"] and "%25" in v1["play_url"] and "%26" in v1["play_url"]
                assert v2["resolved_folder"] == "outputs/ouput-old"
                vr2 = client.get(v2["play_url"])
                assert vr2.status_code == 200
                vr2.close()

            # 6. HTML templates render cleanly and use safe ID-based lookups
            idx_res = client.get("/")
            assert idx_res.status_code == 200 and b"openResultVideo(" in idx_res.data
            mgr_res = client.get("/manage")
            assert mgr_res.status_code == 200 and b"playVideoById(" in mgr_res.data

        print("Scenario 2 PASSED!")
        print("\nALL PLAYBACK & SERVICES CLEANUP E2E SCENARIOS PASSED!")
    finally:
        shutil.rmtree(tmp_out, ignore_errors=True)


if __name__ == "__main__":
    run_tests()
