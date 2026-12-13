import os
import time
import threading
import unicodedata
import webbrowser
from typing import Optional
from urllib.parse import quote
from flask import Flask, render_template, request, jsonify, send_from_directory

from services.extract_lyrics import extract_raw_lyrics, refine_lyrics_hybrid, clean_lyrics_with_ai, get_first_line
from services.vocal_separation_service import VocalSeparationService

from services.config_service import ConfigService
from services.scanner_service import ScannerService
from services.image_bookmark_service import ImageBookmarkService
from services.queue_service import QueueService
from services.progress_manager import progress_manager
from services.telemetry_manager import telemetry_manager
from services.render_pipeline import (
    render_pipeline,
    load_video_db,
    save_video_db
)

app = Flask(__name__)

OUTPUT_FOLDER = 'outputs'
OUTPUT_STANDARD_FOLDER = os.path.join(OUTPUT_FOLDER, 'standard')
OUTPUT_SUBSTANDARD_FOLDER = os.path.join(OUTPUT_FOLDER, 'substandard')
OUTPUT_NEW_NO_LYRICS_FOLDER = os.path.join(OUTPUT_FOLDER, 'no-lyrics')
OUTPUT_TEMP_FOLDER = os.path.join(OUTPUT_FOLDER, 'temp')
OUTPUT_NO_LYRICS_FOLDER = 'outputs-no-lyrics'  # Legacy directory kept read-compatible
DATA_FOLDER = 'data'

for _d in (
    OUTPUT_FOLDER,
    OUTPUT_STANDARD_FOLDER,
    OUTPUT_SUBSTANDARD_FOLDER,
    OUTPUT_NEW_NO_LYRICS_FOLDER,
    OUTPUT_TEMP_FOLDER,
    DATA_FOLDER,
):
    os.makedirs(_d, exist_ok=True)

app.config['OUTPUT_FOLDER'] = OUTPUT_FOLDER
app.config['OUTPUT_TEMP_FOLDER'] = OUTPUT_TEMP_FOLDER
app.config['OUTPUT_NO_LYRICS_FOLDER'] = OUTPUT_NO_LYRICS_FOLDER

# Khởi tạo thư mục phiên từ cấu hình đã lưu nếu có
_init_img, _init_vid = ConfigService.get_configured_folders()
if _init_img or _init_vid:
    QueueService.set_session_folders(_init_img, _init_vid)

# Khởi tạo nạp trước Whisper model trong background để render tức thì
from services.transcription_service import TranscriptionService

def _warmup_whisper():
    try:
        TranscriptionService.initialize_model()
    except Exception as e:
        print(f"⚠️ Whisper background warmup: {e}")

threading.Thread(target=_warmup_whisper, daemon=True).start()


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/manage')
def manage():
    return render_template('manage.html')


@app.route('/test')
def test():
    return render_template('test_hub.html')


@app.route('/test/lyrics')
def test_lyrics_page():
    return render_template('test.html')


@app.route('/api/test-scan-videos', methods=['POST'])
def test_scan_videos():
    data = request.json or {}
    vid_folder = data.get('video_folder', '').strip()
    if not vid_folder:
        _, vid_folder = ConfigService.get_configured_folders()

    if not vid_folder or not os.path.isdir(vid_folder):
        return jsonify({'success': False, 'error': 'Thư mục video không hợp lệ hoặc không tồn tại!'}), 400

    videos = ScannerService.scan_videos(vid_folder)
    if not videos:
        return jsonify({'success': False, 'error': 'Thư mục không chứa file video hợp lệ nào!'}), 400

    queue = []
    for idx, (v_name, v_path, v_size) in enumerate(videos):
        size_mb = round(v_size / (1024 * 1024), 2)
        fast_dur_s = ScannerService.estimate_fast_duration(v_size)
        queue.append({
            'id': idx,
            'video_name': v_name,
            'video_path': v_path,
            'duration_s': fast_dur_s,
            'size_mb': size_mb,
            'status': 'Chờ test',
            'raw_lyrics': '',
            'refined_lyrics': '',
            'lyric_source': '',
            'first_line': '',
            'has_lyrics': False,
            'processing_time_s': 0.0
        })

    return jsonify({
        'success': True,
        'video_folder': vid_folder,
        'total_videos': len(queue),
        'queue': queue
    })


