# Data Model: Lyrics Quality Pipeline, Render Bug Fixes & Structured Output Directory

**Feature**: `010-lyrics-quality-and-output-structure`  
**Date**: 2026-12-12  
**Status**: Completed  

---

## Entities & Schemas

### 1. `LyricsEvaluationResult`

Returned by `evaluate_lyrics_quality()` and attached to lyric processing pipelines.

| Field | Type | Description |
|---|---|---|
| `is_acceptable` | `bool` | `True` when text meets formatting & content standards for direct video rendering |
| `tier` | `str` | Quality classification: `"standard"`, `"substandard"`, or `"no_lyrics"` |
| `reasons` | `List[str]` | Machine/human-readable failure codes (e.g., `["single_line_crammed", "too_short"]`) |
| `line_count` | `int` | Number of non-empty lines |
| `word_count` | `int` | Total whitespace-delimited words |
| `char_count` | `int` | Total non-whitespace characters |
| `max_line_chars` | `int` | Length of the longest single line |

---

### 2. `RenderPipelineConfig` / Directory Layout

Rooted cleanly inside `outputs/`:

| Directory Constant | Relative Path | Purpose |
|---|---|---|
| `OUTPUT_FOLDER` | `outputs` | Root output container |
| `STANDARD_FOLDER` | `outputs/standard` | Videos passing lyrics quality standards |
| `SUBSTANDARD_FOLDER` | `outputs/substandard` | Videos with lyrics failing quality standards (short, fragmented, etc.) |
| `NO_LYRICS_FOLDER` | `outputs/no-lyrics` | Videos without lyrics (`Cuộc sống chill [timestamp].mp4`) |
| `TEMP_FOLDER` | `outputs/temp` | All scratch MP3s, PNG canvases, slides, test scratches, and MoviePy temp audio |

---

### 3. Extended Video Database & Queue Records (`videos_db.json`, `QueueService`)

| Field | Type | Description |
|---|---|---|
| `output_folder` | `str` | `'outputs/standard'`, `'outputs/substandard'`, or `'outputs/no-lyrics'` (legacy `'outputs'` / `'outputs-no-lyrics'` preserved) |
| `quality_tier` | `str` | `'standard'`, `'substandard'`, or `'no_lyrics'` |
| `lyric_source` | `str` | `'AI'`, `'Code'`, `'Original'`, or `'None'` |
| `title` | `str` | Song title or `'Cuộc sống chill [timestamp]'` |
| `file_prefix` | `str` | Stored explicitly in `pre_fetch_item()` artifact so pipelined Stage 6 never raises `UnboundLocalError` |

---

## Decision & Classification Workflow

```mermaid
flowchart TD
    A["Raw Transcript (Whisper)"] --> B{"Valid non-noise speech?"}
    B -- "No" --> C["tier = 'no_lyrics' | Skip lyric overlay"]
    C --> D["Save -> outputs/no-lyrics/Cuộc sống chill [ts].mp4"]

    B -- "Yes" --> E["Call Gemini API (timeout 8s)"]
    E --> F["evaluate_lyrics_quality(api_text, raw_text)"]
    F -- "Acceptable" --> G["Use AI Lyrics (source = 'AI')"]
    F -- "Failed / Timeout / Substandard" --> H["Run format_lyrics_by_code(raw_text) (source = 'Code')"]
    
    H --> I{"Empty after promo strip?"}
    I -- "Yes" --> C
    I -- "No" --> J["Re-evaluate final formatted lyrics"]
    G --> J
    
    J --> K{"Meets Standard Criteria? (>=2 lines, >=6 words / 25 chars)"}
    K -- "Yes" --> L["Render w/ Wrap + 80% Cap -> outputs/standard/"]
    K -- "No" --> M["Render w/ Wrap + 80% Cap -> outputs/substandard/"]
```
