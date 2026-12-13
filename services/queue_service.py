import os
import random
import threading
from typing import Dict, List, Any, Optional, Set, Tuple
from urllib.parse import quote

from services.config_service import ConfigService
from services.scanner_service import ScannerService
from services.image_bookmark_service import ImageBookmarkService
from services.progress_manager import progress_manager
from services.telemetry_manager import telemetry_manager


class QueueService:
    """
    Dedicated thread-safe domain service managing the render queue state,
    folder binding, non-destructive synchronization, and item modifications.
    """

    _lock = threading.Lock()
    _session_data: Dict[str, Any] = {
        'image_folder': '',
        'video_folder': '',
        'queue': []
    }

    @classmethod
    def _get_active_assigned_unlocked(
        cls,
        queue: List[Dict[str, Any]],
        exclude_item_id: Optional[int] = None
    ) -> Set[str]:
        """Collects filenames currently assigned to non-completed queue items."""
        assigned: Set[str] = set()
        for item in queue:
            if item.get('status') == 'Hoàn thành' or item.get('is_locked'):
                continue
            if exclude_item_id is not None and item.get('id') == exclude_item_id:
                continue
            img_name = item.get('image_name')
            if img_name:
                assigned.add(img_name)
            for name in item.get('image_list', []) or []:
                if name:
                    assigned.add(name)
        return assigned

    @classmethod
    def get_active_assigned_images(cls, exclude_item_id: Optional[int] = None) -> Set[str]:
        with cls._lock:
            return cls._get_active_assigned_unlocked(
                cls._session_data.get('queue', []),
                exclude_item_id=exclude_item_id
            )

    @classmethod
    def set_session_folders(cls, img_folder: str, vid_folder: str) -> None:
        with cls._lock:
            cls._session_data['image_folder'] = img_folder.strip()
            cls._session_data['video_folder'] = vid_folder.strip()

    @classmethod
    def get_session_folders(cls) -> Tuple[str, str]:
        with cls._lock:
            return (
                cls._session_data.get('image_folder', ''),
                cls._session_data.get('video_folder', '')
            )

    @classmethod
    def get_queue(cls) -> List[Dict[str, Any]]:
        with cls._lock:
            return list(cls._session_data.get('queue', []))

    @classmethod
    def get_item(cls, item_id: int) -> Optional[Dict[str, Any]]:
        with cls._lock:
            for item in cls._session_data.get('queue', []):
                if item.get('id') == item_id:
                    return item
        return None

    get_item_by_id = get_item

    @classmethod
    def init_queue_from_folders(cls, img_folder: str, vid_folder: str) -> Tuple[bool, Optional[str], Dict[str, Any]]:
        """
        Validates directories, enumerates all valid images excluding previously bookmarked ones,
        samples uniformly without duplicates across queue items, and handles exhaustion gracefully.
        """
        img_folder = img_folder.strip()
        vid_folder = vid_folder.strip()

        if not img_folder or not vid_folder or not os.path.isdir(img_folder) or not os.path.isdir(vid_folder):
            return False, 'Đường dẫn thư mục không hợp lệ hoặc không tồn tại!', {}

        # Persist to config.json
        ConfigService.save_config(img_folder, vid_folder)

        # Full directory enumeration via os.scandir (<20ms even for 25k+ files)
        all_images = ScannerService.scan_all_images(img_folder)
        if not all_images:
            return False, 'Thư mục ảnh không chứa file ảnh hợp lệ nào!', {}

        used_set = ImageBookmarkService.get_used_images(img_folder)
        unused_pool = [img for img in all_images if img not in used_set]
        stats = ImageBookmarkService.get_stats(img_folder, all_images=all_images)

        if not unused_pool:
            return False, (
                f"Kho ảnh đã sử dụng hết toàn bộ {stats['total_images']} ảnh chưa từng chọn! "
                "Vui lòng bấm 'Reset lịch sử ảnh' hoặc thêm ảnh mới vào thư mục."
            ), {'exhausted': True, 'bookmark_stats': stats}

        # Fast video enumeration (<5ms)
        videos = ScannerService.scan_videos(vid_folder)
        if not videos:
            return False, 'Thư mục video không chứa file video nào!', {}

        random.shuffle(unused_pool)
        multi_default = ConfigService.get_multi_image_default()

        queue = []
        assigned_active: Set[str] = set()
        exhausted_count = 0
        pool_idx = 0

        for idx, (v_name, v_path, v_size) in enumerate(videos):
            size_mb = round(v_size / (1024 * 1024), 2)
            fast_dur_s = ScannerService.estimate_fast_duration(v_size)

            if multi_default:
                default_cnt = 10
                if pool_idx + default_cnt <= len(unused_pool):
                    chosen_batch = unused_pool[pool_idx:pool_idx + default_cnt]
                    pool_idx += default_cnt
                    chosen_img = chosen_batch[0]
                    img_path = os.path.join(img_folder, chosen_img)
                    item_status = 'Chờ render'
                    image_exhausted = False
                    is_multi = True
                    img_list = chosen_batch
                    assigned_active.update(chosen_batch)
                else:
                    chosen_img = ''
                    img_path = ''
                    item_status = 'Chờ ảnh mới'
                    image_exhausted = True
                    is_multi = True
                    img_list = []
                    exhausted_count += 1
            else:
                if pool_idx < len(unused_pool):
                    chosen_img = unused_pool[pool_idx]
                    pool_idx += 1
                    img_path = os.path.join(img_folder, chosen_img)
                    item_status = 'Chờ render'
                    image_exhausted = False
                    is_multi = False
                    img_list = []
                    assigned_active.add(chosen_img)
                else:
                    chosen_img = ''
                    img_path = ''
                    item_status = 'Chờ ảnh mới'
                    image_exhausted = True
                    is_multi = False
                    img_list = []
                    exhausted_count += 1

            queue.append({
                'id': idx,
                'video_path': v_path,
                'video_name': v_name,
                'duration_s': fast_dur_s,
                'size_mb': size_mb,
                'image_path': img_path,
                'image_name': chosen_img,
                'status': item_status,
                'image_exhausted': image_exhausted,
                'output_file': '',
                'output_folder': 'outputs',
                'has_lyrics': True,
                'is_locked': False,
                'is_multi_image': is_multi,
                'image_count': 10,
                'image_list': img_list
            })

        with cls._lock:
            cls._session_data['image_folder'] = img_folder
            cls._session_data['video_folder'] = vid_folder
            cls._session_data['queue'] = queue

        # Preview carousel shows up to 60 uniformly sampled unused images
        preview_samples = unused_pool[:60]
        updated_stats = ImageBookmarkService.get_stats(
            img_folder,
            all_images=all_images,
            active_exclude=assigned_active
        )
        serialized = cls.serialize_queue_for_client(queue)
        return True, None, {
            'image_folder': img_folder,
            'video_folder': vid_folder,
            'available_images': preview_samples,
            'queue': serialized,
            'bookmark_stats': updated_stats,
            'multi_image_default': multi_default,
            'exhausted_warning': exhausted_count > 0,
            'exhausted_item_count': exhausted_count
        }

    @classmethod
    def refresh_queue_state(cls) -> Tuple[bool, Optional[str], Dict[str, Any]]:
        """
        Non-destructively synchronizes queue with active directory contents.
        Preserves in-progress, completed, and locked items, appends new videos
        using strictly unused & non-duplicate images, and returns updated bookmark stats.
        """
        img_folder, vid_folder = cls.get_session_folders()

        if not img_folder or not vid_folder or not os.path.isdir(img_folder) or not os.path.isdir(vid_folder):
            return False, 'Thư mục chưa được thiết lập hoặc không còn tồn tại!', {}

        all_images = ScannerService.scan_all_images(img_folder)
        used_set = ImageBookmarkService.get_used_images(img_folder)
        current_videos = ScannerService.scan_videos(vid_folder)

        multi_default = ConfigService.get_multi_image_default()

        with cls._lock:
            existing_queue = cls._session_data.get('queue', [])
            existing_paths = {item['video_path']: item for item in existing_queue}
            active_assigned = cls._get_active_assigned_unlocked(existing_queue)

            blocked = used_set | active_assigned
            unused_pool = [img for img in all_images if img not in blocked]
            random.shuffle(unused_pool)

            new_items_added = 0
            exhausted_added = 0
            pool_idx = 0
            max_id = max([item['id'] for item in existing_queue], default=-1)

            for v_name, v_path, v_size in current_videos:
                if v_path not in existing_paths:
                    max_id += 1
                    size_mb = round(v_size / (1024 * 1024), 2)
                    fast_dur_s = ScannerService.estimate_fast_duration(v_size)

                    if multi_default:
                        default_cnt = 10
                        if pool_idx + default_cnt <= len(unused_pool):
                            chosen_batch = unused_pool[pool_idx:pool_idx + default_cnt]
                            pool_idx += default_cnt
                            chosen_img = chosen_batch[0]
                            img_path = os.path.join(img_folder, chosen_img)
                            item_status = 'Chờ render'
                            image_exhausted = False
                            is_multi = True
                            img_list = chosen_batch
                            active_assigned.update(chosen_batch)
                        else:
                            chosen_img = ''
                            img_path = ''
                            item_status = 'Chờ ảnh mới'
                            image_exhausted = True
                            is_multi = True
                            img_list = []
                            exhausted_added += 1
                    else:
                        if pool_idx < len(unused_pool):
                            chosen_img = unused_pool[pool_idx]
                            pool_idx += 1
                            img_path = os.path.join(img_folder, chosen_img)
                            item_status = 'Chờ render'
                            image_exhausted = False
                            is_multi = False
                            img_list = []
                            active_assigned.add(chosen_img)
                        else:
                            chosen_img = ''
                            img_path = ''
                            item_status = 'Chờ ảnh mới'
                            image_exhausted = True
                            is_multi = False
                            img_list = []
                            exhausted_added += 1

                    new_item = {
                        'id': max_id,
                        'video_path': v_path,
                        'video_name': v_name,
                        'duration_s': fast_dur_s,
                        'size_mb': size_mb,
                        'image_path': img_path,
                        'image_name': chosen_img,
                        'status': item_status,
                        'image_exhausted': image_exhausted,
                        'output_file': '',
                        'output_folder': 'outputs',
                        'has_lyrics': True,
                        'is_locked': False,
                        'is_multi_image': is_multi,
                        'image_count': 10,
                        'image_list': img_list
                    }
                    existing_queue.append(new_item)
                    new_items_added += 1

            cls._session_data['queue'] = existing_queue
            snapshot = list(existing_queue)
            any_exhausted = any(item.get('image_exhausted') for item in existing_queue if item.get('status') != 'Hoàn thành')

        # Detect active rendering item
        all_prog = progress_manager.get_all_progress()
        active_item_id = None
        for k, v in all_prog.items():
            if v.get('status') == 'processing':
                active_item_id = v.get('item_id')
                break

        unused_for_preview = [img for img in all_images if img not in used_set]
        preview_samples = random.sample(unused_for_preview, min(60, len(unused_for_preview))) if unused_for_preview else []
        stats = ImageBookmarkService.get_stats(img_folder, all_images=all_images, active_exclude=active_assigned)

        return True, None, {
            'image_folder': img_folder,
            'video_folder': vid_folder,
            'queue': cls.serialize_queue_for_client(snapshot),
            'available_images': preview_samples,
            'new_items_added': new_items_added,
            'active_item_id': active_item_id,
            'bookmark_stats': stats,
            'multi_image_default': multi_default,
            'exhausted_warning': any_exhausted or exhausted_added > 0
        }

    @classmethod
    def reassign_exhausted_items(cls, img_folder: Optional[str] = None) -> Dict[str, Any]:
        """
        After a bookmark reset or new images added, assigns distinct unused random images
        to any queued items currently waiting due to `image_exhausted`.
        """
        sess_img_folder, _ = cls.get_session_folders()
        target_folder = (img_folder or sess_img_folder or '').strip()
        if not target_folder or not os.path.isdir(target_folder):
            return {'reassigned_count': 0}

        all_images = ScannerService.scan_all_images(target_folder)
        used_set = ImageBookmarkService.get_used_images(target_folder)

        with cls._lock:
            queue = cls._session_data.get('queue', [])
            active_assigned = cls._get_active_assigned_unlocked(queue)
            unused_pool = [img for img in all_images if img not in (used_set | active_assigned)]
            random.shuffle(unused_pool)

            idx = 0
            reassigned = 0
            for item in queue:
                if item.get('status') == 'Chờ ảnh mới' or item.get('image_exhausted'):
                    if idx < len(unused_pool):
                        chosen = unused_pool[idx]
                        idx += 1
                        item['image_name'] = chosen
                        item['image_path'] = os.path.join(target_folder, chosen)
                        item['image_exhausted'] = False
                        item['status'] = 'Chờ render'
                        active_assigned.add(chosen)
                        reassigned += 1

            snapshot = list(queue)

        stats = ImageBookmarkService.get_stats(target_folder, all_images=all_images, active_exclude=active_assigned)
        preview_samples = random.sample(
            [img for img in all_images if img not in used_set],
            min(60, len([img for img in all_images if img not in used_set]))
        ) if all_images else []
        return {
            'reassigned_count': reassigned,
            'queue': cls.serialize_queue_for_client(snapshot),
            'available_images': preview_samples,
            'bookmark_stats': stats
        }

    @classmethod
    def update_item_image(
        cls,
        item_id: int,
        image_name: Optional[str] = None,
        is_multi_image: Optional[bool] = None,
        image_count: Optional[int] = None,
        image_list: Optional[List[str]] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Updates image configuration (single image or multi-image) for a queue item.
        """
        img_folder, _ = cls.get_session_folders()
        if not img_folder:
            return False, 'Chưa cấu hình thư mục ảnh!'

        with cls._lock:
            for item in cls._session_data.get('queue', []):
                if item.get('id') == item_id:
                    if image_name is not None and image_name.strip():
                        new_image_path = os.path.join(img_folder, image_name)
                        if os.path.exists(new_image_path):
                            item['image_path'] = new_image_path
                            item['image_name'] = image_name
                            item['image_exhausted'] = False
                            if item.get('status') == 'Chờ ảnh mới':
                                item['status'] = 'Chờ render'

                    if is_multi_image is not None:
                        item['is_multi_image'] = bool(is_multi_image)
                        if item['is_multi_image'] and not item.get('image_list'):
                            cnt = item.get('image_count', 10)
                            active_excl = cls._get_active_assigned_unlocked(cls._session_data.get('queue', []), exclude_item_id=item_id)
                            sampled, avail = ScannerService.get_random_images_batch_with_info(img_folder, count=cnt, exclude=list(active_excl))
                            if len(sampled) < cnt:
                                item['is_multi_image'] = False
                                return False, f"Không đủ ảnh chưa dùng! Hiện chỉ còn {avail} ảnh mới (cần {cnt} ảnh)."
                            item['image_list'] = sampled
                            if sampled:
                                item['image_name'] = sampled[0]
                                item['image_path'] = os.path.join(img_folder, sampled[0])
                                item['image_exhausted'] = False
                                if item.get('status') == 'Chờ ảnh mới':
                                    item['status'] = 'Chờ render'

                    if image_count is not None:
                        item['image_count'] = max(2, min(50, int(image_count)))

                    if image_list is not None and isinstance(image_list, list):
                        valid_list = [x for x in image_list if os.path.exists(os.path.join(img_folder, x))]
                        item['image_list'] = valid_list
                        item['image_count'] = len(valid_list)
                        if valid_list:
                            item['image_name'] = valid_list[0]
                            item['image_path'] = os.path.join(img_folder, valid_list[0])

                    from services.render_pipeline import render_pipeline
                    render_pipeline.clear_prefetch(item_id)
                    return True, None

        return False, 'Không tìm thấy video trong hàng đợi!'

    @classmethod
    def toggle_multi_image(cls, item_id: int, enabled: bool) -> Tuple[bool, Optional[str], Dict[str, Any]]:
        """
        Toggles multi-image mode for an item. If enabling and image_list is empty,
        samples unused random images automatically excluding bookmarked and active queue items.
        """
        img_folder, _ = cls.get_session_folders()
        if not img_folder:
            return False, 'Chưa cấu hình thư mục ảnh!', {}

        with cls._lock:
            queue = cls._session_data.get('queue', [])
            for item in queue:
                if item.get('id') == item_id:
                    if bool(enabled):
                        cnt = item.get('image_count', 10)
                        curr_list = item.get('image_list', [])
                        if not curr_list or len(curr_list) < cnt:
                            active_excl = cls._get_active_assigned_unlocked(queue, exclude_item_id=item_id)
                            sampled, avail = ScannerService.get_random_images_batch_with_info(
                                img_folder, count=cnt, exclude=list(active_excl)
                            )
                            if len(sampled) < cnt:
                                return False, (
                                    f"Không đủ ảnh chưa sử dụng cho slideshow! Hiện chỉ còn {avail} ảnh mới (cần {cnt} ảnh). "
                                    "Vui lòng Reset lịch sử ảnh hoặc thêm ảnh mới."
                                ), {'exhausted': True, 'available_unused': avail}
                            item['image_list'] = sampled
                            item['image_name'] = sampled[0]
                            item['image_path'] = os.path.join(img_folder, sampled[0])
                            item['image_exhausted'] = False
                            if item.get('status') == 'Chờ ảnh mới':
                                item['status'] = 'Chờ render'
                    item['is_multi_image'] = bool(enabled)
                    item_dict = {
                        'id': item_id,
                        'is_multi_image': item['is_multi_image'],
                        'image_count': item.get('image_count', 10),
                        'image_list': item.get('image_list', []),
                        'image_name': item.get('image_name', '')
                    }
                    from services.render_pipeline import render_pipeline
                    render_pipeline.clear_prefetch(item_id)
                    return True, None, {
                        'item': item_dict,
                        'is_multi_image': item['is_multi_image'],
                        'image_count': item.get('image_count', 10),
                        'image_list': item.get('image_list', [])
                    }

        return False, 'Không tìm thấy video trong hàng đợi!', {}

    @classmethod
    def toggle_all_multi_image(cls, enabled: bool) -> Tuple[bool, Optional[str], Dict[str, Any]]:
        """
        Enables or disables multi-image mode across ALL unlocked non-rendering items in one pass,
        persists the global setting into config.json, and guarantees zero duplicate image assignments
        across the queue or against persistent image bookmark history.
        """
        target_enabled = bool(enabled)
        saved_default = ConfigService.set_multi_image_default(target_enabled)

        img_folder, _ = cls.get_session_folders()
        if not img_folder or not os.path.isdir(img_folder):
            cfg_img, _ = ConfigService.get_configured_folders()
            img_folder = cfg_img

        all_images: List[str] = []
        used_set: Set[str] = set()
        if img_folder and os.path.isdir(img_folder):
            all_images = ScannerService.scan_all_images(img_folder)
            used_set = ImageBookmarkService.get_used_images(img_folder)

        with cls._lock:
            queue = cls._session_data.get('queue', [])
            if not queue or not img_folder or not os.path.isdir(img_folder):
                stats = (
                    ImageBookmarkService.get_stats(img_folder, all_images=all_images)
                    if img_folder and os.path.isdir(img_folder)
                    else {}
                )
                return True, None, {
                    'multi_image_default': saved_default,
                    'updated_count': 0,
                    'skipped_locked_count': 0,
                    'exhausted_count': 0,
                    'exhausted_warning': False,
                    'message': (
                        f"Đã {'bật' if saved_default else 'tắt'} chế độ nhiều ảnh mặc định cho các lần mở sau."
                    ),
                    'queue': cls.serialize_queue_for_client(queue),
                    'bookmark_stats': stats
                }

            all_images_set = set(all_images)
            locked_assigned: Set[str] = set()
            skipped_locked_count = 0
            unlocked_items: List[Dict[str, Any]] = []

            for item in queue:
                if item.get('is_locked') or item.get('status') in ('Hoàn thành', 'Đang render'):
                    skipped_locked_count += 1
                    if item.get('status') == 'Đang render':
                        if item.get('image_name'):
                            locked_assigned.add(item['image_name'])
                        for fn in (item.get('image_list') or []):
                            if fn:
                                locked_assigned.add(fn)
                    continue
                unlocked_items.append(item)

            # Clear prefetch caches on unlocked items so stale visual canvases are never reused
            from services.render_pipeline import render_pipeline
            for item in unlocked_items:
                render_pipeline.clear_prefetch(item['id'])

            assigned_now: Set[str] = set()
            items_needing_allocation: List[Dict[str, Any]] = []
            updated_count = 0
            exhausted_count = 0

            # Pass 1: Keep already-conforming valid non-duplicate assignments intact
            for item in unlocked_items:
                cnt = max(2, int(item.get('image_count', 10)))
                if target_enabled:
                    existing_list = [fn for fn in (item.get('image_list') or []) if fn in all_images_set]
                    if (
                        item.get('is_multi_image')
                        and len(existing_list) >= cnt
                        and not any((fn in used_set or fn in assigned_now) for fn in existing_list[:cnt])
                    ):
                        chosen_batch = existing_list[:cnt]
                        item['image_list'] = chosen_batch
                        item['image_name'] = chosen_batch[0]
                        item['image_path'] = os.path.join(img_folder, chosen_batch[0])
                        item['is_multi_image'] = True
                        item['image_exhausted'] = False
                        if item.get('status') == 'Chờ ảnh mới':
                            item['status'] = 'Chờ render'
                        assigned_now.update(chosen_batch)
                        updated_count += 1
                        continue
                else:
                    existing_single = item.get('image_name', '')
                    if (
                        existing_single
                        and existing_single in all_images_set
                        and existing_single not in used_set
                        and existing_single not in assigned_now
                    ):
                        item['image_list'] = []
                        item['image_name'] = existing_single
                        item['image_path'] = os.path.join(img_folder, existing_single)
                        item['is_multi_image'] = False
                        item['image_exhausted'] = False
                        if item.get('status') == 'Chờ ảnh mới':
                            item['status'] = 'Chờ render'
                        assigned_now.add(existing_single)
                        updated_count += 1
                        continue

                items_needing_allocation.append(item)

            # Build fresh shuffled unused pool excluding bookmarks + preserved assignments
            blocked = used_set | assigned_now | locked_assigned
            unused_pool = [img for img in all_images if img not in blocked]
            random.shuffle(unused_pool)
            pool_idx = 0

            # Pass 2: Allocate clean unique batches or singles for remaining unlocked items
            for item in items_needing_allocation:
                if target_enabled:
                    cnt = max(2, int(item.get('image_count', 10)))
                    if pool_idx + cnt <= len(unused_pool):
                        chosen_batch = unused_pool[pool_idx:pool_idx + cnt]
                        pool_idx += cnt
                        item['image_list'] = chosen_batch
                        item['image_name'] = chosen_batch[0]
                        item['image_path'] = os.path.join(img_folder, chosen_batch[0])
                        item['is_multi_image'] = True
                        item['image_exhausted'] = False
                        if item.get('status') == 'Chờ ảnh mới':
                            item['status'] = 'Chờ render'
                        assigned_now.update(chosen_batch)
                        updated_count += 1
                    else:
                        item['image_list'] = []
                        item['image_name'] = ''
                        item['image_path'] = ''
                        item['is_multi_image'] = True
                        item['image_exhausted'] = True
                        item['status'] = 'Chờ ảnh mới'
                        exhausted_count += 1
                else:
                    if pool_idx < len(unused_pool):
                        chosen_img = unused_pool[pool_idx]
                        pool_idx += 1
                        item['image_list'] = []
                        item['image_name'] = chosen_img
                        item['image_path'] = os.path.join(img_folder, chosen_img)
                        item['is_multi_image'] = False
                        item['image_exhausted'] = False
                        if item.get('status') == 'Chờ ảnh mới':
                            item['status'] = 'Chờ render'
                        assigned_now.add(chosen_img)
                        updated_count += 1
                    else:
                        item['image_list'] = []
                        item['image_name'] = ''
                        item['image_path'] = ''
                        item['is_multi_image'] = False
                        item['image_exhausted'] = True
                        item['status'] = 'Chờ ảnh mới'
                        exhausted_count += 1

            snapshot = list(queue)
            active_excl = cls._get_active_assigned_unlocked(snapshot)

        stats = ImageBookmarkService.get_stats(img_folder, all_images=all_images, active_exclude=active_excl)
        msg = (
            f"Đã bật nhiều ảnh cho {updated_count} video (hết ảnh ở {exhausted_count} video)."
            if (target_enabled and exhausted_count > 0)
            else (
                f"Đã bật nhiều ảnh hàng loạt cho {updated_count} video!"
                if target_enabled
                else f"Đã chuyển về 1 ảnh cho {updated_count} video."
            )
        )
        return True, None, {
            'multi_image_default': saved_default,
            'updated_count': updated_count,
            'skipped_locked_count': skipped_locked_count,
            'exhausted_count': exhausted_count,
            'exhausted_warning': exhausted_count > 0,
            'message': msg,
            'queue': cls.serialize_queue_for_client(snapshot),
            'bookmark_stats': stats
        }

    @classmethod
    def update_multi_image_count(cls, item_id: int, count: int) -> Tuple[bool, Optional[str], Dict[str, Any]]:
        """
        Updates the image count for an item, sampling new unused random images if increasing,
        or trimming list if decreasing. Refuses to pad with already-used images.
        """
        img_folder, _ = cls.get_session_folders()
        if not img_folder:
            return False, 'Chưa cấu hình thư mục ảnh!', {}

        target_count = max(2, min(50, int(count)))

        with cls._lock:
            queue = cls._session_data.get('queue', [])
            for item in queue:
                if item.get('id') == item_id:
                    curr_list = list(item.get('image_list', []))

                    if len(curr_list) < target_count:
                        diff = target_count - len(curr_list)
                        active_excl = cls._get_active_assigned_unlocked(queue, exclude_item_id=item_id) | set(curr_list)
                        more, avail = ScannerService.get_random_images_batch_with_info(
                            img_folder, count=diff, exclude=list(active_excl)
                        )
                        if len(more) < diff:
                            return False, (
                                f"Không đủ ảnh chưa dùng để tăng thêm {diff} ảnh! Chỉ còn {avail} ảnh mới. "
                                "Vui lòng Reset lịch sử ảnh hoặc thêm ảnh."
                            ), {'exhausted': True, 'available_unused': avail}
                        curr_list.extend(more)
                    elif len(curr_list) > target_count:
                        curr_list = curr_list[:target_count]

                    item['image_count'] = target_count
                    item['image_list'] = curr_list
                    if curr_list:
                        item['image_name'] = curr_list[0]
                        item['image_path'] = os.path.join(img_folder, curr_list[0])
                        item['image_exhausted'] = False

                    item_dict = {
                        'id': item_id,
                        'is_multi_image': item.get('is_multi_image', False),
                        'image_count': target_count,
                        'image_list': curr_list
                    }
                    from services.render_pipeline import render_pipeline
                    render_pipeline.clear_prefetch(item_id)
                    return True, None, {
                        'item': item_dict,
                        'image_count': target_count,
                        'image_list': curr_list
                    }

        return False, 'Không tìm thấy video trong hàng đợi!', {}

    @classmethod
    def set_multi_image_list(cls, item_id: int, image_list: List[str]) -> Tuple[bool, Optional[str], Dict[str, Any]]:
        """
        Updates the complete ordered image list for a multi-image item.
        """
        img_folder, _ = cls.get_session_folders()
        if not img_folder:
            return False, 'Chưa cấu hình thư mục ảnh!', {}

        valid_list = [x for x in image_list if os.path.exists(os.path.join(img_folder, x))]
        if len(valid_list) < 2:
            return False, 'Danh sách nhiều ảnh cần tối thiểu 2 ảnh hợp lệ!', {}

        with cls._lock:
            for item in cls._session_data.get('queue', []):
                if item.get('id') == item_id:
                    item['is_multi_image'] = True
                    item['image_list'] = valid_list
                    item['image_count'] = len(valid_list)
                    item['image_name'] = valid_list[0]
                    item['image_path'] = os.path.join(img_folder, valid_list[0])
                    item['image_exhausted'] = False
                    if item.get('status') == 'Chờ ảnh mới':
                        item['status'] = 'Chờ render'
                    item_dict = {
                        'id': item_id,
                        'is_multi_image': True,
                        'image_count': len(valid_list),
                        'image_list': valid_list
                    }
                    from services.render_pipeline import render_pipeline
                    render_pipeline.clear_prefetch(item_id)
                    return True, None, {
                        'item': item_dict,
                        'is_multi_image': True,
                        'image_count': len(valid_list),
                        'image_list': valid_list
                    }

        return False, 'Không tìm thấy video trong hàng đợi!', {}

    @classmethod
    def reroll_multi_images(cls, item_id: int) -> Tuple[bool, Optional[str], Dict[str, Any]]:
        """
        Resamples a brand-new random batch of unused images for the specified item,
        excluding bookmarked images and images used by other active queue items.
        """
        img_folder, _ = cls.get_session_folders()
        if not img_folder:
            return False, 'Chưa cấu hình thư mục ảnh!', {}

        with cls._lock:
            queue = cls._session_data.get('queue', [])
            for item in queue:
                if item.get('id') == item_id:
                    cnt = item.get('image_count', 10)
                    active_excl = cls._get_active_assigned_unlocked(queue, exclude_item_id=item_id)
                    fresh, avail = ScannerService.get_random_images_batch_with_info(
                        img_folder, count=cnt, exclude=list(active_excl)
                    )
                    if len(fresh) < cnt:
                        return False, (
                            f"Không đủ ảnh chưa dùng trong thư mục để bốc ngẫu nhiên! "
                            f"Chỉ còn {avail} ảnh mới (cần {cnt} ảnh)."
                        ), {'exhausted': True, 'available_unused': avail}
                    item['image_list'] = fresh
                    item['image_name'] = fresh[0]
                    item['image_path'] = os.path.join(img_folder, fresh[0])
                    item['image_exhausted'] = False
                    if item.get('status') == 'Chờ ảnh mới':
                        item['status'] = 'Chờ render'
                    item_dict = {
                        'id': item_id,
                        'is_multi_image': True,
                        'image_count': len(fresh),
                        'image_list': fresh
                    }
                    from services.render_pipeline import render_pipeline
                    render_pipeline.clear_prefetch(item_id)
                    return True, None, {
                        'item': item_dict,
                        'is_multi_image': True,
                        'image_count': len(fresh),
                        'image_list': fresh
                    }

        return False, 'Không tìm thấy video trong hàng đợi!', {}

    @classmethod
    def get_progress_summary(cls, item_id: Optional[int] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """
        Computes queue statistics (total, completed, pending, failed, active_item_id,
        and estimated remaining time) and returns (summary, progress_payload).
        """
        queue = cls.get_queue()
        total_items = len(queue)
        completed_items = sum(1 for x in queue if x.get('status') == 'Hoàn thành')
        failed_items = sum(1 for x in queue if x.get('status') == 'Lỗi')
        pending_items = max(0, total_items - completed_items - failed_items)

        all_prog = progress_manager.get_all_progress()
        active_item_id = None
        active_remaining = 0.0
        for k, v in all_prog.items():
            if v.get('status') == 'processing':
                active_item_id = v.get('item_id')
                active_remaining = v.get('estimated_remaining_s', 0.0)
                break

        unstarted_est = sum(
            telemetry_manager.predict_duration(x.get('duration_s', 30.0), x.get('size_mb', 0.0))
            for x in queue
            if x.get('status') not in ('Hoàn thành', 'Lỗi') and x.get('id') != active_item_id
        )
        est_pending_queue = active_remaining + unstarted_est

        summary = {
            'total_items': total_items,
            'completed_items': completed_items,
            'pending_items': pending_items,
            'failed_items': failed_items,
            'active_item_id': active_item_id,
            'estimated_queue_remaining_s': int(round(est_pending_queue)),
            'prefetch_map': cls.get_prefetch_map()
        }

        if item_id is not None:
            prog = progress_manager.get_item_progress(item_id)
            progress_payload = {str(item_id): prog} if prog else {}
        else:
            progress_payload = all_prog

        return summary, progress_payload

    @classmethod
    def get_render_predictions(cls) -> Dict[str, Any]:
        """
        Derives upfront duration estimates for all items currently in the queue.
        """
        queue = cls.get_queue()
        predictions = []
        total_est = 0.0
        profile = telemetry_manager.get_model_profile()

        for item in queue:
            vid_path = item.get('video_path', '')
            size_mb = item.get('size_mb', 0.0)
            dur_s = item.get('duration_s')
            if dur_s is None or dur_s <= 0:
                dur_s = ScannerService.probe_single_video_duration(vid_path)
                item['duration_s'] = dur_s
            if not size_mb and os.path.exists(vid_path):
                try:
                    size_mb = round(os.path.getsize(vid_path) / (1024 * 1024), 2)
                    item['size_mb'] = size_mb
                except Exception:
                    pass

            est_s = telemetry_manager.predict_duration(dur_s, size_mb)
            item['estimated_total_s'] = est_s
            predictions.append({
                'id': item.get('id'),
                'video_name': item.get('video_name'),
                'duration_s': dur_s,
                'size_mb': size_mb,
                'estimated_total_s': est_s,
                'is_locked': item.get('is_locked', item.get('status') == 'Hoàn thành'),
                'confidence': 'low' if profile.get('is_cold_start') else 'high'
            })
            if item.get('status') != 'Hoàn thành':
                total_est += est_s

        return {
            'success': True,
            'is_cold_start': profile.get('is_cold_start', True),
            'telemetry_count': profile.get('sample_count', 0),
            'predictions': predictions,
            'total_queue_estimate_s': int(round(total_est))
        }

    @staticmethod
    def _encode_url_path(*parts: str) -> str:
        segments = []
        for part in parts:
            if not part:
                continue
            for seg in str(part).replace('\\', '/').split('/'):
                if seg:
                    segments.append(quote(seg, safe=''))
        return '/' + '/'.join(segments)

    @classmethod
    def serialize_queue_for_client(cls, queue: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Serializes internal queue representations into JSON-ready dictionaries
        adhering to frontend requirements.
        """
        prefetch_map = cls.get_prefetch_map()
        result = []
        for item in queue:
            out_file = item.get('output_file', '')
            out_folder = item.get('output_folder', 'outputs/standard') or 'outputs/standard'
            video_url = item.get('video_url', '')
            download_url = item.get('download_url', '')
            if out_file and (not video_url or not download_url):
                video_url = cls._encode_url_path(out_folder, out_file)
                if out_folder.startswith('outputs/'):
                    download_url = cls._encode_url_path('download', out_folder.split('/', 1)[1], out_file)
                elif out_folder == 'outputs-no-lyrics':
                    download_url = cls._encode_url_path('download', 'no-lyrics', out_file)
                else:
                    download_url = cls._encode_url_path('download', out_file)

            result.append({
                'id': item['id'],
                'video_name': item['video_name'],
                'duration_s': item.get('duration_s', 30.0),
                'size_mb': item.get('size_mb', 0.0),
                'image_name': item.get('image_name', ''),
                'status': item.get('status', 'Chờ render'),
                'image_exhausted': item.get('image_exhausted', False),
                'output_file': out_file,
                'output_folder': out_folder,
                'video_url': video_url,
                'download_url': download_url,
                'quality_tier': item.get('quality_tier', 'standard' if item.get('has_lyrics', True) else 'no_lyrics'),
                'lyric_source': item.get('lyric_source', ''),
                'has_lyrics': item.get('has_lyrics', True),
                'is_locked': item.get('is_locked', item.get('status') == 'Hoàn thành'),
                'is_multi_image': item.get('is_multi_image', False),
                'image_count': item.get('image_count', 10),
                'image_list': item.get('image_list', []),
                'prefetch_status': prefetch_map.get(item['id'], 'idle')
            })
        return result

    @classmethod
    def get_next_pending_item(cls, current_item_id: int) -> Optional[Dict[str, Any]]:
        """
        Identifies the next eligible item in the queue for asynchronous pre-fetching.
        """
        with cls._lock:
            queue = cls._session_data.get('queue', [])
            current_index = -1
            for idx, item in enumerate(queue):
                if item.get('id') == current_item_id:
                    current_index = idx
                    break

            if current_index >= 0:
                for item in queue[current_index + 1:]:
                    if item.get('status') == 'Chờ render' and not item.get('is_locked', False):
                        return dict(item)

            for item in queue:
                if item.get('id') != current_item_id and item.get('status') == 'Chờ render' and not item.get('is_locked', False):
                    return dict(item)

        return None

    @classmethod
    def start_prefetch_for_next(cls, current_item_id: int) -> Optional[Dict[str, Any]]:
        """
        Finds the upcoming queue item and dispatches pre_fetch_item() in a background daemon thread.
        """
        from services.render_pipeline import render_pipeline

        next_item = cls.get_next_pending_item(current_item_id)
        if not next_item:
            return None

        img_folder, _ = cls.get_session_folders()
        if not img_folder:
            img_folder, _ = ConfigService.get_configured_folders()

        is_multi = bool(next_item.get('is_multi_image'))
        img_list = next_item.get('image_list', [])
        multi_paths = []
        if is_multi and img_list and img_folder:
            multi_paths = [os.path.join(img_folder, img) for img in img_list if os.path.exists(os.path.join(img_folder, img))]

        render_pipeline.start_prefetch_thread(
            item_id=next_item['id'],
            video_path=next_item.get('video_path', ''),
            image_path=next_item.get('image_path', ''),
            is_multi_image=(is_multi and len(multi_paths) >= 2),
            image_paths=multi_paths
        )
        return next_item

    @classmethod
    def get_prefetch_map(cls) -> Dict[int, str]:
        """
        Returns a mapping of item_id -> prefetch status ('in_progress', 'ready', 'failed').
        """
        from services.render_pipeline import render_pipeline
        with render_pipeline._prefetch_lock:
            return {
                k: v.get('status', 'idle')
                for k, v in render_pipeline._prefetch_cache.items()
            }