@app.route('/api/test-lyrics', methods=['POST'])
def test_lyrics():
    data = request.json or {}
    item_id = data.get('id', data.get('item_id', 0))
    video_path = data.get('video_path', '').strip()

    if not video_path or not os.path.exists(video_path):
        return jsonify({'success': False, 'item_id': item_id, 'error': 'Không tìm thấy file video nguồn!'}), 404

    t0 = time.time()
    os.makedirs(app.config['OUTPUT_TEMP_FOLDER'], exist_ok=True)
    uid = int(time.time() * 1000) % 100000
    temp_audio_path = os.path.join(app.config['OUTPUT_TEMP_FOLDER'], f"temp_test_audio_{item_id}_{uid}.mp3")
    temp_vocal_path = os.path.join(app.config['OUTPUT_TEMP_FOLDER'], f"temp_test_vocal_{item_id}_{uid}.wav")
    audio_duration = 0.0

    try:
        # Step 1: Extract Audio
        from moviepy import VideoFileClip
        video_clip = VideoFileClip(video_path)
        if video_clip.audio is None:
            video_clip.close()
            return jsonify({'success': False, 'item_id': item_id, 'error': 'Video không có âm thanh!'}), 400

        audio_duration = round(float(video_clip.audio.duration), 2)
        video_clip.audio.write_audiofile(temp_audio_path, codec='mp3', logger=None)
        video_clip.close()

        # Step 2: Vocal Separation (isolate singing voice before Whisper)
        sep_res = VocalSeparationService.separate_vocals(temp_audio_path, temp_vocal_path)
        transcription_audio_path = sep_res.get("vocal_audio_path") or temp_audio_path

        # Step 3: Speech Transcription (Whisper warm singleton on isolated vocals)
        raw_lyrics = extract_raw_lyrics(transcription_audio_path) or ""

        # Step 4: Hybrid Lyrics Refinement & Quality Gate (8s API timeout -> Code fallback)
        refined = refine_lyrics_hybrid(raw_lyrics)
        full_lyrics = refined["full_lyrics"]
        lyric_source = refined["lyric_source"]
        quality_tier = refined["quality_tier"]
        quality_report = refined["quality_report"]
        has_lyrics = refined["has_lyrics"]

        timestamp = int(time.time())
        if has_lyrics:
            lyric_title = get_first_line(full_lyrics, max_length=100)
        else:
            lyric_title = f"Cuộc sống chill {timestamp}"

        elapsed = round(time.time() - t0, 2)

        return jsonify({
            'success': True,
            'item_id': item_id,
            'raw_lyrics': raw_lyrics,
            'refined_lyrics': full_lyrics,
            'lyric_source': lyric_source,
            'quality_tier': quality_tier,
            'quality_report': quality_report,
            'first_line': lyric_title,
            'has_lyrics': has_lyrics,
            'duration_s': audio_duration,
            'processing_time_s': elapsed,
            'vocal_backend': sep_res.get('backend', 'original_fallback'),
            'vocal_separation_s': round(float(sep_res.get('elapsed_s', 0.0)), 2),
            'vocal_fallback': bool(sep_res.get('fallback_used', False))
        })

    except Exception as e:
        err_msg = str(e)
        print(f"❌ [TestLyrics] Lỗi: {err_msg}")
        return jsonify({
            'success': False,
            'item_id': item_id,
            'error': err_msg
        }), 500

    finally:
        # Defensive cleanup of scratch audio & vocal files per Constitution Principle III
        for scratch_p in (temp_audio_path, temp_vocal_path):
            if os.path.exists(scratch_p):
                try:
                    os.remove(scratch_p)
                except Exception:
                    pass


@app.route('/api/get-config', methods=['GET'])
def get_config():
    config = ConfigService.load_config()
    return jsonify({'success': True, 'config': config})


