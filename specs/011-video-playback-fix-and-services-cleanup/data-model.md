# Data Model: Web Video Playback Fix & Services Folder Consolidation

**Feature**: `011-video-playback-fix-and-services-cleanup`  
**Date**: 2026-12-12  
**Status**: Completed  

---

## Path & Module Consolidation Mapping

| Artifact / Entity | Legacy Location (Removed) | New Canonical Location | Resolution Rule |
|---|---|---|---|
| Lyrics Module | `extract_lyrics.py` | `services/extract_lyrics.py` | Imported via `services.extract_lyrics` |
| App Config | `config.json` | `services/config.json` | `os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')` |
| Videos Database | `videos_db.json` | `services/videos_db.json` | `os.path.join(os.path.dirname(os.path.abspath(__file__)), 'videos_db.json')` |

---

## Media Playback Resolution Flow

```mermaid
flowchart TD
    A["Request /outputs/<path> or /outputs-no-lyrics/<path> or /download/<path>"] --> B["Validate & Reject Path Traversal (..)"]
    B --> C{"Exact file exists at target path?"}
    C -- "Yes" --> D["Serve File (200 / 206 Partial Content)"]
    C -- "No" --> E["Extract Basename & Search outputs/ Subdirs (skip temp/)"]
    E --> F{"Found in standard / substandard / no-lyrics / ouput-old / kho?"}
    F -- "Yes" --> D
    F -- "No" --> G["Return 404 Not Found"]
```
