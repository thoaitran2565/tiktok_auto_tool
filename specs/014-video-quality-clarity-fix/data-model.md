# Data Model: Feature 014

**Feature**: `014-video-quality-clarity-fix`  
**Date**: 2026-12-13

## 1. Encoder Quality Profile Matrix (`FFmpegEncoderService`)

Each backend entry returned by `probe_best_encoder(profile=...)` maps `'max_speed'` and `'balanced'` to explicit quality-enforced FFmpeg arguments:

| Backend | `max_speed` Quality Args | `balanced` Quality Args | Notes |
|---------|--------------------------|-------------------------|-------|
| `h264_nvenc` | `-preset p4 -tune hq -rc vbr -cq 19 -b:v 6000k -maxrate 10000k -bufsize 12000k -profile:v high -g 48` | `-preset p6 -tune hq -rc vbr -cq 17 -b:v 8000k -maxrate 12000k -bufsize 16000k -profile:v high -g 48` | Constant quality VBR w/ high bitrate ceiling |
| `h264_qsv` | `-preset faster -global_quality 18 -max_qp_i 19 -max_qp_p 21 -profile:v high -g 48` | `-preset medium -global_quality 16 -max_qp_i 17 -max_qp_p 19 -profile:v high -g 48` | Prevents QSV ~92 kbps ultra-low QP collapse |
| `h264_mf` | `-rate_control vbr -b:v 6000k -maxrate 10000k -g 48` | `-rate_control vbr -b:v 8000k -maxrate 12000k -g 48` | Enforces 6–8 Mbps VBR floor |
| `libx264` | `-preset veryfast -crf 18 -maxrate 8000k -bufsize 12000k -profile:v high -g 48` | `-preset fast -crf 16 -maxrate 10000k -bufsize 16000k -profile:v high -g 48` | Used directly and for hardware failure fallback |

**Global Output Color & Container Invariants**:
- `-pix_fmt yuv420p`
- `-colorspace bt709 -color_primaries bt709 -color_trc bt709`
- `-movflags +faststart`
- `1080x1920`, `24 fps`