@app.route('/api/set-multi-image-default', methods=['POST'])
def set_multi_image_default():
    data = request.json or {}
    enabled = bool(data.get('enabled', data.get('multi_image_default', False)))
    saved = ConfigService.set_multi_image_default(enabled)
    return jsonify({'success': True, 'multi_image_default': saved})


@app.route('/api/load-folders', methods=['POST'])
def load_folders():
    data = request.json or {}
    img_folder = data.get('image_folder', '')
    vid_folder = data.get('video_folder', '')
    profile = data.get('performance_profile')
    if profile in ('max_speed', 'balanced'):
        ConfigService.set_performance_profile(profile)

    success, error_msg, payload = QueueService.init_queue_from_folders(img_folder, vid_folder)
    if not success:
        return jsonify({'success': False, 'error': error_msg, **(payload or {})}), 400

    return jsonify({'success': True, **payload})


@app.route('/api/update-performance-profile', methods=['POST'])
def update_performance_profile():
    data = request.json or {}
    profile = data.get('performance_profile', 'max_speed').strip().lower()
    if profile not in ('max_speed', 'balanced'):
        return jsonify({'success': False, 'error': 'Chế độ hiệu năng không hợp lệ!'}), 400

    ConfigService.set_performance_profile(profile)
    encoder_info = FFmpegEncoderService.probe_best_encoder(force_reprobe=True, profile=profile)
    return jsonify({
        'success': True,
        'performance_profile': profile,
        'encoder_info': encoder_info
    })


@app.route('/api/refresh-queue', methods=['POST'])
def refresh_queue():
    success, error_msg, payload = QueueService.refresh_queue_state()
    if not success:
        return jsonify({'success': False, 'error': error_msg}), 400

    return jsonify({'success': True, **payload})


@app.route('/api/update-queue', methods=['POST'])
def update_queue():
    data = request.json or {}
    item_id = data.get('id')
    new_image_name = data.get('image_name')
    is_multi_image = data.get('is_multi_image')
    image_count = data.get('image_count')
    image_list = data.get('image_list')

    success, error_msg = QueueService.update_item_image(
        item_id=item_id,
        image_name=new_image_name,
        is_multi_image=is_multi_image,
        image_count=image_count,
        image_list=image_list
    )
    if not success:
        return jsonify({'success': False, 'error': error_msg}), 400

    item = QueueService.get_item(item_id)
    return jsonify({
        'success': True,
        'item': {
            'id': item_id,
            'image_name': item.get('image_name', '') if item else '',
            'is_multi_image': item.get('is_multi_image', False) if item else False,
            'image_count': item.get('image_count', 10) if item else 10,
            'image_list': item.get('image_list', []) if item else []
        }
    })


@app.route('/api/toggle-multi-image', methods=['POST'])
def toggle_multi_image():
    data = request.json or {}
    item_id = data.get('id')
    enabled = bool(data.get('enabled', data.get('is_multi_image', False)))
    success, error_msg, payload = QueueService.toggle_multi_image(item_id, enabled)
    if not success:
        return jsonify({'success': False, 'error': error_msg, **(payload or {})}), 400
    return jsonify({'success': True, **payload})


@app.route('/api/toggle-multi-image-all', methods=['POST'])
def toggle_multi_image_all():
    data = request.json or {}
    enabled = bool(data.get('enabled', data.get('is_multi_image', False)))
    success, error_msg, payload = QueueService.toggle_all_multi_image(enabled)
    if not success:
        return jsonify({'success': False, 'error': error_msg, **(payload or {})}), 400
    return jsonify({'success': True, **payload})


@app.route('/api/update-multi-count', methods=['POST'])
def update_multi_count():
    data = request.json or {}
    item_id = data.get('id')
    if 'delta' in data:
        item = QueueService.get_item(item_id)
        current = int(item.get('image_count', 10)) if item else 10
        count = current + int(data.get('delta', 0))
    else:
        count = int(data.get('count', 10))
    success, error_msg, payload = QueueService.update_multi_image_count(item_id, count)
    if not success:
        return jsonify({'success': False, 'error': error_msg, **(payload or {})}), 400
    return jsonify({'success': True, **payload})


