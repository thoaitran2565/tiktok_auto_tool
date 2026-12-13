import os
import re
import time
import json
import threading
from datetime import datetime
from typing import Callable, Optional, Dict, Any, List, Tuple

from moviepy import ImageClip, AudioFileClip, VideoFileClip, ColorClip, CompositeVideoClip
from PIL import Image, ImageEnhance, ImageDraw, ImageFont, ImageFilter
import numpy as np

from services.extract_lyrics import extract_raw_lyrics, refine_lyrics_hybrid, get_first_line
from services.progress_manager import progress_manager
from services.telemetry_manager import telemetry_manager
from services.slideshow_service import SlideshowService
from services.ffmpeg_encoder import FFmpegEncoderService
from services.image_bookmark_service import ImageBookmarkService
from services.vocal_separation_service import VocalSeparationService

VIDEOS_DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'videos_db.json')


def _load_lyric_font(font_size: int = 30) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype("arial.ttf", font_size)
    except Exception:
        return ImageFont.load_default()


def _wrap_text_to_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int
) -> List[str]:
    """
    Wraps text cleanly into lines that never exceed `max_width` pixels,
    preserving intentional paragraph line breaks and splitting ultra-long tokens by character.
    """
    wrapped: List[str] = []
    for raw_line in text.split('\n'):
        stripped = raw_line.strip()
        if not stripped:
            if wrapped and wrapped[-1] != "":
                wrapped.append("")
            continue

        words = stripped.split()
        current_line = ""
        for word in words:
            candidate = f"{current_line} {word}".strip() if current_line else word
            if draw.textlength(candidate, font=font) <= max_width:
                current_line = candidate
            else:
                if current_line:
                    wrapped.append(current_line)
                    current_line = ""
                # Handle single unbroken token wider than max_width
                if draw.textlength(word, font=font) > max_width:
                    token_buf = ""
                    for ch in word:
                        if token_buf and draw.textlength(token_buf + ch, font=font) > max_width:
                            wrapped.append(token_buf)
                            token_buf = ch
                        else:
                            token_buf += ch
                    current_line = token_buf
                else:
                    current_line = word
        if current_line:
            wrapped.append(current_line)

    while wrapped and wrapped[-1] == "":
        wrapped.pop()
    return wrapped


def _compute_lyric_pos_y(target_height: int, lyric_height: int) -> int:
    """
    Centers lyrics vertically while keeping tall lyric blocks clear of the upper-right logo (y~260..360).
    """
    centered_y = (target_height - lyric_height) // 2
    return max(0, min(target_height - lyric_height, max(centered_y, 360)))


