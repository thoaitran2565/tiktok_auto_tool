import json
import os
import shutil
import sys
import tempfile
import threading
import unittest.mock as mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import services.image_bookmark_service as bm_mod
from services.image_bookmark_service import ImageBookmarkService
from services.scanner_service import ScannerService
from services.queue_service import QueueService
from services.config_service import ConfigService
from app import app


def make_dummy_files(img_dir: str, vid_dir: str, num_imgs: int, num_vids: int):
    os.makedirs(img_dir, exist_ok=True)
    os.makedirs(vid_dir, exist_ok=True)
    for i in range(num_imgs):
        with open(os.path.join(img_dir, f"bg_{i:03d}.jpg"), "wb") as f:
            f.write(b"\xff\xd8\xff\xe0dummy")
    for i in range(num_vids):
        with open(os.path.join(vid_dir, f"vid_{i:03d}.mp4"), "wb") as f:
            f.write(b"\x00\x00\x00\x18ftypmp42" + b"0" * 1024)


def run_tests():
    tmp_root = tempfile.mkdtemp(prefix="bm_test_")
    img_dir = os.path.join(tmp_root, "imgs")
    vid_dir = os.path.join(tmp_root, "vids")
    bm_file = os.path.join(tmp_root, "bookmarks.json")
    cfg_backup = ConfigService.load_config()

    # Isolate persistent bookmark file and avoid overwriting real config.json
    orig_bm_default = bm_mod.DEFAULT_BOOKMARK_FILE
    bm_mod.DEFAULT_BOOKMARK_FILE = bm_file

    try:
        make_dummy_files(img_dir, vid_dir, num_imgs=8, num_vids=3)

        print("--- Scenario 1: Zero Duplicate Selection & Persistence Across Restarts ---")
        picked = []
        for _ in range(8):
            chosen = ScannerService.get_random_image(img_dir)
            assert chosen is not None, "Expected unused image!"
            assert chosen not in picked, f"Duplicate picked before marking: {chosen}"
            picked.append(chosen)
            # Mark as used immediately upon simulated completed render
            ImageBookmarkService.mark_used(img_dir, [chosen])

        assert len(set(picked)) == 8, f"Expected 8 distinct images, got {len(set(picked))}"

        # Simulate restart by reading directly from disk and requesting 9th image
        assert os.path.exists(bm_file), "Bookmark file was not persisted on disk!"
        exhausted_pick = ScannerService.get_random_image(img_dir)
        assert exhausted_pick is None, f"Expected None when pool exhausted, got {exhausted_pick}"
        stats = ImageBookmarkService.get_stats(img_dir)
        assert stats["used_count"] == 8 and stats["remaining_count"] == 0 and stats["is_exhausted"] is True
        print("Scenario 1 PASSED!")

        print("--- Scenario 2: Corrupted Bookmark Recovery & Concurrent Thread Safety ---")
        with open(bm_file, "w", encoding="utf-8") as f:
            f.write("{corrupted_json!!!")
        recovered_used = ImageBookmarkService.get_used_images(img_dir)
        assert recovered_used == set(), "Should recover safely from corrupted JSON!"

        # Concurrent mark_used across threads
        imgs_all = ScannerService.scan_all_images(img_dir)
        errors = []
        def worker(name):
            try:
                ImageBookmarkService.mark_used(img_dir, [name])
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(n,)) for n in imgs_all[:4]]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors, f"Concurrent errors occurred: {errors}"
        assert len(ImageBookmarkService.get_used_images(img_dir)) == 4
        print("Scenario 2 PASSED!")

        print("--- Scenario 3: Active Queue Exclusion & Render-Only Persistence via API ---")
        # Reset bookmark cleanly
        ImageBookmarkService.reset_folder(img_dir)
        assert ImageBookmarkService.get_cycle_count(img_dir) == 2

        client = app.test_client()
        with mock.patch.object(ConfigService, "save_config"):
            # Init queue with 3 videos and 8 unused images
            res = client.post("/api/load-folders", json={"image_folder": img_dir, "video_folder": vid_dir})
            data = json.loads(res.data)
            assert res.status_code == 200 and data["success"] is True
            q = data["queue"]
            assert len(q) == 3
            assigned_imgs = [item["image_name"] for item in q]
            assert len(set(assigned_imgs)) == 3, f"Active queue contained duplicate images: {assigned_imgs}"

            # Before render completes, bookmark used_count MUST still be 0!
            assert data["bookmark_stats"]["used_count"] == 0
            assert data["bookmark_stats"]["active_queued_count"] == 3
            assert data["bookmark_stats"]["unassigned_remaining_count"] == 5

            # Request random single image: must NOT collide with any active queue items
            r_res = client.get("/api/random-image")
            r_data = json.loads(r_res.data)
            assert r_res.status_code == 200 and r_data["success"] is True
            assert r_data["image_name"] not in assigned_imgs, "Random pick overlapped active queue!"

            # Multi-image strict exhaustion check: 3 images assigned in queue -> 5 free unused remain.
            # Requesting batch of 10 MUST fail cleanly with exhausted=True (400)!
            b_res = client.post("/api/random-images-batch", json={"count": 10, "exclude": []})
            b_data = json.loads(b_res.data)
            assert b_res.status_code == 400 and b_data.get("exhausted") is True
            assert b_data.get("available_unused") == 5

            # Mark 6 images as used -> only 2 unused remain -> scan 3 videos -> 3rd video marked exhausted
            ImageBookmarkService.mark_used(img_dir, imgs_all[:6])
            res2 = client.post("/api/load-folders", json={"image_folder": img_dir, "video_folder": vid_dir})
            data2 = json.loads(res2.data)
            assert res2.status_code == 200
            assert data2["exhausted_warning"] is True
            assert data2["exhausted_item_count"] == 1
            exhausted_item = [x for x in data2["queue"] if x["image_exhausted"]][0]
            assert exhausted_item["status"] == "Chờ ảnh mới"

            # Attempt to render exhausted item MUST return 400 with exhausted=True
            rnd_res = client.post("/api/render-single", json={"id": exhausted_item["id"]})
            rnd_data = json.loads(rnd_res.data)
            assert rnd_res.status_code == 400 and rnd_data.get("exhausted") is True

            # Reset via HTTP API MUST clear bookmark, increment cycle, and reassign exhausted item!
            rst_res = client.post("/api/reset-image-bookmarks", json={"image_folder": img_dir})
            rst_data = json.loads(rst_res.data)
            assert rst_res.status_code == 200 and rst_data["success"] is True
            assert rst_data["stats"]["used_count"] == 0
            assert rst_data["stats"]["cycle_count"] == 3
            assert rst_data["reassigned_count"] == 1
            reassigned = [x for x in rst_data["queue"] if x["id"] == exhausted_item["id"]][0]
            assert reassigned["image_exhausted"] is False and reassigned["status"] == "Chờ render"
            all_after_reset = [x["image_name"] for x in rst_data["queue"]]
            assert len(set(all_after_reset)) == 3
        print("Scenario 3 PASSED!")

        print("--- Scenario 4: Large Folder Scale Check (No 60-Image Cap) ---")
        large_img_dir = os.path.join(tmp_root, "large_imgs")
        os.makedirs(large_img_dir, exist_ok=True)
        for i in range(250):
            with open(os.path.join(large_img_dir, f"img_{i:04d}.png"), "wb") as f:
                f.write(b"png")
        scanned_all = ScannerService.scan_all_images(large_img_dir)
        assert len(scanned_all) == 250, f"Expected all 250 images reachable, got {len(scanned_all)}"
        # Mark first 200 used; remaining 50 beyond index 60 MUST still be selectable!
        ImageBookmarkService.mark_used(large_img_dir, sorted(scanned_all)[:200])
        chosen_beyond = ScannerService.get_random_image(large_img_dir)
        assert chosen_beyond is not None and chosen_beyond >= "img_0200.png"
        print("Scenario 4 PASSED!")

        print("\nALL 4 BOOKMARK & UNIQUE SELECTION E2E SCENARIOS PASSED!")
    finally:
        bm_mod.DEFAULT_BOOKMARK_FILE = orig_bm_default
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    run_tests()