@app.route('/api/reroll-multi-images', methods=['POST'])
def reroll_multi_images():
    data = request.json or {}
    item_id = data.get('id')
    success, error_msg, payload = QueueService.reroll_multi_images(item_id)
    if not success:
        return jsonify({'success': False, 'error': error_msg, **(payload or {})}), 400
    return jsonify({'success': True, **payload})


@app.route('/api/random-images-batch', methods=['POST'])
def get_random_images_batch():
    data = request.json or {}
    count = int(data.get('count', 10))
    exclude = data.get('exclude', [])
    item_id = data.get('item_id')

    img_folder, _ = QueueService.get_session_folders()
    if not img_folder:
        img_folder, _ = ConfigService.get_configured_folders()

    if not img_folder or not os.path.isdir(img_folder):
        return jsonify({'success': False, 'error': 'Chưa chọn thư mục ảnh hợp lệ!'}), 400

    active_excl = QueueService.get_active_assigned_images(exclude_item_id=item_id)
    combined_exclude = list(set(exclude or []) | active_excl)
    images, avail = ScannerService.get_random_images_batch_with_info(img_folder, count=count, exclude=combined_exclude)
    if len(images) < count:
        return jsonify({
            'success': False,
            'exhausted': True,
            'available_unused': avail,
            'error': f"Không đủ ảnh chưa sử dụng! Hiện chỉ còn {avail} ảnh mới (cần {count} ảnh). Vui lòng Reset lịch sử ảnh hoặc thêm ảnh mới."
        }), 400
    return jsonify({'success': True, 'images': images})


@app.route('/api/random-image', methods=['GET'])
def get_random_image():
    item_id = request.args.get('item_id', type=int)
    extra_exclude = request.args.get('exclude', '').strip()

    img_folder, _ = QueueService.get_session_folders()
    if not img_folder:
        img_folder, _ = ConfigService.get_configured_folders()

    if not img_folder or not os.path.isdir(img_folder):
        return jsonify({'success': False, 'error': 'Chưa chọn thư mục ảnh hợp lệ!'}), 400

    active_excl = QueueService.get_active_assigned_images(exclude_item_id=item_id)
    if extra_exclude:
        active_excl.add(extra_exclude)

    chosen = ScannerService.get_random_image(img_folder, exclude=list(active_excl))
    if not chosen:
        return jsonify({
            'success': False,
            'exhausted': True,
            'error': 'Đã dùng hết ảnh chưa từng chọn trong thư mục (hoặc ảnh mới đều đã gán trong hàng đợi)! Vui lòng Reset lịch sử ảnh hoặc thêm ảnh mới.'
        }), 400

    return jsonify({'success': True, 'image_name': chosen})


@app.route('/api/image-bookmark-stats', methods=['GET'])
def get_image_bookmark_stats():
    req_folder = request.args.get('image_folder', '').strip()
    sess_folder, _ = QueueService.get_session_folders()
    cfg_folder, _ = ConfigService.get_configured_folders()
    img_folder = req_folder or sess_folder or cfg_folder

    if not img_folder or not os.path.isdir(img_folder):
        return jsonify({
            'success': True,
            'stats': {
                'image_folder': img_folder,
                'total_images': 0,
                'used_count': 0,
                'active_queued_count': 0,
                'remaining_count': 0,
                'unassigned_remaining_count': 0,
                'cycle_count': 1,
                'is_exhausted': False
            }
        })

    active_excl = QueueService.get_active_assigned_images()
    stats = ImageBookmarkService.get_stats(img_folder, active_exclude=active_excl)
    return jsonify({'success': True, 'stats': stats})


