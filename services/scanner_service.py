import os
import random
import subprocess
from typing import List, Tuple, Optional

from services.image_bookmark_service import ImageBookmarkService


class ScannerService:
    """
    Dedicated media discovery and file scanning service.
    Implements non-blocking lazy iterators, full-directory non-repeating image sampling,
    fast file-size duration heuristics, and fallback video duration extraction.
    """

    IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.webp')
    VIDEO_EXTENSIONS = ('.mp4', '.avi', '.mov', '.mkv', '.webm')

    @classmethod
    def scan_all_images(cls, img_folder: str) -> List[str]:
        """
        Fast full enumeration of all valid image filenames in `img_folder` using os.scandir.
        Does NOT invoke os.stat() per file, scaling to 25,000+ images in milliseconds.
        """
        if not img_folder or not os.path.isdir(img_folder):
            return []

        images: List[str] = []
        try:
            with os.scandir(img_folder) as it:
                for entry in it:
                    if entry.is_file() and entry.name.lower().endswith(cls.IMAGE_EXTENSIONS):
                        images.append(entry.name)
        except Exception:
            return []

        return images

    @classmethod
    def get_unused_images(
        cls,
        img_folder: str,
        exclude: Optional[List[str]] = None,
        bookmark_file: Optional[str] = None
    ) -> List[str]:
        """
        Returns all valid image filenames in `img_folder` excluding both
        persisted bookmarked images and runtime `exclude` names (active queue items).
        """
        all_images = cls.scan_all_images(img_folder)
        if not all_images:
            return []

        used_set = ImageBookmarkService.get_used_images(img_folder, bookmark_file=bookmark_file)
        exclude_set = set(exclude or [])
        if not used_set and not exclude_set:
            return all_images

        blocked = used_set | exclude_set
        return [img for img in all_images if img not in blocked]

    @classmethod
    def scan_sample_images(
        cls,
        img_folder: str,
        limit: int = 60,
        exclude: Optional[List[str]] = None,
        bookmark_file: Optional[str] = None
    ) -> List[str]:
        """
        Randomly samples up to `limit` unused image filenames from the entire directory
        for UI thumbnail browsing, excluding already-bookmarked images.
        """
        unused = cls.get_unused_images(img_folder, exclude=exclude, bookmark_file=bookmark_file)
        if not unused:
            return []
        sample_size = min(limit, len(unused))
        return random.sample(unused, sample_size)

    @classmethod
    def scan_videos(cls, vid_folder: str) -> List[Tuple[str, str, int]]:
        """
        Fast enumeration of video files returning list of tuples:
        (filename, full_path, size_bytes).
        Sorted alphabetically by filename.
        """
        if not vid_folder or not os.path.isdir(vid_folder):
            return []

        videos: List[Tuple[str, str, int]] = []
        try:
            with os.scandir(vid_folder) as it:
                for entry in it:
                    if entry.is_file() and entry.name.lower().endswith(cls.VIDEO_EXTENSIONS):
                        try:
                            videos.append((entry.name, entry.path, entry.stat().st_size))
                        except Exception:
                            videos.append((entry.name, entry.path, 0))
        except Exception:
            return []

        videos.sort(key=lambda x: x[0])
        return videos

    @classmethod
    def get_random_image(
        cls,
        img_folder: str,
        exclude: Optional[List[str]] = None,
        bookmark_file: Optional[str] = None
    ) -> Optional[str]:
        """
        Retrieves a single random unused image filename from the entire directory,
        strictly excluding bookmarked history and `exclude` list.
        Returns None when pool is exhausted (never repeats used images).
        """
        unused = cls.get_unused_images(img_folder, exclude=exclude, bookmark_file=bookmark_file)
        if not unused:
            return None
        return random.choice(unused)

    @classmethod
    def get_random_images_batch_with_info(
        cls,
        img_folder: str,
        count: int = 10,
        exclude: Optional[List[str]] = None,
        bookmark_file: Optional[str] = None
    ) -> Tuple[List[str], int]:
        """
        Strictly samples `count` distinct random unused image filenames from `img_folder`.
        Returns (sampled_images, total_available_unused).
        If fewer than `count` unused images exist, returns ([], total_available_unused)
        without falling back to used images.
        """
        unused = cls.get_unused_images(img_folder, exclude=exclude, bookmark_file=bookmark_file)
        avail = len(unused)
        if avail < count or count <= 0:
            return [], avail
        return random.sample(unused, count), avail

    @classmethod
    def get_random_images_batch(
        cls,
        img_folder: str,
        count: int = 10,
        exclude: Optional[List[str]] = None,
        bookmark_file: Optional[str] = None
    ) -> List[str]:
        """
        Samples `count` distinct random unused image filenames from the image directory.
        Returns empty list if fewer than `count` unused images remain.
        """
        sampled, _ = cls.get_random_images_batch_with_info(
            img_folder=img_folder,
            count=count,
            exclude=exclude,
            bookmark_file=bookmark_file
        )
        return sampled

    @classmethod
    def estimate_fast_duration(cls, size_bytes: int) -> float:
        """
        Instantaneous duration heuristic based on video file size.
        Avoids blocking ffprobe processes during batch folder scanning.
        """
        size_mb = size_bytes / (1024 * 1024)
        return round(min(120.0, max(15.0, size_mb * 3.5)), 1)

    @classmethod
    def probe_single_video_duration(cls, video_path: str, default: float = 30.0) -> float:
        """
        Ultra-fast single video duration probe using ffprobe (<30ms).
        Falls back to MoviePy or default (30.0s) on error.
        """
        if not video_path or not os.path.exists(video_path):
            return default

        try:
            cmd = [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                video_path
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=2)
            if res.returncode == 0 and res.stdout.strip():
                dur = float(res.stdout.strip())
                if dur > 0:
                    return round(dur, 2)
        except Exception:
            pass

        try:
            from moviepy import VideoFileClip
            with VideoFileClip(video_path) as clip:
                dur = clip.duration
                if dur and dur > 0:
                    return round(float(dur), 2)
        except Exception:
            pass

        return default

