# Feature Specification: Batch Controls, Test Hub, Slideshow Lyrics Fix & Playback Reliability

**Feature Branch**: `012-batch-controls-slideshow-playback`  
**Created**: 2026-12-12  
**Status**: Draft  
**Input**: User description: "1. thông báo khi render hết video; 2. thêm nút bật nhiều ảnh hàng loạt cho tất cả video, vẫn giữ nút bật tắt cho từng video, bật nút này thì sẽ tự động bật hết cho tất cả video (có loading nếu nhiều video), cũng đảm bảo lưu lịch sử ảnh để không bị trùng và lưu setting lại cho các lần mở tool sau; 3. sửa Lỗi xem video cái được cái không; 4. nút test lyrics đổi thành nút test chuyển sang 1 trang mới, trong trang có nút test lyrics, sau này sẽ có thêm nhiều phần test khác nhau trong đó; 5. đối với video nhiều ảnh, lyrics bị cuộn theo khi cuộn ảnh, hãy cho lyrics cố định vị trí, chỉ có ảnh là trượt qua thôi; 6. chỉnh sửa hàm lyrics video bằng code: ngoại trừ dùng như cách hiện tại để canh xuống dòng thì có thể dựa vào từ viết hoa để biết nó là từ đầu dòng"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Reliable Video Playback Across All Rendered & Archived Videos (Priority: P1)

As a content creator reviewing finished videos from both the main render queue and the video management page, every playable video on disk must open, buffer, seek, and play smoothly inside the preview modal—and if a file was manually deleted or corrupted on disk, the interface must clearly report its status rather than failing silently or working inconsistently ("cái được cái không").

**Why this priority**: Inability to preview finished videos blocks the core review/approval workflow and undermines trust in rendered outputs.

**Independent Test**: Open both the render dashboard and video management page, play 10+ consecutive videos across all output tiers (`standard`, `substandard`, `no-lyrics`, relocated/archive subfolders, single-image, multi-image slideshow, and filenames with spaces/Vietnamese diacritics/special punctuation), plus test one missing-file entry to confirm clear error feedback.

**Acceptance Scenarios**:

1. **Given** rendered videos exist across output folders (including single-image and multi-image videos, Unicode names, and relocated subfolders), **When** the user clicks "Xem video" or "Xem" on any video, **Then** the preview modal loads immediately, streams video and audio cleanly, supports seeking, and never leaves a blank/stuck player.
2. **Given** a user opens multiple videos one after another in the same browser session, **When** switching quickly between different videos, **Then** the previous video stops cleanly, the new video source resets and plays reliably every time without cache or state collisions.
3. **Given** a video entry in the library whose file was removed from disk or is unreadable, **When** the user attempts to view it, **Then** the system displays an explicit, helpful message explaining that the file could not be found or loaded rather than showing an unresponsive player.

---

### User Story 2 - Fixed Overlay Lyrics During Multi-Image Slideshow Transitions (Priority: P1)

As a creator using multi-image slideshow mode, when background images slide horizontally from right to left across the screen, the lyrics overlay (and branding overlay) must remain completely stationary in its fixed position on screen so viewers can read the lyrics comfortably without text flying across the screen with every image transition.

**Why this priority**: Moving lyrics makes multi-image videos dizzying and unreadable on mobile feeds, negating the visual quality of slideshow videos.

**Independent Test**: Render a multi-image video (e.g., 5 images with lyrics) and inspect frames across image transition boundaries; verify that only the background images slide horizontally while lyrics and logo stay locked at constant pixel coordinates throughout the entire video duration.

**Acceptance Scenarios**:

1. **Given** a multi-image video with extracted lyrics, **When** the system renders the video with horizontal slide transitions between images, **Then** every transition animates only the background image layer while the lyrics text and corner logo remain motionless in their fixed overlay positions.
2. **Given** a multi-image video without lyrics, **When** the system renders the slideshow, **Then** the background images transition smoothly while any corner logo stays stationary.

---

### User Story 3 - Batch Multi-Image Toggle With Loading Feedback, Persistent Settings & No Duplicate Images (Priority: P1)

As a creator processing large batches of videos, I want a single master control to turn multi-image mode ON or OFF for all unlocked videos in the queue at once—showing a clear loading indicator when many videos are being populated—while preserving each video's individual toggle, guaranteeing unique non-overlapping images against persistent bookmark history, and remembering my batch preference the next time I open the tool.

**Why this priority**: Manually clicking multi-image toggles on dozens of queued videos is tedious; batch control with persistent preference saves repetitive setup on every session while maintaining strict zero-duplicate guarantees.

**Independent Test**: Load a queue of 10+ videos, enable the global multi-image toggle, observe the loading indicator while batches are assigned, verify zero image overlap across all queued videos and persisted bookmark history, toggle one individual item OFF to verify override works, restart the tool/reload the page, rescan folders, and verify the global multi-image preference persists and auto-applies.

**Acceptance Scenarios**:

1. **Given** a queue of unlocked videos, **When** the user turns ON the "Bật nhiều ảnh hàng loạt" control, **Then** the system displays a loading state while processing, enables multi-image mode for all unlocked queued videos, and assigns distinct unused images to every video without duplicating images within a video, across videos in the queue, or against previously rendered bookmark history.
2. **Given** the global multi-image setting is enabled or disabled by the user, **When** the user closes and reopens the tool later and scans folders, **Then** the saved setting is restored in the UI and automatically applied to newly scanned pending items.
3. **Given** global multi-image mode is active, **When** the user toggles an individual video's multi-image switch ON or OFF (or adjusts its image count / rerolls images), **Then** that specific video updates independently without breaking already-locked rendered videos or causing image duplicates across the queue.
4. **Given** the unused image inventory runs low before every queued video can receive a full multi-image batch, **When** batch activation runs, **Then** the system stops gracefully once unused images are exhausted, assigns as many complete items as inventory allows without duplicates, and alerts the user clearly to reset bookmarks or add images.

---

### User Story 4 - Completion Notification When Batch Rendering Finishes (Priority: P2)

As a creator running a long render queue in the background, I want to receive a clear notification when the entire render batch finishes so I immediately know all videos are ready for review without constantly watching the screen.

**Why this priority**: Batch renders run unattended for many minutes; an explicit completion signal eliminates idle waiting time.

**Independent Test**: Run a batch render of 2+ videos to natural completion and verify that a clear completion notification (in-app alert/toast summary with completed and failed counts, plus optional desktop/audio notification when available) triggers automatically upon completion of the final item—and does not falsely trigger when the user manually pauses early.

**Acceptance Scenarios**:

1. **Given** a batch render is running, **When** the final video in the queue completes and no pending renderable videos remain, **Then** the system presents a prominent completion notification summarizing total completed (and any failed) videos and updates the interface status accordingly.
2. **Given** the user clicks "Dừng Lại" to pause mid-batch, **When** the current item finishes and the loop stops with remaining pending items, **Then** the system does NOT fire the "render hết tất cả video" completion notification.

---

### User Story 5 - Capitalization-Aware Code Lyric Line Formatting (Priority: P2)

As a creator whose videos frequently rely on code-based lyric formatting when speech recognition omits punctuation, the line-breaking formatter should recognize capitalized words inside an unpunctuated transcript as likely beginnings of new lyric lines—working alongside existing punctuation and balanced character-length rules—so lyrics wrap into natural verse lines.

**Why this priority**: Speech-to-text transcripts for sung Vietnamese often capitalize new phrases without inserting periods or commas; breaking before capitalized starter words produces much cleaner verse phrasing.

**Independent Test**: Pass unpunctuated multi-sentence lyrics containing capitalized phrase starters (e.g., `"Hôm nay trời nhiều mây Chợt nhớ em thật nhiều Đêm nay anh cô đơn"`) through the code formatter and verify lines break cleanly before each capitalized starter word while preserving punctuation splitting and balanced length caps.

**Acceptance Scenarios**:

1. **Given** raw lyrics lacking punctuation where new phrases begin with a capitalized word, **When** the code-based lyric formatter processes the text, **Then** it treats mid-line capitalized phrase-starting words as line-break boundaries (while still honoring punctuation breaks and max line length limits).
2. **Given** a lyric line containing edge cases such as uppercase acronyms, emphatic all-caps segments, or multiple adjacent capitalized tokens (e.g., proper names like `"Hà Nội"` or `"Sài Gòn"`), **When** formatted, **Then** the formatter avoids creating awkward single-word orphans or splitting consecutive capitalized proper names needlessly.

---

### User Story 6 - Extensible Test Hub Navigation Page (Priority: P3)

As a developer and power user testing different pipeline capabilities, the main navigation button should be renamed from "Test Lyrics" to "Test" and navigate to a dedicated Test Hub page containing modular test options—starting with the existing "Test Lyrics" tool—so future diagnostic and testing modules can be added cleanly in one place.

**Why this priority**: Keeps the primary production workspace uncluttered while organizing testing utilities under a scalable hub structure.

**Independent Test**: Click "Test" on the main header (and management page header), confirm navigation to the Test Hub page, click "Test Lyrics", and verify full access to the lyrics testing interface and batch scan/extract flow.

**Acceptance Scenarios**:

1. **Given** a user is on the main page or video management page, **When** they click the "Test" button in the top navigation bar, **Then** they land on the Test Hub page displaying available test sections (including a clear "Test Lyrics" entry) with room for additional future test modules.
2. **Given** the user is on the Test Hub page, **When** they click "Test Lyrics", **Then** the lyrics testing workspace opens and operates identically to the prior lyrics test capability (scanning videos, running lyric extraction/quality preview without full video export).

---

### Edge Cases