@app.route('/api/reset-image-bookmarks', methods=['POST'])
def reset_image_bookmarks():
    data = request.json or {}
    req_folder = (data.get('image_folder') or '').strip()
    sess_folder, _ = QueueService.get_session_folders()
    cfg_folder, _ = ConfigService.get_configured_folders()
    img_folder = req_folder or sess_folder or cfg_folder

    if not img_folder or not os.path.isdir(img_folder):
        return jsonify({'success': False, 'error': 'Thư mục ảnh không hợp lệ hoặc chưa được cấu hình!'}), 400

    stats = ImageBookmarkService.reset_folder(img_folder)
    reassign_info = QueueService.reassign_exhausted_items(img_folder)
    final_stats = reassign_info.get('bookmark_stats', stats)

    return jsonify({
        'success': True,
        'message': f"Đã reset lịch sử ảnh! Bắt đầu chu kỳ #{final_stats['cycle_count']} với {final_stats['total_images']} ảnh.",
        'stats': final_stats,
        'reassigned_count': reassign_info.get('reassigned_count', 0),
        'queue': reassign_info.get('queue', []),
        'available_images': reassign_info.get('available_images', [])
    })


@app.route('/api/render-single', methods=['POST'])
def render_single():
    data = request.json or {}
    item_id = data.get('id')

    target_item = QueueService.get_item(item_id)
    if not target_item:
        return jsonify({'success': False, 'error': 'Không tìm thấy video trong hàng đợi!'}), 404

    vid_path = target_item.get('video_path', '')
    img_path = target_item.get('image_path', '')

    if not os.path.exists(vid_path):
        return jsonify({'success': False, 'error': 'Video nguồn không còn tồn tại!'}), 400

    is_multi = bool(target_item.get('is_multi_image'))
    img_list = target_item.get('image_list', [])
    img_folder, _ = QueueService.get_session_folders()
    if not img_folder:
        img_folder, _ = ConfigService.get_configured_folders()
    multi_paths = []
    if is_multi and img_list and img_folder:
        multi_paths = [os.path.join(img_folder, img) for img in img_list if os.path.exists(os.path.join(img_folder, img))]

    if target_item.get('image_exhausted') or (not is_multi and (not img_path or not os.path.exists(img_path))) or (is_multi and len(multi_paths) < 2):
        return jsonify({
            'success': False,
            'exhausted': True,
            'error': 'Kho ảnh đã hết ảnh chưa từng chọn cho video này! Vui lòng Reset lịch sử ảnh hoặc thêm ảnh mới vào thư mục.'
        }), 400

    # Đo thời lượng thực tế tức thì trước khi render
    dur_s = target_item.get('duration_s')
    if not dur_s or dur_s <= 0:
        dur_s = ScannerService.probe_single_video_duration(vid_path)
        target_item['duration_s'] = dur_s

    size_mb = os.path.getsize(vid_path) / (1024 * 1024) if os.path.exists(vid_path) else 0.0
    target_item['size_mb'] = round(size_mb, 2)
    initial_estimate = telemetry_manager.predict_duration(dur_s, size_mb)

    # Khởi tạo theo dõi tiến độ
    progress_manager.init_item(item_id, target_item['video_name'], initial_estimate)
    target_item['status'] = 'Đang render'

    # Kích hoạt tiến trình nạp trước không đồng bộ cho video tiếp theo trong hàng đợi
    try:
        QueueService.start_prefetch_for_next(item_id)
    except Exception as pf_err:
        print(f"⚠️ Pre-fetch dispatch error: {pf_err}")

    result = render_pipeline.render(
        item_id,
        vid_path,
        img_path,
        is_multi_image=(is_multi and len(multi_paths) >= 2),
        image_paths=multi_paths
    )

    if result.get('success'):
        target_item['status'] = 'Hoàn thành'
        target_item['is_locked'] = True
        target_item['output_file'] = result.get('output_file')
        target_item['output_folder'] = result.get('output_folder', 'outputs/standard')
        target_item['quality_tier'] = result.get('quality_tier', 'standard' if result.get('has_lyrics') else 'no_lyrics')
        target_item['lyric_source'] = result.get('lyric_source', 'Code')
        target_item['has_lyrics'] = result.get('has_lyrics', True)
        folder = target_item['output_folder']
        output_file = result.get('output_file') or ''
        video_url = _encode_url_path(folder, output_file)
        if folder.startswith('outputs/'):
            sub = folder.split('/', 1)[1]
            download_url = _encode_url_path('download', sub, output_file)
        elif folder == 'outputs-no-lyrics':
            download_url = _encode_url_path('download', 'no-lyrics', output_file)
        else:
            download_url = _encode_url_path('download', output_file)

        updated_stats = {}
        if img_folder and os.path.isdir(img_folder):
            updated_stats = ImageBookmarkService.get_stats(
                img_folder,
                active_exclude=QueueService.get_active_assigned_images()
            )

        return jsonify({
            'success': True,
            'output_file': output_file,
            'output_folder': folder,
            'quality_tier': target_item['quality_tier'],
            'lyric_source': target_item['lyric_source'],
            'has_lyrics': target_item['has_lyrics'],
            'video_url': video_url,
            'download_url': download_url,
            'is_locked': True,
            'bookmark_stats': updated_stats
        })
    else:
        target_item['status'] = 'Lỗi'
        return jsonify({
            'success': False,
            'error': result.get('error', 'Lỗi không xác định'),
            'failing_stage': result.get('failing_stage')
        }), 500


