# Data Model: Unique Non-Repeating Image Selection with Persistent Bookmark

**Feature**: `009-unique-image-bookmark`  
**Date**: 2026-12-07  
**Status**: Completed  

---

## Entities & Schemas

### 1. Persistent Store: `data/image_bookmarks.json`

Root JSON object mapping normalized directory paths (`str`) to folder bookmark records:

```json
{
  "D:\\Ảnh\\Ảnh đã tải": {
    "folder_path": "D:\\Ảnh\\Ảnh đã tải",
    "used_images": [
      "img_0042.jpg",
      "sunset_bg.png"
    ],
    "cycle_count": 1,
    "last_updated": "2026-12-07 17:15:30",
    "last_reset_at": null
  }
}
```

#### Field Constraints:
- `folder_path` (`str`): Original display path of the folder. Top-level dict key is normalized via `os.path.normcase(os.path.abspath(path.strip()))`.
- `used_images` (`List[str]`): Deduplicated list of image filenames already rendered in the current cycle. Order preserved chronologically.
- `cycle_count` (`int`): 1-based counter incremented each time user resets bookmark history.
- `last_updated` (`str`): Local ISO/readable timestamp of last mutation.
- `last_reset_at` (`Optional[str]`): Timestamp of most recent manual reset, or `null`.

---

### 2. Runtime DTO: `BookmarkStats`

Computed dynamically by intersecting `used_images` against actual files currently present in the folder (`all_images`).

| Field | Type | Description |
|---|---|---|
| `image_folder` | `str` | Configured folder path |
| `total_images` | `int` | Count of valid `.png/.jpg/.jpeg/.webp` files currently on disk |
| `used_count` | `int` | Count of `used_images` that currently exist on disk (`len(all_set & used_set)`) |
| `active_queued_count` | `int` | Count of distinct unused images currently reserved in active non-completed queue items |
| `remaining_count` | `int` | `max(0, total_images - used_count)` (available unrendered images) |
| `unassigned_remaining_count` | `int` | `max(0, total_images - used_count - active_queued_count)` (strictly free to assign) |
| `cycle_count` | `int` | Current bookmark cycle number |
| `is_exhausted` | `bool` | `True` when `remaining_count == 0` (or `unassigned_remaining_count == 0` when picking new images) |

---

### 3. Queue Item Extensions (`QueueService`)

Added/updated attributes on items in `_session_data['queue']`:

| Field | Type | Default | Description |
|---|---|---|---|
| `image_exhausted` | `bool` | `False` | `True` if folder ran out of unused images before assigning this item |

---

## State & Selection Lifecycle

```mermaid
flowchart TD
    A["Request Unused Image(s)"] --> B["Scan all valid images in folder (os.scandir)"]
    B --> C["Load Bookmarked Used Set (data/image_bookmarks.json)"]
    C --> D["Collect Active Queue Assigned Set (QueueService)"]
    D --> E["Unused Pool = All - Bookmarked - ActiveAssigned"]
    E --> F{"len(Unused Pool) >= requested?"}
    
    F -- "Yes" --> G["random.sample(Unused Pool, requested)"]
    G --> H["Assign to Queue Item(s) in memory"]
    H --> I{"Render Video Succeeds?"}
    I -- "Yes" --> J["Atomic Mark Used -> data/image_bookmarks.json"]
    I -- "No / Cancelled / Reroll" --> K["Not saved to bookmark; released back to pool"]
    
    F -- "No (Pool Exhausted)" --> L["Reject / Pause Assignment with Exhausted Warning"]
    L --> M{"User Action?"}
    M -- "Click Reset Bookmark" --> N["Clear folder used_images & cycle_count += 1"]
    M -- "Add More Images to Folder" --> A
```
