import os
import subprocess
import time
from typing import Dict, Any, List, Optional


class FFmpegEncoderService:
    """
    High-Speed Native FFmpeg Media Encoding Engine.
    Detects and leverages hardware acceleration (NVENC, QSV, MediaFoundation)
    with seamless fallback to optimized software encoding (libx264 -preset ultrafast).
    Bypasses MoviePy's slow per-frame Python generator loops for static canvases.
    """

    _cached_encoder_info: Optional[Dict[str, Any]] = None

    @staticmethod
    def _default_x264_args(profile: str = 'max_speed') -> List[str]:
        if (profile or 'max_speed').lower() == 'balanced':
            return [
                '-preset', 'fast', '-crf', '16',
                '-maxrate', '10000k', '-bufsize', '16000k',
                '-profile:v', 'high', '-g', '48'
            ]
        return [
            '-preset', 'veryfast', '-crf', '18',
            '-maxrate', '8000k', '-bufsize', '12000k',
            '-profile:v', 'high', '-g', '48'
        ]

    @classmethod
    def probe_best_encoder(cls, force_reprobe: bool = False, profile: Optional[str] = None) -> Dict[str, Any]:
        """
        Probes the host FFmpeg installation for the fastest available H.264 encoder.
        Enforces explicit Full-HD quality/QP/CRF rate-control across both 'max_speed' and 'balanced'.
        Order of precedence:
        1. h264_nvenc (NVIDIA GPU hardware acceleration)
        2. h264_qsv   (Intel QuickSync Video hardware acceleration)
        3. h264_mf    (Windows MediaFoundation hardware acceleration)
        4. libx264    (High-performance CPU software encoder)
        """
        from services.config_service import ConfigService
        active_profile = (profile or ConfigService.get_performance_profile() or 'max_speed').lower()

        if cls._cached_encoder_info and not force_reprobe:
            if cls._cached_encoder_info.get('profile') == active_profile:
                return cls._cached_encoder_info

        if active_profile == 'balanced':
            nvenc_preset = [
                '-preset', 'p6', '-tune', 'hq', '-rc', 'vbr', '-cq', '17',
                '-b:v', '8000k', '-maxrate', '12000k', '-bufsize', '16000k',
                '-profile:v', 'high', '-g', '48'
            ]
            qsv_preset = [
                '-preset', 'medium', '-global_quality', '16',
                '-max_qp_i', '17', '-max_qp_p', '19',
                '-profile:v', 'high', '-g', '48'
            ]
            mf_preset = ['-rate_control', 'vbr', '-b:v', '8000k', '-maxrate', '12000k', '-g', '48']
        else:
            nvenc_preset = [
                '-preset', 'p4', '-tune', 'hq', '-rc', 'vbr', '-cq', '19',
                '-b:v', '6000k', '-maxrate', '10000k', '-bufsize', '12000k',
                '-profile:v', 'high', '-g', '48'
            ]
            qsv_preset = [
                '-preset', 'faster', '-global_quality', '18',
                '-max_qp_i', '19', '-max_qp_p', '21',
                '-profile:v', 'high', '-g', '48'
            ]
            mf_preset = ['-rate_control', 'vbr', '-b:v', '6000k', '-maxrate', '10000k', '-g', '48']

        x264_preset = cls._default_x264_args(active_profile)

        candidates = [
            {
                'encoder': 'h264_nvenc',
                'name': f"NVIDIA NVENC Hardware ({'Tối đa tốc độ' if active_profile == 'max_speed' else 'Cân bằng'})",
                'is_hardware': True,
                'preset_args': nvenc_preset,
                'test_cmd': ['ffmpeg', '-y', '-f', 'lavfi', '-i', 'nullsrc=s=128x128:d=0.05', '-c:v', 'h264_nvenc', *nvenc_preset, '-f', 'null', '-']
            },
            {
                'encoder': 'h264_qsv',
                'name': f"Intel QuickSync Hardware ({'Tối đa tốc độ' if active_profile == 'max_speed' else 'Cân bằng'})",
                'is_hardware': True,
                'preset_args': qsv_preset,
                'test_cmd': ['ffmpeg', '-y', '-f', 'lavfi', '-i', 'nullsrc=s=128x128:d=0.05', '-c:v', 'h264_qsv', *qsv_preset, '-f', 'null', '-']
            },
            {
                'encoder': 'h264_mf',
                'name': 'Windows MediaFoundation Hardware',
                'is_hardware': True,
                'preset_args': mf_preset,
                'test_cmd': ['ffmpeg', '-y', '-f', 'lavfi', '-i', 'nullsrc=s=128x128:d=0.05', '-c:v', 'h264_mf', *mf_preset, '-f', 'null', '-']
            },
            {
                'encoder': 'libx264',
                'name': f"CPU libx264 ({'veryfast CRF 18' if active_profile == 'max_speed' else 'fast CRF 16'})",
                'is_hardware': False,
                'preset_args': x264_preset,
                'test_cmd': ['ffmpeg', '-y', '-f', 'lavfi', '-i', 'nullsrc=s=128x128:d=0.05', '-c:v', 'libx264', *x264_preset, '-f', 'null', '-']
            }
        ]

        selected = None
        for cand in candidates:
            try:
                creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
                res = subprocess.run(
                    cand['test_cmd'],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=5,
                    creationflags=creationflags
                )
                if res.returncode == 0:
                    selected = {
                        'encoder': cand['encoder'],
                        'name': cand['name'],
                        'is_hardware': cand['is_hardware'],
                        'preset_args': cand['preset_args'],
                        'profile': active_profile
                    }
                    print(f"🚀 [FFmpegEncoder] Đã kích hoạt bộ mã hóa: {cand['name']} ({cand['encoder']})")
                    break
            except Exception as e:
                continue

        if not selected:
            # Default fallback
            selected = {
                'encoder': 'libx264',
                'name': 'CPU libx264 (default)',
                'is_hardware': False,
                'preset_args': x264_preset,
                'profile': active_profile
            }

        cls._cached_encoder_info = selected
        return selected

    @classmethod
    def render_static_video(
        cls,
        canvas_path: str,
        audio_path: str,
        output_path: str,
        duration: float,
        fps: int = 24,
        encoder_override: Optional[str] = None
    ) -> bool:
        """
        Directly renders a vertical MP4 from a pre-composed 1080x1920 canvas image and an audio file
        via native FFmpeg stream looping. Eliminates Python frame evaluation overhead entirely.
        """
        if not os.path.exists(canvas_path):
            raise FileNotFoundError(f"Không tìm thấy file canvas: {canvas_path}")
        if not os.path.exists(audio_path):
            raise FileNotFoundError(f"Không tìm thấy file âm thanh: {audio_path}")

        duration = max(0.5, float(duration))
        info = cls.probe_best_encoder()
        active_profile = info.get('profile', 'max_speed')
        encoder = encoder_override or info['encoder']
        if not encoder_override:
            preset_args = info['preset_args']
        elif encoder_override == 'libx264':
            preset_args = cls._default_x264_args(active_profile)
        else:
            preset_args = info['preset_args']

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

        cmd = [
            'ffmpeg', '-y',
            '-loop', '1',
            '-framerate', str(fps),
            '-i', canvas_path,
            '-i', audio_path,
            '-t', f"{duration:.3f}",
            '-c:v', encoder,
            *preset_args,
            '-pix_fmt', 'yuv420p',
            '-colorspace', 'bt709',
            '-color_primaries', 'bt709',
            '-color_trc', 'bt709',
            '-c:a', 'aac',
            '-b:a', '192k',
            '-ar', '44100',
            '-movflags', '+faststart',
            '-shortest',
            output_path
        ]

        creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        t_start = time.time()
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=180,
            creationflags=creationflags
        )

        if res.returncode != 0:
            err_msg = res.stderr.decode('utf-8', errors='ignore')
            print(f"⚠️ [FFmpegEncoder] Bộ mã hóa {encoder} gặp sự cố: {err_msg[:300]}")
            # Fallback to crisp libx264 CRF encoding if hardware encoder failed
            if encoder != 'libx264':
                print("🔄 [FFmpegEncoder] Tự động chuyển đổi sang phần mềm libx264 (chất lượng cao CRF)...")
                x264_fb_args = cls._default_x264_args(active_profile)
                fallback_cmd = [
                    'ffmpeg', '-y',
                    '-loop', '1',
                    '-framerate', str(fps),
                    '-i', canvas_path,
                    '-i', audio_path,
                    '-t', f"{duration:.3f}",
                    '-c:v', 'libx264',
                    *x264_fb_args,
                    '-pix_fmt', 'yuv420p',
                    '-colorspace', 'bt709',
                    '-color_primaries', 'bt709',
                    '-color_trc', 'bt709',
                    '-c:a', 'aac',
                    '-b:a', '192k',
                    '-ar', '44100',
                    '-movflags', '+faststart',
                    '-shortest',
                    output_path
                ]
                fb_res = subprocess.run(
                    fallback_cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=180,
                    creationflags=creationflags
                )
                if fb_res.returncode != 0:
                    fb_err = fb_res.stderr.decode('utf-8', errors='ignore')
                    raise RuntimeError(f"FFmpeg fallback thất bại: {fb_err[:400]}")
            else:
                raise RuntimeError(f"FFmpeg encode thất bại: {err_msg[:400]}")

        elapsed = time.time() - t_start
        print(f"⚡ [FFmpegEncoder] Mã hóa video tĩnh hoàn tất trong {elapsed:.2f}s ({duration/elapsed:.1f}x thời gian thực)")
        return True

    @classmethod
    def render_slideshow_video(
        cls,
        slide_canvas_paths: List[str],
        audio_path: str,
        output_path: str,
        total_duration: float,
        transition_duration: float = 0.65,
        fps: int = 24,
        overlay_path: Optional[str] = None
    ) -> bool:
        """
        Encodes sequential 1080x1920 slide images with native FFmpeg filtergraph (xfade slideleft)
        and optionally composites a stationary RGBA foreground overlay (lyrics + logo) above all slides.
        """
        valid_slides = [p for p in slide_canvas_paths if p and os.path.exists(p)]
        if not valid_slides:
            raise ValueError("Không có ảnh slideshow hợp lệ để mã hóa!")

        has_overlay = bool(overlay_path and os.path.exists(overlay_path))

        if len(valid_slides) == 1 and not has_overlay:
            return cls.render_static_video(valid_slides[0], audio_path, output_path, total_duration, fps)

        num_slides = len(valid_slides)
        total_duration = max(1.0, float(total_duration))
        interval = total_duration / max(1, num_slides)
        trans_dur = min(transition_duration, max(0.25, interval * 0.35))

        info = cls.probe_best_encoder()
        active_profile = info.get('profile', 'max_speed')
        encoder = info['encoder']
        preset_args = info['preset_args']

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

        # Construct FFmpeg filtergraph
        # Each slide loops for (interval + trans_dur); overlay loops statically over total_duration
        def _build_cmd(enc: str, p_args: List[str]) -> List[str]:
            cmd_list = ['ffmpeg', '-y']
            for p in valid_slides:
                cmd_list.extend(['-loop', '1', '-t', f"{(interval + trans_dur):.3f}", '-i', p])
            if has_overlay:
                cmd_list.extend(['-loop', '1', '-t', f"{(total_duration + 0.5):.3f}", '-i', overlay_path])  # type: ignore[arg-type]
            cmd_list.extend(['-i', audio_path])

            filter_parts = []
            last_out = "0:v"
            for i in range(1, num_slides):
                curr_in = f"{i}:v"
                next_out = f"v{i}"
                offset = i * interval
                filter_parts.append(
                    f"[{last_out}][{curr_in}]xfade=transition=slideleft:duration={trans_dur:.3f}:offset={offset:.3f}[{next_out}]"
                )
                last_out = next_out

            if has_overlay:
                overlay_idx = num_slides
                final_out = "v_final"
                filter_parts.append(f"[{last_out}][{overlay_idx}:v]overlay=0:0:eof_action=repeat:shortest=1[{final_out}]")
                last_out = final_out
                audio_idx = num_slides + 1
            else:
                audio_idx = num_slides

            filter_graph = ";".join(filter_parts)

            cmd_list.extend([
                '-filter_complex', filter_graph,
                '-map', f"[{last_out}]",
                '-map', f"{audio_idx}:a",
                '-t', f"{total_duration:.3f}",
                '-c:v', enc,
                *p_args,
                '-pix_fmt', 'yuv420p',
                '-colorspace', 'bt709',
                '-color_primaries', 'bt709',
                '-color_trc', 'bt709',
                '-c:a', 'aac',
                '-b:a', '192k',
                '-ar', '44100',
                '-movflags', '+faststart',
                '-shortest',
                output_path
            ])
            return cmd_list

        cmd = _build_cmd(encoder, preset_args)
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        t_start = time.time()
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=240,
            creationflags=creationflags
        )

        if res.returncode != 0:
            # Fallback to high-clarity software encoding with filtergraph
            cmd_fb = _build_cmd('libx264', cls._default_x264_args(active_profile))
            fb_res = subprocess.run(
                cmd_fb,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=240,
                creationflags=creationflags
            )
            if fb_res.returncode != 0:
                err_msg = fb_res.stderr.decode('utf-8', errors='ignore')
                raise RuntimeError(f"FFmpeg slideshow encode thất bại: {err_msg[:400]}")

        elapsed = time.time() - t_start
        print(f"⚡ [FFmpegEncoder] Mã hóa slideshow {num_slides} ảnh hoàn tất trong {elapsed:.2f}s ({total_duration/elapsed:.1f}x)")
        return True