@app.route('/api/prefetch-next', methods=['POST'])
def prefetch_next():
    data = request.json or {}
    current_item_id = data.get('current_id', -1)
    next_item = QueueService.start_prefetch_for_next(current_item_id)
    if next_item:
        return jsonify({
            'success': True,
            'prefetched_item_id': next_item['id'],
            'video_name': next_item['video_name']
        })
    return jsonify({'success': False, 'message': 'Không có video kế tiếp để nạp trước'})


@app.route('/api/render-progress', methods=['GET'])
def get_render_progress():
    item_id = request.args.get('id', type=int)
    summary, prog = QueueService.get_progress_summary(item_id)
    return jsonify({
        'success': True,
        'queue_summary': summary,
        'progress': prog
    })


@app.route('/api/render-predictions', methods=['GET'])
def get_render_predictions():
    return jsonify(QueueService.get_render_predictions())


@app.route('/api/render-telemetry', methods=['GET'])
def get_render_telemetry():
    limit = request.args.get('limit', 10, type=int)
    profile = telemetry_manager.get_model_profile()
    all_records = telemetry_manager.load_records()
    recent = all_records[-limit:] if limit > 0 else all_records
    recent.reverse()
    return jsonify({
        'success': True,
        'model_profile': profile,
        'recent_records': recent
    })


def _encode_url_path(*parts: str) -> str:
    segments = []
    for part in parts:
        if not part:
            continue
        for seg in str(part).replace('\\', '/').split('/'):
            if seg:
                segments.append(quote(seg, safe=''))
    return '/' + '/'.join(segments)


def _is_valid_nonempty_file(path: str) -> bool:
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 0
    except OSError:
        return False


def _match_filename_normalized(target_name: str, filenames) -> Optional[str]:
    if target_name in filenames:
        return target_name
    target_nfc = unicodedata.normalize('NFC', target_name)
    for fn in filenames:
        if unicodedata.normalize('NFC', fn) == target_nfc:
            return fn
    return None


