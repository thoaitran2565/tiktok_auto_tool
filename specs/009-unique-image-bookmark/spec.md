# Feature Specification: Unique Non-Repeating Image Selection with Persistent Bookmark

**Feature Branch**: `009-unique-image-bookmark`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "Thay đổi quy tắc chọn ảnh sao cho không có ảnh nào được trùng lại, có thể tạo file bookmark để lưu lịch sử, đảm bảo quá trình chọn ảnh vẫn random từ trong nguồn ảnh nhưng không bao giờ bị trùng"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Guaranteed Non-Repeating Random Image Selection Across Renders (Priority: P1) 🎯 MVP

When the system selects background images for videos—whether during initial queue scanning, single-image random selection, or multi-image slideshow batching—it randomly selects images from the entire configured source image folder while strictly excluding any image already used previously or already assigned to another video in the active queue. Every video receives fresh, visually distinct imagery without duplicates across consecutive renders or application restarts.

**Why this priority**: Directly fulfills the user's core requirement that background images remain randomized yet never repeat across generated videos, eliminating duplicate visual content on social channels.

**Independent Test**: Configure an image folder with N distinct images (e.g., 10 images) and scan/render multiple videos (single-image and slideshow). Verify that no image filename is ever selected twice until the available pool is exhausted.

**Acceptance Scenarios**:

1. **Given** an image directory with unused images and a persistent bookmark history of previously used images, **When** a queue is initialized or a new video is scanned, **Then** each video is assigned a randomly chosen image from the unused pool, with zero duplicates within the queue and zero overlap with the bookmark history.
2. **Given** a multi-image slideshow item or "Chọn ngẫu nhiên" (random pick) action, **When** images are sampled, **Then** all selected images are drawn randomly from the remaining unused images in the entire source directory, without repeating any image currently assigned to other queued items or stored in the bookmark history.

---

### User Story 2 - Persistent Bookmark History File Management (Priority: P1)

The system automatically creates and maintains a persistent bookmark file that records the history of used image files per source image directory. Because selection state survives server restarts, crashes, and new sessions, the user can close the tool, reopen it days later pointing to the same image folder, and continue receiving never-before-used random images.

**Why this priority**: Without persistent storage, restarting the local server would wipe memory and cause previously rendered images to reappear in new videos.

**Independent Test**: Select/render images for a video, restart the application, inspect the persisted bookmark file, and scan new videos. Verify previously recorded images are excluded from random selection across the restart.

**Acceptance Scenarios**:

1. **Given** no bookmark file exists yet, **When** the first image selection or render completes, **Then** the system creates the persistent bookmark file on disk and records the used image identifiers organized by source directory.
2. **Given** the application restarts and loads the same image directory, **When** new videos are queued or random images are requested, **Then** the system reads the bookmark file and excludes all recorded images from the candidate pool.

---

### User Story 3 - Pool Exhaustion Handling & Bookmark Lifecycle Visibility (Priority: P2)

As images are consumed over time, the pool of unused images may eventually approach or reach zero (especially in small folders or high-volume batch runs). The system handles pool exhaustion gracefully according to user preference and exposes clear visibility/controls over the bookmark history state.

**Why this priority**: Ensures batch rendering never crashes or stalls silently when a folder runs out of unused images, and gives users transparent control over their image usage history.

**Independent Test**: Fill a test directory with 5 images, consume all 5 via renders/selections, and request a 6th image. Verify the system executes the defined exhaustion policy cleanly without errors.

**Acceptance Scenarios**:

1. **Given** an image directory where all valid images have already been recorded in the bookmark file, **When** a user scans new videos or requests a random image, **Then** the system executes the configured exhaustion behavior cleanly and communicates status clearly.
2. **Given** a user inspecting the tool interface, **When** viewing image folder settings or history status, **Then** the user can observe/manage bookmark usage state as specified.

---

### Edge Cases

