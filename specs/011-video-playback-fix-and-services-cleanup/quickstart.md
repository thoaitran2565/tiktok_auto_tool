# Quickstart Validation Guide: Web Video Playback Fix & Services Folder Consolidation

**Feature**: `011-video-playback-fix-and-services-cleanup`  
**Date**: 2026-12-12  

---

## 1. Prerequisites

- Python environment with Flask, MoviePy, Pillow installed.

---

## 2. Validation Scenarios

### Scenario 1: Consolidated `services/` Files & Clean Root
1. Inspect repository root and `services/`.
2. **Verify**:
   - `services/extract_lyrics.py`, `services/config.json`, and `services/videos_db.json` exist.
   - Root copies (`extract_lyrics.py`, `config.json`, `videos_db.json`) do NOT exist.
   - `GET /api/get-config` reads from `services/config.json` and `GET /api/get-videos-db` reads from `services/videos_db.json` cleanly.

### Scenario 2: Web Playback Across Subfolders & Special Characters
1. Start or test Flask app against `outputs/` containing videos in `outputs/standard/`, `outputs/substandard/`, `outputs/no-lyrics/`, and relocated subfolders (`outputs/ouput-old/` or `outputs/kho/...`), including filenames with `'`, `?`, `#`, spaces, and Vietnamese diacritics.
2. **Verify**:
   - Requests to `/outputs/<path>` and `/outputs-no-lyrics/<path>` (both direct and relocated legacy paths) return `200 OK` (and `404` for files only in `outputs/temp/` or `..` traversal attempts).
   - `POST /api/render-single` and `GET /api/get-videos-db` return properly percent-encoded `video_url` / `play_url` / `download_url`.
   - Inline HTML in `index.html` and `manage.html` uses safe ID lookups (`openResultVideo(...)` / `playVideoById(...)`) free of raw filename interpolation.