def _resolve_output_relpath(requested_path: str) -> Optional[str]:
    """
    Safely resolves a requested file inside OUTPUT_FOLDER.
    Checks exact match first (with Unicode NFC normalization and non-zero size check);
    if missing (relocated/legacy DB entry), searches non-temp subdirectories inside OUTPUT_FOLDER.
    Rejects traversal attempts and excludes `outputs/temp/`.
    """
    if not requested_path:
        return None
    norm_req = str(requested_path).replace('\\', '/').lstrip('/')
    parts = [p for p in norm_req.split('/') if p and p != '.']
    if not parts or any(p == '..' for p in parts):
        return None

    out_root = os.path.abspath(app.config['OUTPUT_FOLDER'])
    candidate = os.path.abspath(os.path.join(out_root, *parts))
    if os.path.commonpath([out_root, candidate]) != out_root:
        return None
    if _is_valid_nonempty_file(candidate):
        rel = os.path.relpath(candidate, out_root).replace('\\', '/')
        if rel == 'temp' or rel.startswith('temp/'):
            return None
        return rel

    target_name = os.path.basename(norm_req)
    if not target_name:
        return None

    # Check parent directory with NFC/NFD Unicode matching if exact path missed due to normalization
    parent_dir = os.path.dirname(candidate)
    if os.path.commonpath([out_root, parent_dir]) == out_root and os.path.isdir(parent_dir):
        try:
            matched = _match_filename_normalized(target_name, os.listdir(parent_dir))
            if matched:
                full_matched = os.path.join(parent_dir, matched)
                if _is_valid_nonempty_file(full_matched):
                    rel = os.path.relpath(full_matched, out_root).replace('\\', '/')
                    if not (rel == 'temp' or rel.startswith('temp/')):
                        return rel
        except OSError:
            pass

    for sub in ('standard', 'substandard', 'no-lyrics', 'ouput-old'):
        sub_dir = os.path.join(out_root, sub)
        if os.path.isdir(sub_dir):
            try:
                matched = _match_filename_normalized(target_name, os.listdir(sub_dir))
                if matched and _is_valid_nonempty_file(os.path.join(sub_dir, matched)):
                    return f"{sub}/{matched}"
            except OSError:
                pass

    for dirpath, dirnames, filenames in os.walk(out_root):
        dirnames[:] = [d for d in dirnames if d.lower() != 'temp']
        matched = _match_filename_normalized(target_name, filenames)
        if matched:
            full_match = os.path.join(dirpath, matched)
            if _is_valid_nonempty_file(full_match):
                rel = os.path.relpath(full_match, out_root).replace('\\', '/')
                if not (rel == 'temp' or rel.startswith('temp/')):
                    return rel

    return None


def _resolve_legacy_no_lyrics_relpath(filename: str) -> Optional[str]:
    if not filename:
        return None
    norm = str(filename).replace('\\', '/').lstrip('/')
    parts = [p for p in norm.split('/') if p and p != '.']
    if not parts or any(p == '..' for p in parts):
        return None
    legacy_root = os.path.abspath(app.config['OUTPUT_NO_LYRICS_FOLDER'])
    if not os.path.isdir(legacy_root):
        return None
    candidate = os.path.abspath(os.path.join(legacy_root, *parts))
    if os.path.commonpath([legacy_root, candidate]) != legacy_root:
        return None
    if _is_valid_nonempty_file(candidate):
        return os.path.relpath(candidate, legacy_root).replace('\\', '/')
    target_name = os.path.basename(norm)
    try:
        matched = _match_filename_normalized(target_name, os.listdir(legacy_root))
        if matched and _is_valid_nonempty_file(os.path.join(legacy_root, matched)):
            return matched
    except OSError:
        pass
    return None


def _send_media_file(directory: str, relpath: str, as_attachment: bool = False):
    mimetype = 'video/mp4' if relpath.lower().endswith('.mp4') else None
    return send_from_directory(
        os.path.abspath(directory),
        relpath,
        as_attachment=as_attachment,
        conditional=True,
        mimetype=mimetype
    )


@app.route('/api/get-videos-db', methods=['GET'])
def get_videos_db():
    db = load_video_db()
    enriched = []
    for raw_item in db:
        item = dict(raw_item)
        folder = item.get('output_folder', 'outputs')
        filename = item.get('filename', '')
        rel_guess = filename
        if folder.startswith('outputs/'):
            sub = folder.split('/', 1)[1]
            rel_guess = f"{sub}/{filename}"
        elif folder == 'outputs-no-lyrics':
            rel_guess = f"no-lyrics/{filename}"

        resolved_rel = _resolve_output_relpath(rel_guess)
        if resolved_rel:
            resolved_dir = os.path.dirname(resolved_rel)
            resolved_folder = f"outputs/{resolved_dir}" if resolved_dir else "outputs"
            item['resolved_folder'] = resolved_folder
            item['play_url'] = _encode_url_path('outputs', resolved_rel)
            item['download_url'] = _encode_url_path('download', resolved_rel)
            item['file_exists'] = True
        else:
            legacy_rel = _resolve_legacy_no_lyrics_relpath(filename)
            if legacy_rel:
                item['resolved_folder'] = 'outputs-no-lyrics'
                item['play_url'] = _encode_url_path('outputs-no-lyrics', legacy_rel)
                item['download_url'] = _encode_url_path('download', 'no-lyrics', legacy_rel)
                item['file_exists'] = True
            else:
                item['resolved_folder'] = folder
                item['play_url'] = _encode_url_path(folder, filename)
                if folder.startswith('outputs/'):
                    item['download_url'] = _encode_url_path('download', folder.split('/', 1)[1], filename)
                elif folder == 'outputs-no-lyrics':
                    item['download_url'] = _encode_url_path('download', 'no-lyrics', filename)
                else:
                    item['download_url'] = _encode_url_path('download', filename)
                item['file_exists'] = False
        enriched.append(item)
    return jsonify({'success': True, 'videos': enriched})