def create_lyrics_image_pil(text: str, img_width: int = 1080, target_height: int = 1920, font_size: int = 30) -> Image.Image:
    """
    Generate transparent PIL Image containing pixel-wrapped lyrics bounded strictly
    at max 80% of target video height, prioritizing leading/top lines without slicing characters.
    """
    max_allowed_height = int(target_height * 0.80)
    margin_x = 80
    top_y = 40
    bottom_pad = 30
    spacing = 10
    max_text_width = max(100, img_width - 2 * margin_x)

    measure_img = Image.new('RGBA', (img_width, max_allowed_height + 200), (0, 0, 0, 0))
    measure_draw = ImageDraw.Draw(measure_img)
    font = _load_lyric_font(font_size)

    wrapped_lines = _wrap_text_to_width(measure_draw, text, font, max_text_width)
    if not wrapped_lines:
        return Image.new('RGBA', (img_width, 10), (0, 0, 0, 0))

    # Accumulate whole lines top-down strictly within max_allowed_height (80% of frame)
    accepted_lines: List[str] = []
    final_height = top_y + bottom_pad + font_size
    for line in wrapped_lines:
        candidate_lines = accepted_lines + [line]
        candidate_text = "\n".join(candidate_lines)
        bbox = measure_draw.multiline_textbbox((margin_x, top_y), candidate_text, font=font, spacing=spacing)
        needed_h = int(bbox[3] + bottom_pad)
        if accepted_lines and needed_h > max_allowed_height:
            break
        accepted_lines = candidate_lines
        final_height = min(needed_h, max_allowed_height)

    while accepted_lines and accepted_lines[-1] == "":
        accepted_lines.pop()

    final_text = "\n".join(accepted_lines)
    txt_img = Image.new('RGBA', (img_width, max(10, final_height)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(txt_img)

    # Draw black stroke border for readability
    for adj_x, adj_y in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
        draw.multiline_text((margin_x + adj_x, top_y + adj_y), final_text, font=font, fill=(0, 0, 0, 255), spacing=spacing, align="left")

    # Draw white text fill
    draw.multiline_text((margin_x, top_y), final_text, font=font, fill=(255, 255, 255, 255), spacing=spacing, align="left")

    return txt_img


def create_lyrics_image_transparent(text: str, img_width: int = 1080, target_height: int = 1920, font_size: int = 30) -> np.ndarray:
    return np.array(create_lyrics_image_pil(text, img_width, target_height, font_size))


def compose_full_canvas_pil(
    image_path: str,
    full_lyrics: Optional[str] = None,
    logo_path: str = 'logo-text.png',
    target_width: int = 1080,
    target_height: int = 1920
) -> Image.Image:
    """
    Directly composites complete 1080x1920 vertical canvas in Pillow in ~0.03s:
    1. Black matting background
    2. Centered scaled image with 50% brightness reduction
    3. Logo watermark in upper right
    4. Safe-positioned pixel-wrapped transparent lyrics overlay (<= 80% height)
    """
    canvas = Image.new('RGB', (target_width, target_height), (0, 0, 0))

    if os.path.exists(image_path):
        with Image.open(image_path) as raw_img:
            pil_img = raw_img.convert("RGB")
            img_w, img_h = pil_img.size
            ratio = min(target_width / img_w, target_height / img_h)
            new_w = max(1, int(round(img_w * ratio)))
            new_h = max(1, int(round(img_h * ratio)))

            # Resize at full 8-bit tonal precision BEFORE brightness dimming so dark gradients stay smooth & sharp
            resized_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            if new_w > img_w or new_h > img_h:
                resized_img = resized_img.filter(ImageFilter.UnsharpMask(radius=1.0, percent=40, threshold=3))

            enhancer = ImageEnhance.Brightness(resized_img)
            dark_resized = enhancer.enhance(0.5)

            offset_x = (target_width - new_w) // 2
            offset_y = (target_height - new_h) // 2
            canvas.paste(dark_resized, (offset_x, offset_y))

    # Add logo
    if logo_path and os.path.exists(logo_path):
        try:
            with Image.open(logo_path) as logo_raw:
                logo_rgba = logo_raw.convert("RGBA")
                lw, lh = logo_rgba.size
                target_lw = 250
                target_lh = int(lh * (target_lw / lw))
                resized_logo = logo_rgba.resize((target_lw, target_lh), Image.Resampling.LANCZOS)
                pos_x = target_width - target_lw - 100
                pos_y = 260
                canvas.paste(resized_logo, (pos_x, pos_y), mask=resized_logo)
        except Exception as e:
            print(f"⚠️ Logo overlay warning: {e}")

    # Add lyrics
    if full_lyrics and full_lyrics.strip():
        try:
            lyric_pil = create_lyrics_image_pil(full_lyrics, img_width=target_width, target_height=target_height, font_size=30)
            lw, lh = lyric_pil.size
            pos_y = _compute_lyric_pos_y(target_height, lh)
            canvas.paste(lyric_pil, (0, pos_y), mask=lyric_pil)
        except Exception as e:
            print(f"⚠️ Lyrics overlay warning: {e}")

    return canvas


def load_video_db() -> list:
    if not os.path.exists(VIDEOS_DB_FILE):
        return []
    try:
        with open(VIDEOS_DB_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            for item in data:
                if 'output_folder' not in item:
                    item['output_folder'] = 'outputs'
                if 'has_lyrics' not in item:
                    item['has_lyrics'] = True
            return data
    except Exception:
        return []


def save_video_db(data: list):
    try:
        with open(VIDEOS_DB_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        print(f"⚠️ Error saving video db: {e}")


class RenderPipeline:
    """
    Decoupled video rendering pipeline managing 6 sequential observable stages:
    1. audio_extraction
    2. speech_transcription
    3. lyric_refinement
    4. visual_generation
    5. media_encoding
    6. finalization
    """
    def __init__(self, output_folder: str = 'outputs', no_lyrics_folder: Optional[str] = None):
        self.output_folder = output_folder
        self.standard_folder = os.path.join(self.output_folder, 'standard')
        self.substandard_folder = os.path.join(self.output_folder, 'substandard')
        self.no_lyrics_folder = no_lyrics_folder or os.path.join(self.output_folder, 'no-lyrics')
        self.temp_folder = os.path.join(self.output_folder, 'temp')

        for d in (
            self.output_folder,
            self.standard_folder,
            self.substandard_folder,
            self.no_lyrics_folder,
            self.temp_folder,
        ):
            os.makedirs(d, exist_ok=True)

        self._prefetch_cache: Dict[Any, Dict[str, Any]] = {}
        self._prefetch_threads: Dict[Any, threading.Thread] = {}
        self._cancelled_prefetch_ids: set = set()
        self._prefetch_lock = threading.Lock()
        self._cleanup_stale_temp_files()

    def _cleanup_stale_temp_files(self) -> None:
        """Sweeps leftover temp_* or TEMP_MPY_* files in root and top-level outputs/."""
        patterns = ('temp_audio_', 'temp_vocal_', 'temp_canvas_', 'temp_slide_', 'temp_overlay_', 'temp_test_audio_', 'temp_test_vocal_', 'temp_moviepy_', 'TEMP_MPY_')
        for scan_dir in ('.', self.output_folder):
            if not os.path.isdir(scan_dir):
                continue
            try:
                with os.scandir(scan_dir) as it:
                    for entry in it:
                        if entry.is_file() and entry.name.startswith(patterns):
                            try:
                                os.remove(entry.path)
                            except Exception:
                                pass
            except Exception:
                pass

    def _make_run_uid(self) -> str:
        return f"{int(time.time() * 1000) % 1000000}_{threading.get_ident() % 10000}"

    def _cleanup_temp_paths(self, *paths: Optional[str]) -> None:
        for p in paths:
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass

    def _resolve_output_destination(
        self,
        has_lyrics: bool,
        quality_tier: str,
        full_lyrics: str
    ) -> Tuple[str, str, str, str, str]:
        """
        Determines file_prefix, output subfolder name, physical folder path,
        output filename (collision-safe), and absolute/relative output path.
        """
        timestamp = int(time.time())
        if not has_lyrics or quality_tier == "no_lyrics":
            file_prefix = f"Cuộc sống chill {timestamp}"
            target_folder_name = "outputs/no-lyrics"
            target_folder = self.no_lyrics_folder
        else:
            lyric_title = get_first_line(full_lyrics, max_length=100)
            safe_lyric = re.sub(r'[\\/*?:"<>|#]', "", lyric_title).strip() if lyric_title else ""
            file_prefix = safe_lyric if safe_lyric else f"Cuộc sống chill {timestamp}"
            if quality_tier == "standard":
                target_folder_name = "outputs/standard"
                target_folder = self.standard_folder
            else:
                target_folder_name = "outputs/substandard"
                target_folder = self.substandard_folder

        os.makedirs(target_folder, exist_ok=True)
        existing_file_check = os.path.join(target_folder, f"{file_prefix}.mp4")
        output_filename = (
            f"{file_prefix}_{int(time.time() * 1000) % 10000}.mp4"
            if os.path.exists(existing_file_check)
            else f"{file_prefix}.mp4"
        )
        output_path = os.path.join(target_folder, output_filename)
        return file_prefix, target_folder_name, target_folder, output_filename, output_path

    def _compose_static_overlay_png(
        self,
        full_lyrics: str,
        has_lyrics: bool,
        out_path: str,
        logo_path: str = 'logo-text.png',
        target_width: int = 1080,
        target_height: int = 1920
    ) -> Optional[str]:
        """
        Composes a stationary transparent RGBA overlay PNG containing corner logo + centered lyrics
        so slideshow background transitions animate underneath without scrolling text or branding.
        """
        has_logo = bool(logo_path and os.path.exists(logo_path))
        has_text = bool(has_lyrics and full_lyrics)
        if not has_logo and not has_text:
            return None

        overlay = Image.new("RGBA", (target_width, target_height), (0, 0, 0, 0))
        composed_anything = False

        if has_logo:
            try:
                with Image.open(logo_path) as logo_raw:
                    logo_rgba = logo_raw.convert("RGBA")
                    lw, lh = logo_rgba.size
                    if lw > 0:
                        target_lw = 250
                        target_lh = int(lh * (target_lw / lw))
                        resized_logo = logo_rgba.resize((target_lw, target_lh), Image.Resampling.LANCZOS)
                        overlay.paste(resized_logo, (target_width - target_lw - 100, 260), mask=resized_logo)
                        composed_anything = True
            except Exception as ex:
                print(f"⚠️ Lỗi chèn logo lên lớp phủ tĩnh: {ex}")

        if has_text:
            try:
                lyric_pil = create_lyrics_image_pil(
                    full_lyrics,
                    img_width=target_width,
                    target_height=target_height,
                    font_size=30
                )
                _, lh = lyric_pil.size
                pos_y = _compute_lyric_pos_y(target_height, lh)
                overlay.paste(lyric_pil, (0, pos_y), mask=lyric_pil)
                composed_anything = True
            except Exception as ex:
                print(f"⚠️ Lỗi chèn lyrics lên lớp phủ tĩnh: {ex}")

        if not composed_anything:
            return None

        overlay.save(out_path, "PNG")
        return out_path

    def _generate_visual_assets(
        self,
        item_id: Any,
        run_uid: str,
        image_path: str,
        full_lyrics: str,
        has_lyrics: bool,
        is_multi_image: bool,
        image_paths: Optional[List[str]],
        target_width: int = 1080,
        target_height: int = 1920
    ) -> Tuple[str, str, List[str], Optional[str]]:
        """Generates single canvas or background-only slideshow PNG frames + static overlay PNG inside outputs/temp/."""
        os.makedirs(self.temp_folder, exist_ok=True)
        temp_canvas_path = os.path.join(self.temp_folder, f"temp_canvas_{item_id}_{run_uid}.png")
        temp_overlay_path = os.path.join(self.temp_folder, f"temp_overlay_{item_id}_{run_uid}.png")
        temp_slide_paths: List[str] = []

        if is_multi_image and image_paths and len(image_paths) >= 2:
            canvas_mode = "slideshow"
            for s_idx, sp in enumerate(image_paths):
                slide_path = os.path.join(self.temp_folder, f"temp_slide_{item_id}_{run_uid}_{s_idx}.png")
                with Image.open(sp) as simg:
                    # Background-only slide: lyrics & logo live in temp_overlay_path so only photos scroll
                    fitted = SlideshowService.fit_image_vertical(simg.convert('RGB'), target_width, target_height)
                    fitted.save(slide_path, "PNG")
                    temp_slide_paths.append(slide_path)

            saved_overlay = self._compose_static_overlay_png(
                full_lyrics=full_lyrics,
                has_lyrics=has_lyrics,
                out_path=temp_overlay_path,
                logo_path='logo-text.png',
                target_width=target_width,
                target_height=target_height
            )
            return canvas_mode, temp_canvas_path, temp_slide_paths, saved_overlay

        canvas_img = compose_full_canvas_pil(
            image_path=image_path,
            full_lyrics=full_lyrics if has_lyrics else None,
            logo_path='logo-text.png',
            target_width=target_width,
            target_height=target_height
        )
        canvas_img.save(temp_canvas_path, "PNG")
        return "static", temp_canvas_path, temp_slide_paths, None

    def get_prefetch_artifact(self, item_id: Any) -> Optional[Dict[str, Any]]:
        with self._prefetch_lock:
            artifact = self._prefetch_cache.get(item_id)
            if artifact and artifact.get('status') == 'ready':
                audio_path = artifact.get('temp_audio_path', '')
                canvas_path = artifact.get('temp_canvas_path', '')
                slide_paths = artifact.get('temp_slide_paths', [])
                audio_ok = bool(audio_path and os.path.exists(audio_path) and os.path.getsize(audio_path) > 0)
                canvas_ok = os.path.exists(canvas_path) or (bool(slide_paths) and all(os.path.exists(p) for p in slide_paths))
                if audio_ok and canvas_ok:
                    return artifact
        return None

    def pop_prefetch_artifact(self, item_id: Any) -> Optional[Dict[str, Any]]:
        with self._prefetch_lock:
            return self._prefetch_cache.pop(item_id, None)

    def clear_prefetch(self, item_id: Optional[Any] = None):
        with self._prefetch_lock:
            if item_id is not None:
                self._cancelled_prefetch_ids.add(item_id)
                art = self._prefetch_cache.pop(item_id, None)
                if art:
                    self._cleanup_prefetch_files(art)
            else:
                for k, art in list(self._prefetch_cache.items()):
                    self._cancelled_prefetch_ids.add(k)
                    self._cleanup_prefetch_files(art)
                self._prefetch_cache.clear()

    def _cleanup_prefetch_files(self, artifact: Dict[str, Any]):
        self._cleanup_temp_paths(
            artifact.get('temp_audio_path'),
            artifact.get('temp_vocal_path'),
            artifact.get('temp_canvas_path'),
            artifact.get('temp_overlay_path'),
            *(artifact.get('temp_slide_paths', []) or [])
        )

    def pre_fetch_item(
        self,
        item_id: Any,
        video_path: str,
        image_path: str,
        is_multi_image: bool = False,
        image_paths: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Executes Stages 1 to 4 asynchronously for an upcoming queue item inside outputs/temp/.
        """
        with self._prefetch_lock:
            self._cancelled_prefetch_ids.discard(item_id)
            existing = self._prefetch_cache.get(item_id)
            if existing and existing.get('status') == 'ready':
                audio_path = existing.get('temp_audio_path', '')
                canvas_path = existing.get('temp_canvas_path', '')
                slide_paths = existing.get('temp_slide_paths', [])
                if os.path.exists(audio_path) and (os.path.exists(canvas_path) or (bool(slide_paths) and os.path.exists(slide_paths[0]))):
                    return existing
            self._prefetch_cache[item_id] = {'status': 'in_progress', 'started_at': time.time()}

        run_uid = self._make_run_uid()
        video_name = os.path.basename(video_path)
        print(f"\n⚡ [Pre-fetch] Khởi chạy nạp trước B1-4 cho Video #{item_id}: {video_name}")
        os.makedirs(self.temp_folder, exist_ok=True)
        temp_audio_path = os.path.join(self.temp_folder, f"temp_audio_{item_id}_{run_uid}.mp3")
        temp_vocal_path = os.path.join(self.temp_folder, f"temp_vocal_{item_id}_{run_uid}.wav")
        temp_canvas_path = os.path.join(self.temp_folder, f"temp_canvas_{item_id}_{run_uid}.png")
        temp_slide_paths: List[str] = []
        temp_overlay_path: Optional[str] = None
        stage_durations: Dict[str, float] = {}

        try:
            # Stage 1: Audio Extraction
            s1_start = time.time()
            if not os.path.exists(video_path):
                raise FileNotFoundError(f"Video nguồn không còn tồn tại: {video_path}")

            video_clip_input = VideoFileClip(video_path)
            if video_clip_input.audio is None:
                video_clip_input.close()
                raise ValueError("Video không có âm thanh!")

            audio_duration = float(video_clip_input.audio.duration)
            video_clip_input.audio.write_audiofile(temp_audio_path, codec='mp3', logger=None)
            video_clip_input.close()
            if not os.path.exists(temp_audio_path) or os.path.getsize(temp_audio_path) == 0:
                raise FileNotFoundError(f"Không tạo được file âm thanh tạm: {temp_audio_path}")
            stage_durations["audio_extraction"] = time.time() - s1_start

            # Stage 2: Vocal Separation -> outputs/temp/
            s_voc_start = time.time()
            sep_res = VocalSeparationService.separate_vocals(temp_audio_path, temp_vocal_path)
            transcription_audio_path = sep_res.get("vocal_audio_path") or temp_audio_path
            vocal_backend = sep_res.get("backend", "original_fallback")
            stage_durations["vocal_separation"] = time.time() - s_voc_start

            # Stage 3: Whisper Transcription (using isolated vocal audio)
            s2_start = time.time()
            raw_lyrics = extract_raw_lyrics(transcription_audio_path) or ""
            stage_durations["speech_transcription"] = time.time() - s2_start

            # Stage 3: Hybrid Lyric Refinement + Quality Gate
            s3_start = time.time()
            api_start = time.time()
            refined = refine_lyrics_hybrid(raw_lyrics)
            api_latency_ms = (time.time() - api_start) * 1000.0

            full_lyrics = refined["full_lyrics"]
            lyric_source = refined["lyric_source"]
            quality_tier = refined["quality_tier"]
            quality_report = refined["quality_report"]
            has_lyrics = refined["has_lyrics"]

            file_prefix, target_folder_name, target_folder, output_filename, output_path = (
                self._resolve_output_destination(has_lyrics, quality_tier, full_lyrics)
            )
            stage_durations["lyric_refinement"] = time.time() - s3_start

            # Stage 4: Visual Generation
            s4_start = time.time()
            canvas_mode, temp_canvas_path, temp_slide_paths, temp_overlay_path = self._generate_visual_assets(
                item_id=item_id,
                run_uid=run_uid,
                image_path=image_path,
                full_lyrics=full_lyrics,
                has_lyrics=has_lyrics,
                is_multi_image=is_multi_image,
                image_paths=image_paths
            )
            stage_durations["visual_generation"] = time.time() - s4_start

            artifact = {
                "status": "ready",
                "item_id": item_id,
                "temp_audio_path": temp_audio_path,
                "temp_vocal_path": temp_vocal_path,
                "vocal_backend": vocal_backend,
                "audio_duration": audio_duration,
                "raw_lyrics": raw_lyrics,
                "full_lyrics": full_lyrics,
                "lyric_source": lyric_source,
                "quality_tier": quality_tier,
                "quality_report": quality_report,
                "has_lyrics": has_lyrics,
                "file_prefix": file_prefix,
                "target_folder_name": target_folder_name,
                "target_folder": target_folder,
                "output_filename": output_filename,
                "output_path": output_path,
                "canvas_mode": canvas_mode,
                "temp_canvas_path": temp_canvas_path,
                "temp_slide_paths": temp_slide_paths,
                "temp_overlay_path": temp_overlay_path,
                "stage_durations": stage_durations,
                "api_latency_ms": api_latency_ms,
                "ready_at": time.time()
            }

            with self._prefetch_lock:
                if item_id in self._cancelled_prefetch_ids:
                    self._cancelled_prefetch_ids.discard(item_id)
                    self._cleanup_prefetch_files(artifact)
                    return {"status": "cancelled", "item_id": item_id}
                self._prefetch_cache[item_id] = artifact

            print(f"⚡ [Pre-fetch] Hoàn tất nạp trước cho Video #{item_id} ({quality_tier} / {lyric_source})! Sẵn sàng mã hóa.")
            return artifact

        except Exception as ex:
            err_msg = str(ex)
            print(f"⚠️ [Pre-fetch] Lỗi khi nạp trước Video #{item_id}: {err_msg}")
            self._cleanup_temp_paths(temp_audio_path, temp_vocal_path, temp_canvas_path, temp_overlay_path, *temp_slide_paths)
            with self._prefetch_lock:
                self._prefetch_cache[item_id] = {
                    "status": "failed",
                    "item_id": item_id,
                    "error": err_msg
                }
            return {"status": "failed", "item_id": item_id, "error": err_msg}

    def start_prefetch_thread(
        self,
        item_id: Any,
        video_path: str,
        image_path: str,
        is_multi_image: bool = False,
        image_paths: Optional[List[str]] = None
    ) -> threading.Thread:
        """Starts pre_fetch_item in a background daemon thread and tracks it."""
        with self._prefetch_lock:
            existing_thread = self._prefetch_threads.get(item_id)
            if existing_thread and existing_thread.is_alive():
                return existing_thread

            th = threading.Thread(
                target=self.pre_fetch_item,
                args=(item_id, video_path, image_path, is_multi_image, image_paths),
                daemon=True,
                name=f"prefetch_worker_{item_id}"
            )
            self._prefetch_threads[item_id] = th
            th.start()
            return th

    def render(
        self,
        item_id: Any,
        video_path: str,
        image_path: str,
        progress_callback: Optional[Callable[[str, str, Optional[str]], None]] = None,
        is_multi_image: bool = False,
        image_paths: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Execute full render sequence with granular stage timing and observer updates.
        If item was pre-fetched, reuses prepared artifacts cleanly including file_prefix & quality_tier.
        """
        video_name = os.path.basename(video_path)
        input_size_mb = os.path.getsize(video_path) / (1024 * 1024) if os.path.exists(video_path) else 0.0

        stage_durations: Dict[str, float] = {}
        api_latency_ms = 0.0
        start_pipeline_time = time.time()
        run_uid = self._make_run_uid()

        os.makedirs(self.temp_folder, exist_ok=True)
        temp_audio_path = os.path.join(self.temp_folder, f"temp_audio_{item_id}_{run_uid}.mp3")
        temp_vocal_path = os.path.join(self.temp_folder, f"temp_vocal_{item_id}_{run_uid}.wav")
        temp_canvas_path = os.path.join(self.temp_folder, f"temp_canvas_{item_id}_{run_uid}.png")
        temp_slide_paths: List[str] = []
        temp_overlay_path: Optional[str] = None
        temp_moviepy_audio = os.path.join(self.temp_folder, f"temp_moviepy_{item_id}_{run_uid}.m4a")

        # Safe fallback initialization preventing any UnboundLocalError across paths
        file_prefix = os.path.splitext(video_name)[0] or f"Video_{item_id}"
        lyric_source = "None"
        quality_tier = "no_lyrics"
        has_lyrics = False
        full_lyrics = ""
        current_stage = "audio_extraction"

        def notify(stage: str, status: str, err: Optional[str] = None):
            nonlocal current_stage
            current_stage = stage
            progress_manager.update_stage(item_id, stage, status, err)
            if progress_callback:
                progress_callback(stage, status, err)

        try:
            # Check if background pre-fetch is still active; wait up to 30s
            prefetch_thread = None
            with self._prefetch_lock:
                prefetch_thread = self._prefetch_threads.get(item_id)
            if prefetch_thread and prefetch_thread.is_alive():
                print(f"⏳ Đang chờ hoàn tất nạp trước cho Video #{item_id}...")
                prefetch_thread.join(timeout=30)

            prefetched = self.pop_prefetch_artifact(item_id)
            if prefetched:
                # Re-validate existence right after popping atomically
                p_audio = prefetched.get('temp_audio_path', '')
                p_canvas = prefetched.get('temp_canvas_path', '')
                p_slides = prefetched.get('temp_slide_paths', []) or []
                audio_ok = bool(p_audio and os.path.exists(p_audio) and os.path.getsize(p_audio) > 0)
                canvas_ok = os.path.exists(p_canvas) or (bool(p_slides) and all(os.path.exists(p) for p in p_slides))
                if not (prefetched.get('status') == 'ready' and audio_ok and canvas_ok):
                    self._cleanup_prefetch_files(prefetched)
                    prefetched = None

            pipelined = False
            target_width = 1080
            target_height = 1920

            if prefetched:
                pipelined = True
                print(f"⚡ Tái sử dụng dữ liệu nạp trước (Pipelined) cho Video #{item_id}! Bỏ qua B1-4.")
                audio_duration = prefetched['audio_duration']
                temp_audio_path = prefetched['temp_audio_path']
                temp_vocal_path = prefetched.get('temp_vocal_path') or temp_vocal_path
                raw_lyrics = prefetched['raw_lyrics']
                full_lyrics = prefetched['full_lyrics']
                lyric_source = prefetched.get('lyric_source', 'Code')
                quality_tier = prefetched.get('quality_tier', 'standard' if prefetched.get('has_lyrics') else 'no_lyrics')
                has_lyrics = prefetched['has_lyrics']
                target_folder_name = prefetched['target_folder_name']
                target_folder = prefetched['target_folder']
                output_filename = prefetched['output_filename']
                output_path = prefetched['output_path']
                file_prefix = prefetched.get('file_prefix') or os.path.splitext(output_filename)[0]
                canvas_mode = prefetched['canvas_mode']
                temp_canvas_path = prefetched['temp_canvas_path']
                temp_slide_paths = prefetched.get('temp_slide_paths', [])
                temp_overlay_path = prefetched.get('temp_overlay_path')
                stage_durations.update(prefetched.get('stage_durations', {}))
                api_latency_ms = prefetched.get('api_latency_ms', 0.0)

                notify("audio_extraction", "active")
                notify("audio_extraction", "completed")
                notify("vocal_separation", "active")
                notify("vocal_separation", "completed")
                notify("speech_transcription", "active")
                notify("speech_transcription", "completed")
                notify("lyric_refinement", "active")
                notify("lyric_refinement", "completed")
                notify("visual_generation", "active")
                notify("visual_generation", "completed")
            else:
                # -----------------------------------------------------------------
                # STAGE 1: Audio Extraction -> outputs/temp/
                # -----------------------------------------------------------------
                s1_start = time.time()
                notify("audio_extraction", "active")
                print(f"\n[1/7] 🎵 Trích xuất âm thanh: {video_name}")

                if not os.path.exists(video_path):
                    raise FileNotFoundError(f"Video nguồn không còn tồn tại: {video_path}")

                os.makedirs(self.temp_folder, exist_ok=True)
                video_clip_input = VideoFileClip(video_path)
                if video_clip_input.audio is None:
                    video_clip_input.close()
                    raise ValueError("Video không có âm thanh!")

                audio_duration = float(video_clip_input.audio.duration)
                video_clip_input.audio.write_audiofile(temp_audio_path, codec='mp3', logger=None)
                video_clip_input.close()

                if not os.path.exists(temp_audio_path) or os.path.getsize(temp_audio_path) == 0:
                    raise FileNotFoundError(f"Không trích xuất được file âm thanh tạm: {temp_audio_path}")

                stage_durations["audio_extraction"] = time.time() - s1_start
                notify("audio_extraction", "completed")

                # -----------------------------------------------------------------
                # STAGE 2: Vocal Separation -> outputs/temp/
                # -----------------------------------------------------------------
                s_voc_start = time.time()
                notify("vocal_separation", "active")
                print("[2/7] 🎤 Tách giọng hát (Vocal) khỏi nhạc nền...")

                sep_res = VocalSeparationService.separate_vocals(temp_audio_path, temp_vocal_path)
                transcription_audio_path = sep_res.get("vocal_audio_path") or temp_audio_path

                stage_durations["vocal_separation"] = time.time() - s_voc_start
                notify("vocal_separation", "completed")

                # -----------------------------------------------------------------
                # STAGE 3: Speech Transcription (Whisper on isolated vocal track)
                # -----------------------------------------------------------------
                s2_start = time.time()
                notify("speech_transcription", "active")
                print("[3/7] 🎙️ Nhận diện giọng nói bằng Whisper...")

                raw_lyrics = extract_raw_lyrics(transcription_audio_path) or ""

                stage_durations["speech_transcription"] = time.time() - s2_start
                notify("speech_transcription", "completed")

                # -----------------------------------------------------------------
                # STAGE 4: Hybrid Lyric Refinement + Quality Gate
                # -----------------------------------------------------------------
                s3_start = time.time()
                notify("lyric_refinement", "active")

                api_call_start = time.time()
                refined = refine_lyrics_hybrid(raw_lyrics)
                api_latency_ms = (time.time() - api_call_start) * 1000.0

                full_lyrics = refined["full_lyrics"]
                lyric_source = refined["lyric_source"]
                quality_tier = refined["quality_tier"]
                has_lyrics = refined["has_lyrics"]

                file_prefix, target_folder_name, target_folder, output_filename, output_path = (
                    self._resolve_output_destination(has_lyrics, quality_tier, full_lyrics)
                )
                print(f"[4/7] ✨ Lyrics ({lyric_source} -> {quality_tier}): \"{file_prefix}\"")

                stage_durations["lyric_refinement"] = time.time() - s3_start
                notify("lyric_refinement", "completed")

                # -----------------------------------------------------------------
                # STAGE 5: Visual Generation -> outputs/temp/
                # -----------------------------------------------------------------
                s4_start = time.time()
                notify("visual_generation", "active")
                print(f"[5/7] 🎨 Ghép hình ảnh & canvas {'lyrics' if has_lyrics else '(không có lyrics)'}...")

                canvas_mode, temp_canvas_path, temp_slide_paths, temp_overlay_path = self._generate_visual_assets(
                    item_id=item_id,
                    run_uid=run_uid,
                    image_path=image_path,
                    full_lyrics=full_lyrics,
                    has_lyrics=has_lyrics,
                    is_multi_image=is_multi_image,
                    image_paths=image_paths,
                    target_width=target_width,
                    target_height=target_height
                )

                stage_durations["visual_generation"] = time.time() - s4_start
                notify("visual_generation", "completed")

            # Verify temp_audio_path integrity right before Stage 5
            if not os.path.exists(temp_audio_path) or os.path.getsize(temp_audio_path) == 0:
                raise FileNotFoundError(f"Thiếu file âm thanh tạm trước khi mã hóa: {temp_audio_path}")

            # -----------------------------------------------------------------
            # STAGE 5: Media Encoding (High-Speed Direct FFmpeg)
            # -----------------------------------------------------------------
            s5_start = time.time()
            notify("media_encoding", "active")
            print("[6/7] 🎬 Mã hóa video siêu tốc bằng FFmpeg...")
            encoder_info = FFmpegEncoderService.probe_best_encoder()
            active_encoder = encoder_info.get('encoder', 'libx264')

            try:
                if canvas_mode == "slideshow" and temp_slide_paths:
                    FFmpegEncoderService.render_slideshow_video(
                        slide_canvas_paths=temp_slide_paths,
                        audio_path=temp_audio_path,
                        output_path=output_path,
                        total_duration=audio_duration,
                        overlay_path=temp_overlay_path
                    )
                else:
                    FFmpegEncoderService.render_static_video(
                        canvas_path=temp_canvas_path,
                        audio_path=temp_audio_path,
                        output_path=output_path,
                        duration=audio_duration
                    )
            except Exception as ffmpeg_err:
                print(f"⚠️ Native FFmpeg error: {ffmpeg_err}, chuyển sang MoviePy fallback...")
                if not os.path.exists(temp_audio_path):
                    raise FileNotFoundError(f"Không tìm thấy file âm thanh để fallback MoviePy: {temp_audio_path}")

                bg_clip = ColorClip(size=(target_width, target_height), color=(0, 0, 0))
                try:
                    bg_clip = bg_clip.with_duration(audio_duration)
                except AttributeError:
                    bg_clip.duration = audio_duration

                if is_multi_image and image_paths and len(image_paths) >= 2:
                    slideshow_clip = SlideshowService.create_slideshow_clip(
                        image_paths=image_paths,
                        total_duration=audio_duration,
                        width=target_width,
                        height=target_height
                    )
                    clips_to_composite = [bg_clip, slideshow_clip]
                else:
                    pil_img = Image.open(image_path).convert("RGB")
                    enhancer = ImageEnhance.Brightness(pil_img)
                    dark_pil_img = enhancer.enhance(0.5)

                    img_array = np.array(dark_pil_img)
                    image_clip = ImageClip(img_array)
                    try:
                        image_clip = image_clip.with_duration(audio_duration)
                    except AttributeError:
                        image_clip.duration = audio_duration

                    img_w, img_h = image_clip.size
                    ratio = min(target_width / img_w, target_height / img_h)
                    new_w = int(img_w * ratio)
                    new_h = int(img_h * ratio)
                    try:
                        image_clip = image_clip.resized(width=new_w, height=new_h)
                    except AttributeError:
                        image_clip.resize((new_w, new_h))
                    try:
                        image_clip = image_clip.with_position(('center', 'center'))
                    except AttributeError:
                        image_clip.position = ('center', 'center')
                    clips_to_composite = [bg_clip, image_clip]

                if os.path.exists('logo-text.png'):
                    try:
                        logo_clip = ImageClip('logo-text.png')
                        try:
                            logo_clip = logo_clip.with_duration(audio_duration)
                        except AttributeError:
                            logo_clip.duration = audio_duration
                        try:
                            logo_clip = logo_clip.resized(width=250)
                        except AttributeError:
                            logo_clip.resize(width=250)
                        try:
                            logo_clip = logo_clip.with_position((target_width - logo_clip.w - 100, 260))
                        except Exception:
                            pass
                        clips_to_composite.append(logo_clip)
                    except Exception as ex:
                        print(f"⚠️ Logo overlay warning: {ex}")

                if has_lyrics and full_lyrics:
                    try:
                        lyric_array = create_lyrics_image_transparent(full_lyrics, img_width=target_width, target_height=target_height, font_size=30)
                        lh = lyric_array.shape[0]
                        pos_y = _compute_lyric_pos_y(target_height, lh)
                        lyric_clip = ImageClip(lyric_array)
                        try:
                            lyric_clip = lyric_clip.with_duration(audio_duration)
                        except AttributeError:
                            lyric_clip.duration = audio_duration
                        try:
                            lyric_clip = lyric_clip.with_position((0, pos_y))
                        except AttributeError:
                            lyric_clip.position = (0, pos_y)
                        clips_to_composite.append(lyric_clip)
                    except Exception as ex:
                        print(f"⚠️ Lyrics overlay warning: {ex}")

                final_clip = CompositeVideoClip(clips_to_composite)
                try:
                    final_clip = final_clip.with_duration(audio_duration)
                except AttributeError:
                    final_clip.duration = audio_duration

                audio_clip = AudioFileClip(temp_audio_path)
                try:
                    final_clip = final_clip.with_audio(audio_clip)
                except AttributeError:
                    final_clip.audio = audio_clip

                final_clip.write_videofile(
                    output_path,
                    fps=24,
                    codec='libx264',
                    audio_codec='aac',
                    preset='veryfast',
                    bitrate='6000k',
                    ffmpeg_params=[
                        '-crf', '18', '-pix_fmt', 'yuv420p',
                        '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
                        '-movflags', '+faststart'
                    ],
                    threads=4,
                    temp_audiofile=temp_moviepy_audio,
                    remove_temp=True,
                    logger=None
                )
                final_clip.close()
                audio_clip.close()

            stage_durations["media_encoding"] = time.time() - s5_start
            notify("media_encoding", "completed")

            # -----------------------------------------------------------------
            # STAGE 6: Finalization & Cleanup
            # -----------------------------------------------------------------
            s6_start = time.time()
            notify("finalization", "active")

            if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
                raise RuntimeError("File video đầu ra không được tạo thành công hoặc bị rỗng!")

            # Persist rendered image(s) into persistent bookmark file strictly upon render success
            try:
                if is_multi_image and image_paths and len(image_paths) >= 2:
                    img_dir = os.path.dirname(image_paths[0])
                    used_names = [os.path.basename(p) for p in image_paths if p]
                    ImageBookmarkService.mark_used(img_dir, used_names)
                elif image_path:
                    img_dir = os.path.dirname(image_path)
                    ImageBookmarkService.mark_used(img_dir, [os.path.basename(image_path)])
            except Exception as bm_err:
                print(f"⚠️ Bookmark persistence warning: {bm_err}")

            self._cleanup_temp_paths(temp_audio_path, temp_vocal_path, temp_canvas_path, temp_overlay_path, temp_moviepy_audio, *temp_slide_paths)

            if os.path.exists(video_path):
                try:
                    os.remove(video_path)
                except Exception:
                    pass

            # Record into videos_db.json
            video_db = load_video_db()
            video_record = {
                'id': f"vid_{int(datetime.now().timestamp() * 1000)}",
                'filename': output_filename,
                'title': file_prefix,
                'path': os.path.abspath(output_path),
                'output_folder': target_folder_name,
                'quality_tier': quality_tier,
                'lyric_source': lyric_source,
                'has_lyrics': has_lyrics,
                'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'status': 'Chờ duyệt'
            }
            video_db.insert(0, video_record)
            save_video_db(video_db)

            stage_durations["finalization"] = time.time() - s6_start
            total_pipeline_duration = time.time() - start_pipeline_time

            telemetry_manager.record_render(
                video_name=video_name,
                input_duration_s=audio_duration,
                input_size_mb=input_size_mb,
                stage_durations=stage_durations,
                api_latency_ms=api_latency_ms,
                total_duration_s=total_pipeline_duration,
                status="completed",
                encoder_backend=active_encoder,
                pipelined=pipelined,
                speedup_factor=round(180.0 / max(1.0, total_pipeline_duration), 2)
            )

            progress_manager.complete_item(item_id, output_filename)
            notify("finalization", "completed")
            print(f"[7/7] ✅ Hoàn tất: {output_filename} -> {target_folder_name}/ ({int(round(total_pipeline_duration))}s)")

            return {
                "success": True,
                "output_file": output_filename,
                "output_folder": target_folder_name,
                "quality_tier": quality_tier,
                "lyric_source": lyric_source,
                "has_lyrics": has_lyrics,
                "output_path": os.path.abspath(output_path),
                "duration_s": total_pipeline_duration,
                "stage_durations": stage_durations
            }

        except Exception as e:
            err_msg = str(e)
            print(f"❌ Error during stage '{current_stage}': {err_msg}")
            notify(current_stage, "failed", err_msg)
            progress_manager.fail_item(item_id, current_stage, err_msg)

            self._cleanup_temp_paths(temp_audio_path, temp_vocal_path, temp_canvas_path, temp_overlay_path, temp_moviepy_audio, *temp_slide_paths)

            try:
                total_failed_duration = time.time() - start_pipeline_time
                telemetry_manager.record_render(
                    video_name=video_name,
                    input_duration_s=0.0,
                    input_size_mb=input_size_mb,
                    stage_durations=stage_durations,
                    api_latency_ms=api_latency_ms,
                    total_duration_s=total_failed_duration,
                    status="failed"
                )
            except Exception:
                pass

            return {
                "success": False,
                "error": err_msg,
                "failing_stage": current_stage
            }


# Global shared pipeline instance
render_pipeline = RenderPipeline()