- **Massive image directories (25,000+ files)**: Directory enumeration and unused pool filtering must remain fast and responsive without blocking UI setup or causing timeouts.
- **Deleted or moved images on disk**: If a filename recorded in the bookmark file no longer exists in the image directory, the system must ignore stale entries cleanly during pool intersection without throwing errors.
- **Multiple image folders**: Switching `image_folder` in settings must maintain separate bookmark tracking per folder path (normalized) so using Folder B does not overwrite or conflict with Folder A's history.
- **Corrupted or unreadable bookmark file**: If the bookmark file on disk becomes corrupted or malformed JSON, the system must safely recover by backing up/reinitializing an empty history rather than crashing the render pipeline.
- **Manual user override ("Đổi ảnh" / "Tùy chỉnh ảnh")**: When a user manually picks or rerolls images, the selection tracking must stay consistent without leaking duplicate assignments across active items.
- **Partial pool remaining for slideshow**: If the number of remaining unused images is greater than 0 but strictly less than the requested slideshow count (e.g., 4 unused images left when user requests a 10-image slideshow), the system must warn the user cleanly and halt rather than silently mixing in already-bookmarked duplicates.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST maintain a persistent bookmark file on disk tracking used images scoped by normalized source image folder path.
- **FR-002**: System MUST select single images and multi-image slideshow batches randomly across the **entire** source directory (not restricted to a fixed initial subset such as the first 60 files).
- **FR-003**: System MUST strictly exclude both (a) images recorded in the bookmark file for that folder and (b) images already assigned to other items in the current active queue, ensuring zero duplicate images across renders and within the same queue.
- **FR-004**: System MUST permanently record selected image(s) (both single background image and all slide images in multi-image mode) into the persistent bookmark file ONLY upon successful completion of video rendering, preventing wasted image history if a queue is discarded, rerolled, or failed before completion.
- **FR-005**: System MUST strictly enforce non-repetition on pool exhaustion: when the number of remaining unused images is zero (or insufficient for the requested batch/queue), the system MUST pause/refuse further automatic selection, display a clear warning that new unused images are exhausted, and prompt the user to either reset the bookmark history or add new images to the source directory.
- **FR-006**: System MUST display image bookmark usage statistics (`Đã dùng / Tổng ảnh` and remaining count) and provide a **"Reset lịch sử ảnh"** action button on the main setup toolbar so users can monitor capacity and manually start a fresh cycle when ready.
- **FR-007**: System MUST protect concurrent bookmark file reads/writes using thread-safe locking and atomic persistence so batch or async operations cannot corrupt history data.
- **FR-008**: System MUST ignore stale bookmark entries if source image files are deleted externally when computing available candidates, and safely recover if the bookmark file is malformed.

### Key Entities

- **ImageBookmarkStore**: Persistent structured record storing image selection history keyed by normalized image directory path, including used filenames, timestamps/metadata, and cycle count.
- **UnusedImagePool**: Dynamic runtime set derived by subtracting bookmarked filenames and currently queued filenames from all valid image files in the active directory.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 0% duplicate images occur across all consecutive single-image and multi-image video renders within a full directory cycle (N distinct renders for N images, or N/K distinct slideshow batches).
- **SC-002**: 100% of used image history persists reliably across application restarts without re-selecting previously rendered images.
- **SC-003**: Random selection draws uniformly across the entire image directory (100% of available unused files reachable, eliminating artificial limits like the first 60 files) while keeping queue initialization responsive even on folders with 10,000+ images.
- **SC-004**: Zero crashes or data corruption occur when bookmark files are missing, corrupted, concurrently updated, or when the image pool reaches exhaustion.

## Assumptions

- Image uniqueness is tracked per normalized directory path and filename (consistent with existing `image_name` / `image_folder` separation in the queue and configuration).
- Standard supported image formats remain `.png`, `.jpg`, `.jpeg`, `.webp`.
- Thread-safe file persistence follows existing project conventions (atomic write or lock-protected JSON persistence inside the local workspace/data directory).
