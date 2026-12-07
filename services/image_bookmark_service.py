import json
import os
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Set


DEFAULT_BOOKMARK_FILE = os.path.join('data', 'image_bookmarks.json')
IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.webp')


class ImageBookmarkService:
    """
    Thread-safe domain service persisting per-folder used image history
    to data/image_bookmarks.json with atomic writes and corrupted-file recovery.
    """

    _lock = threading.RLock()

    @classmethod
    def normalize_folder_key(cls, img_folder: str) -> str:
        if not img_folder:
            return ''
        return os.path.normcase(os.path.abspath(img_folder.strip()))

    @classmethod
    def _resolve_file(cls, bookmark_file: Optional[str] = None) -> str:
        return bookmark_file if bookmark_file else DEFAULT_BOOKMARK_FILE

    @classmethod
    def _load_store(cls, bookmark_file: Optional[str] = None) -> Dict[str, Any]:
        target_file = cls._resolve_file(bookmark_file)
        if not os.path.exists(target_file):
            return {}
        try:
            with open(target_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
                print(f"⚠️ [ImageBookmarkService] Bookmark file {target_file} invalid root type; reinitializing.")
        except Exception as e:
            print(f"⚠️ [ImageBookmarkService] Corrupted bookmark file {target_file} ({e}); backing up and recovering.")
            try:
                backup_path = f"{target_file}.corrupt_{int(time.time())}"
                os.replace(target_file, backup_path)
            except Exception:
                pass
        return {}

    @classmethod
    def _save_store(cls, store: Dict[str, Any], bookmark_file: Optional[str] = None) -> None:
        target_file = cls._resolve_file(bookmark_file)
        parent = os.path.dirname(os.path.abspath(target_file))
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp_path = f"{target_file}.tmp.{os.getpid()}.{threading.get_ident()}"
        try:
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(store, f, ensure_ascii=False, indent=4)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, target_file)
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass

    @classmethod
    def _scan_dir_images(cls, img_folder: str) -> List[str]:
        if not img_folder or not os.path.isdir(img_folder):
            return []
        images: List[str] = []
        try:
            with os.scandir(img_folder) as it:
                for entry in it:
                    if entry.is_file() and entry.name.lower().endswith(IMAGE_EXTENSIONS):
                        images.append(entry.name)
        except Exception:
            return []
        return images

    @classmethod
    def get_used_images(cls, img_folder: str, bookmark_file: Optional[str] = None) -> Set[str]:
        """Returns the set of filenames already rendered for the specified folder."""
        key = cls.normalize_folder_key(img_folder)
        if not key:
            return set()
        with cls._lock:
            store = cls._load_store(bookmark_file)
            entry = store.get(key, {})
            used = entry.get('used_images', [])
            return set(used) if isinstance(used, list) else set()

    @classmethod
    def get_cycle_count(cls, img_folder: str, bookmark_file: Optional[str] = None) -> int:
        key = cls.normalize_folder_key(img_folder)
        if not key:
            return 1
        with cls._lock:
            store = cls._load_store(bookmark_file)
            entry = store.get(key, {})
            try:
                return max(1, int(entry.get('cycle_count', 1)))
            except Exception:
                return 1

    @classmethod
    def mark_used(
        cls,
        img_folder: str,
        image_names: List[str],
        bookmark_file: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Records one or more image filenames into the persistent bookmark file for `img_folder`.
        Should ONLY be called after video rendering completes successfully.
        """
        key = cls.normalize_folder_key(img_folder)
        clean_names = [os.path.basename(n.strip()) for n in (image_names or []) if n and n.strip()]
        if not key or not clean_names:
            return cls.get_stats(img_folder, bookmark_file=bookmark_file)

        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with cls._lock:
            store = cls._load_store(bookmark_file)
            entry = store.get(key)
            if not isinstance(entry, dict):
                entry = {
                    'folder_path': img_folder.strip(),
                    'used_images': [],
                    'cycle_count': 1,
                    'last_updated': now_str,
                    'last_reset_at': None
                }

            existing_list = entry.get('used_images', [])
            if not isinstance(existing_list, list):
                existing_list = []
            existing_set = set(existing_list)

            added = 0
            for name in clean_names:
                if name not in existing_set:
                    existing_list.append(name)
                    existing_set.add(name)
                    added += 1

            entry['folder_path'] = img_folder.strip()
            entry['used_images'] = existing_list
            entry['last_updated'] = now_str
            store[key] = entry

            if added > 0 or key not in store:
                cls._save_store(store, bookmark_file)
            else:
                # Ensure file exists if first touch
                target_file = cls._resolve_file(bookmark_file)
                if not os.path.exists(target_file):
                    cls._save_store(store, bookmark_file)

            return cls.get_stats(img_folder, bookmark_file=bookmark_file)

    @classmethod
    def reset_folder(cls, img_folder: str, bookmark_file: Optional[str] = None) -> Dict[str, Any]:
        """
        Clears used_images history for the given folder, increments cycle_count,
        and saves atomically so the folder starts a fresh non-repeating cycle.
        """
        key = cls.normalize_folder_key(img_folder)
        if not key:
            return cls.get_stats(img_folder, bookmark_file=bookmark_file)

        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with cls._lock:
            store = cls._load_store(bookmark_file)
            entry = store.get(key)
            prev_cycle = 1
            if isinstance(entry, dict):
                try:
                    prev_cycle = max(1, int(entry.get('cycle_count', 1)))
                except Exception:
                    prev_cycle = 1

            store[key] = {
                'folder_path': img_folder.strip(),
                'used_images': [],
                'cycle_count': prev_cycle + 1,
                'last_updated': now_str,
                'last_reset_at': now_str
            }
            cls._save_store(store, bookmark_file)
            return cls.get_stats(img_folder, bookmark_file=bookmark_file)

    @classmethod
    def get_stats(
        cls,
        img_folder: str,
        all_images: Optional[List[str]] = None,
        active_exclude: Optional[Set[str]] = None,
        bookmark_file: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Computes live bookmark usage statistics for `img_folder` by intersecting
        bookmarked names against valid image files currently on disk.
        """
        folder_clean = img_folder.strip() if img_folder else ''
        if all_images is None:
            all_images = cls._scan_dir_images(folder_clean)

        all_set = set(all_images)
        total_images = len(all_set)

        with cls._lock:
            used_set = cls.get_used_images(folder_clean, bookmark_file=bookmark_file)
            cycle_count = cls.get_cycle_count(folder_clean, bookmark_file=bookmark_file)

        bookmarked_valid = all_set & used_set
        used_count = len(bookmarked_valid)
        remaining_count = max(0, total_images - used_count)

        active_set = set(active_exclude or set())
        active_unused = (all_set - bookmarked_valid) & active_set
        active_queued_count = len(active_unused)
        unassigned_remaining_count = max(0, total_images - used_count - active_queued_count)

        return {
            'image_folder': folder_clean,
            'total_images': total_images,
            'used_count': used_count,
            'active_queued_count': active_queued_count,
            'remaining_count': remaining_count,
            'unassigned_remaining_count': unassigned_remaining_count,
            'cycle_count': cycle_count,
            'is_exhausted': (total_images > 0 and remaining_count == 0) or (total_images == 0)
        }
