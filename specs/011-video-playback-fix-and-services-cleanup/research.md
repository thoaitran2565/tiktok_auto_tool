# Phase 0 Research: Web Video Playback Fix & Services Folder Consolidation

**Feature**: `011-video-playback-fix-and-services-cleanup`  
**Date**: 2026-12-12  
**Status**: Completed  

---

## Root Cause Findings & Technical Decisions

### Decision 1: Smart Output Subdirectory Video Resolver (`_resolve_output_file`)

- **Context**: In Feature 010, videos were routed into `outputs/standard/`, `outputs/substandard/`, and `outputs/no-lyrics/`, while older videos in the workspace were moved by the user into `outputs/ouput-old/` and `outputs/kho/...` (and root `outputs-no-lyrics/` no longer exists). Legacy entries in `videos_db.json` still record `"output_folder": "outputs"` or `"outputs-no-lyrics"`, causing `/outputs/<filename>` and `/outputs-no-lyrics/<filename>` to return HTTP `404` when clicked in `/manage` or `/`.
- **Decision**: Implement `_resolve_output_file(relative_path: str) -> Optional[str]` inside `app.py` (or helper):
  1. Normalize and reject any `..` or absolute path escape outside `OUTPUT_FOLDER` (`os.path.abspath(OUTPUT_FOLDER)`).
  2. First check exact relative match `os.path.join(OUTPUT_FOLDER, relative_path)`.
  3. If missing, extract `target_basename = os.path.basename(relative_path)` and search priority subdirectories (`standard`, `substandard`, `no-lyrics`, `ouput-old`) and then walk remaining subdirectories under `outputs/` (explicitly skipping `temp`!).
  4. Apply identical fallback lookup in `GET /outputs/<path:filename>`, `GET /outputs-no-lyrics/<path:filename>`, `GET /download/<path:filename>`, `GET /download/no-lyrics/<path:filename>`, and `/api/get-videos-db` (enriching `play_url` and `download_url` cleanly).
- **Rationale**: Zero 404 failures for both newly rendered subdirectory videos AND legacy/relocated records regardless of which non-temp `outputs/` subfolder holds the file.
- **Alternatives Considered**:
  - *Rewriting all historical entries in `videos_db.json` once*: Fragile if the user later drags videos into `outputs/kho/...` manually; runtime resolution works dynamically every time.

---

### Decision 2: URL-Safe Encoding & Safe ID-Based Modal Handlers

- **Context**: Lyric-based MP4 filenames frequently contain `'`, `"`, `#`, `?`, `&`, `%`, and spaces. Previously:
  - `app.py` built `video_url = f"/{folder}/{result.get('output_file')}"` without `urllib.parse.quote`.
  - `templates/index.html` preferred unencoded `data.video_url` over `encodeURIComponent`.
  - `templates/index.html` and `templates/manage.html` interpolated raw filenames directly into HTML `onclick="openMediaModal('video', '${videoUrl}', '${item.output_file}')"` and `onclick="playVideo('${vid.id}', '${vid.filename}', ...)"`, breaking JavaScript syntax whenever a filename contained an apostrophe (`'`) or quote (`"`).
- **Decision**:
  - In `app.py`: encode URL path segments with `urllib.parse.quote(segment, safe='')` when constructing `video_url` and `download_url`.
  - In `templates/index.html` and `templates/manage.html`: replace string-interpolated `onclick` handlers with safe ID lookups (`openResultVideo(${item.id})` and `playVideoById('${vid.id}')`) that retrieve the object from `rawQueueData` / `allVideos` and safely pass encoded `encodeURIComponent` URLs to `video.src` and `innerText` to modal titles.
- **Rationale**: Completely eliminates syntax breakages and URL truncation at `?` or `#`.

---

### Decision 3: Canonical Module & Data Relocation Inside `services/`

- **Context**: User explicitly requested moving `extract_lyrics.py`, `config.json`, and `videos_db.json` from repository root into `services/`.
- **Decision**:
  1. Move `extract_lyrics.py` -> `services/extract_lyrics.py`, update imports in `app.py`, `services/render_pipeline.py`, and `scratch/*.py` to `from services.extract_lyrics import ...`.
  2. Move `config.json` -> `services/config.json`, update `CONFIG_FILE` in `services/config_service.py` to `os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')`.
  3. Move `videos_db.json` -> `services/videos_db.json`, update `VIDEOS_DB_FILE` in `services/render_pipeline.py` to `os.path.join(os.path.dirname(os.path.abspath(__file__)), 'videos_db.json')`.
  4. Remove the original root files cleanly so zero stale duplicate state files remain in project root.
- **Rationale**: Using `__file__`-relative resolution inside `services/` makes `ConfigService` and `videos_db` immune to changes in current working directory (CWD) and prevents split-brain config/database updates.