@app.route('/api/update-video-status', methods=['POST'])
def update_video_status():
    data = request.json or {}
    video_id = data.get('id')
    new_status = data.get('status')

    db = load_video_db()
    updated = False
    for item in db:
        if item['id'] == video_id:
            item['status'] = new_status
            updated = True
            break

    if updated:
        save_video_db(db)
        return jsonify({'success': True})
    return jsonify({'success': False, 'error': 'Không tìm thấy video!'}), 404


@app.route('/api/approve-all-pending', methods=['POST'])
def approve_all_pending():
    db = load_video_db()
    count = 0
    for item in db:
        if item.get('status') == 'Chờ duyệt':
            item['status'] = 'Đã duyệt'
            count += 1

    if count > 0:
        save_video_db(db)
    
    return jsonify({'success': True, 'approved_count': count})


@app.route('/media/image-by-name/<filename>')
def get_image_by_name(filename):
    img_folder, _ = QueueService.get_session_folders()
    if not img_folder:
        img_folder, _ = ConfigService.get_configured_folders()

    if img_folder:
        full_path = os.path.join(img_folder, filename)
        if os.path.exists(full_path):
            return send_from_directory(img_folder, filename)
    return "", 404


@app.route('/media/video')
def get_video():
    path = request.args.get('path')
    if path and os.path.exists(path):
        return send_from_directory(os.path.dirname(path), os.path.basename(path))
    return "", 404


@app.route('/outputs/<path:filename>')
def get_output_video(filename):
    resolved = _resolve_output_relpath(filename)
    if resolved:
        return _send_media_file(app.config['OUTPUT_FOLDER'], resolved)
    return "", 404


@app.route('/outputs-no-lyrics/<path:filename>')
def get_output_no_lyrics_video(filename):
    legacy_rel = _resolve_legacy_no_lyrics_relpath(filename)
    if legacy_rel:
        return _send_media_file(app.config['OUTPUT_NO_LYRICS_FOLDER'], legacy_rel)
    resolved = _resolve_output_relpath(f"no-lyrics/{filename}")
    if resolved:
        return _send_media_file(app.config['OUTPUT_FOLDER'], resolved)
    return "", 404


@app.route('/download/<path:filename>')
def download_file(filename):
    resolved = _resolve_output_relpath(filename)
    if resolved:
        return _send_media_file(app.config['OUTPUT_FOLDER'], resolved, as_attachment=True)
    if filename.startswith('no-lyrics/'):
        bare = filename.split('/', 1)[1]
        legacy_rel = _resolve_legacy_no_lyrics_relpath(bare)
        if legacy_rel:
            return _send_media_file(app.config['OUTPUT_NO_LYRICS_FOLDER'], legacy_rel, as_attachment=True)
    return "", 404


@app.route('/download/no-lyrics/<path:filename>')
def download_no_lyrics_file(filename):
    legacy_rel = _resolve_legacy_no_lyrics_relpath(filename)
    if legacy_rel:
        return _send_media_file(app.config['OUTPUT_NO_LYRICS_FOLDER'], legacy_rel, as_attachment=True)
    resolved = _resolve_output_relpath(f"no-lyrics/{filename}")
    if resolved:
        return _send_media_file(app.config['OUTPUT_FOLDER'], resolved, as_attachment=True)
    return "", 404


def open_browser():
    webbrowser.open_new('http://127.0.0.1:5000/')


if __name__ == '__main__':
    threading.Timer(1.2, open_browser).start()
    app.run(debug=False, port=5000)