- What happens when batch multi-image toggle is triggered while some items in the queue are already "Hoàn thành" (locked) or currently rendering? Locked and active rendering items MUST remain untouched; only unlocked non-rendered items are updated.
- What happens if two browser tabs or repeated rapid clicks trigger batch multi-image toggling? Concurrent requests must be guarded and the UI button disabled with a loading spinner until completion.
- What happens if a multi-image video has 0 valid images or falls back during rendering? Standard error/fallback handling applies without crashing.
- What happens if a lyric string has all-caps text (e.g., `"EM ƠI HÃY QUAY VỀ"`)? Capitalization-based line splitting MUST NOT break after every single uppercase word; it should fall back to normal length/clause wrapping when most tokens are uppercase.
- What happens if the browser denies desktop notification permissions when a batch finishes? The in-app completion toast/banner and summary dialog still appear reliably without throwing errors.
- What happens when a video was rendered prior to encoding improvements vs newly rendered? Both newly rendered MP4s (with web-streaming optimization) and existing valid MP4s on disk must play reliably via range-capable serving, while missing/broken files report clear diagnostic errors.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST display an in-app completion notification (and optional desktop/audio cue when permitted) summarizing rendered results whenever a batch render naturally finishes all pending items in the queue.
- **FR-002**: System MUST NOT trigger the batch completion notification when rendering is manually paused with unrendered items still remaining.
- **FR-003**: System MUST provide a global batch multi-image toggle control on the main queue interface that switches all unlocked queued items between multi-image and single-image modes in one action while displaying a visible loading indicator during processing.
- **FR-004**: Individual per-video multi-image toggles, image count controls, and image reroll actions MUST remain functional alongside the global toggle so users can adjust individual items after batch toggling.
- **FR-005**: System MUST persist the user's global multi-image preference in local configuration so subsequent sessions restore the toggle state and apply it automatically when scanning folders.
- **FR-006**: Batch multi-image activation MUST reserve images exclusively from unused inventory per persistent image bookmark history and active queue assignments so no duplicate images appear within a video or across queued videos; if unused images run out mid-batch, remaining items must fail gracefully without corrupting bookmark state.
- **FR-007**: All valid rendered and archived videos MUST be produced and served in a web-streamable format that supports immediate playback, seeking, special-character URLs, and moved output locations.
- **FR-008**: Web video players across both the main queue view and video management view MUST cleanly reset media state between previews and surface a clear, user-readable error message when a target file is missing or unplayable rather than failing silently.
- **FR-009**: Top navigation bars MUST replace the "Test Lyrics" button label with "Test" linking to a new Test Hub page that presents a "Test Lyrics" launcher (leading to the lyrics test workspace) and provides an extensible layout for future test modules.
- **FR-010**: In multi-image slideshow rendering, background photos MUST slide horizontally across transitions while lyrics text and brand logo overlays remain strictly stationary at fixed screen coordinates throughout the entire video.
- **FR-011**: The code-based lyric formatter MUST treat mid-sentence capitalized words as potential new-line starts (in addition to existing punctuation and balanced length/word rules), while protecting against all-caps phrases, short multi-word proper nouns, and 1-word orphan lines.

### Key Entities *(include if feature involves data)*

- **App Settings**: Stores persisted folder paths, performance profile, and the user's global multi-image default preference across tool restarts.
- **Queue Item**: Represents a pending, active, or completed render task with per-item single/multi-image settings, assigned unique image(s), render status, and resolved playback/download locations.
- **Test Hub Entry**: Represents an individual testing module listed on the Test Hub page (starting with Lyrics Testing, designed for modular expansion).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of existing valid videos across all output subdirectories (including multi-image slideshows, single-image videos, relocated folders, and special-character filenames) load and play cleanly in the browser preview modal on consecutive opens without manual page refresh.
- **SC-002**: 100% of multi-image slideshow renders maintain constant `(x, y)` coordinates for lyrics and logo overlays across all frames while background photos slide horizontally.
- **SC-003**: Users can enable multi-image mode across a queue of 20+ videos with a single click while viewing clear loading feedback, with zero duplicate images across videos or against bookmark history, and see the preference preserved automatically on the next session launch.
- **SC-004**: 100% of naturally completed batch runs display the completion notification immediately after the final video finishes.
- **SC-005**: At least 90% of unpunctuated lyrics containing capitalized phrase starters break cleanly at capitalization boundaries in automated test cases without splitting normal all-caps phrases or creating 1-word orphans.
- **SC-006**: Clicking "Test" navigates to the Test Hub in 1 click, and launching "Test Lyrics" from the Hub retains 100% of existing lyrics preview functionality.

## Assumptions

- Users access the web UI through a modern desktop web browser capable of standard video playback and optional desktop notifications.
- Existing persistent image bookmark storage remains the single source of truth for non-duplicate image history.
- "Test Hub" will initially contain the "Test Lyrics" tool card plus clean placeholder/extensible structure for future test sections requested later.
- "Lịch sử ảnh" reset and bookmark rules from prior features continue to govern exhausted image inventory behavior.
