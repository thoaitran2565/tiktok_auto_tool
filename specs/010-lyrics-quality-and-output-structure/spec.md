# Feature Specification: Lyrics Quality Pipeline, Render Bug Fixes & Structured Output Directory

**Feature Branch**: `010-lyrics-quality-and-output-structure`

**Created**: 2026-12-12

**Status**: Draft

**Input**: User description: "Kiểm tra và khắc phục các lỗi sau đây:
1. Video xuất ra có lyrics toàn bộ bị hiển thị chữ trên 1 dòng
2. quá trình render thường xuyên xuất hiện lỗi với thông báo là : cannot access local variable 'file_prefix' where it is not associated with a value
3. khi có lyric quá nhiều dòng video xuất ra hiển thị lyric đầy màn hình: khắc phục bằng cách nếu lyric quá nhiều dòng thì chỉ cho chiều cao không quá 80%, ưu tiên hiển thị các dòng đầu của lyrics những cuối ẩn đi
4. Không quá phụ thuộc hay trông chờ vào kết quả lyric từ api nữa: tạo hàm xử lý lyric bằng code luôn trong trường hợp không có kết quả hoặc kết quả từ api không được tốt
5. Xây dựng bước kiểm tra lyrics từ api đã đạt yêu cầu chưa: tự đặt ra các tiêu chí cho kết quả ví dụ lyrics có bị dồn hết 1 dòng không, lyrics có bị quá ngắn không, lyrics có phù hợp để render video chưa. dựa vào kết quả kiểm tra để quyết định có sử dụng hàm xử lý lyrics tự làm ở yêu cầu 4 không
6. Tạo 1 thư mục để lưu các file tạm vào trong quá trình tạo video chứ không quăng tùm lum nữa, hiện video lyrics và 1 số file tạm đang quăng ở ngoài thư mục dự án và cả trong output rất rườm rà
7. Thêm bước kiểm tra và thay đổi 1 số vị trí đầu ra: tất cả các video và các file tạm đều trong thư mục outputs, bên trong chia ra thêm các thư mục con bên trong, kiểm tra các video đạt chuẩn như lyrics đầy đủ và đẹp vào 1 thư mục, video không có lyrics 1 thư mục, video lyrics không đạt chuẩn vào 1 thư mục, vv"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Reliable Crash-Free Rendering with Multi-Line Wrapped & Height-Bounded Lyrics (Priority: P1) 🎯 MVP

When rendering a batch or single video—including pre-fetched pipelined items—the system reliably completes all 6 stages without crashing on uninitialized variables (`file_prefix`) or missing scratch audio paths. Lyrics rendered onto the 1080x1920 vertical canvas wrap cleanly onto multiple balanced lines (never overflowing off-screen on a single line) and strictly cap visual height at 80% of the video height, prioritizing top lines and cleanly omitting trailing lines if lyrics are overly long.

**Why this priority**: Eliminates fatal runtime crashes (`cannot access local variable 'file_prefix'`) and unreadable single-line or full-screen overflowing text on exported videos.

**Independent Test**: Render a batch of 3+ videos (triggering pre-fetch pipelining) including (a) a raw single-paragraph transcript with no newlines, and (b) a very long 40+ line transcript. Verify zero `file_prefix` or `temp_audio` errors occur, text wraps properly across multiple lines within safe horizontal margins, and total lyric overlay height never exceeds 80% of frame height with top lines preserved cleanly.

**Acceptance Scenarios**:

1. **Given** a multi-video queue where item 2+ uses pre-fetched artifacts, **When** `render()` executes Stage 6 finalization, **Then** `file_prefix` and `temp_audio_path` are consistently resolved and 100% of queued videos complete without `UnboundLocalError` or missing temp file errors.
2. **Given** lyrics without explicit newline breaks or with long lines exceeding frame width, **When** visual lyric generation runs, **Then** lines wrap at word boundaries within horizontal canvas margins rather than drawing on a single line.
3. **Given** lyrics spanning more vertical height than 80% of the target 1920px frame, **When** rendered onto the canvas, **Then** leading lines fit cleanly within 80% height without slicing characters mid-line, and trailing overflow lines are hidden.

---

### User Story 2 - Hybrid Lyrics Quality Gate & Pure-Code Formatter Fallback (Priority: P1)

The system does not blindly trust or stall waiting on external AI APIs. After obtaining raw Whisper text and (optionally) an AI API refinement with a fast timeout guard, a dedicated quality evaluator inspects the API output against objective criteria (line count / single-line detection, maximum line length, minimum meaningful length, promo/disclaimer noise rejection, and word retention ratio). Whenever the API fails, times out, or fails quality validation, the pipeline immediately invokes a pure-code local lyrics formatter that cleans promo noise and segments raw speech into poetic multi-line stanzas.

**Why this priority**: Solves the recurring root cause of single-line lyrics (when Gemini times out or returns poorly formatted text) and guarantees consistent formatting regardless of network or API availability.

**Independent Test**: Feed (a) empty/failed API output, (b) single-line unformatted API output, (c) overly short truncated output, and (d) clean multi-line AI output into the lyrics processor. Verify the evaluator rejects defective API outputs and the pure-code formatter produces clean multi-line wrapped lyrics.

**Acceptance Scenarios**:

1. **Given** Gemini AI returns a transcript crammed onto a single long line or fails/times out, **When** the quality gate inspects the result, **Then** it rejects the API output and automatically runs the local code-based formatter to split sentences/phrases into clean multi-line lyrics.
2. **Given** Gemini AI returns a valid, well-broken multi-line lyric meeting all quality criteria, **When** inspected by the quality gate, **Then** the system accepts and marks it as high-quality standard lyrics.

---

### User Story 3 - Centralized Temporary Directory & Quality-Classified Subfolders Inside `outputs/` (Priority: P2)

All temporary processing files (extracted MP3 audio clips, canvas PNGs, slideshow frames, test audio scratches, MoviePy temp files) are strictly stored inside a single dedicated temp subfolder within `outputs/`, leaving the project root and main output listings spotless. Every exported video is also placed inside `outputs/` and automatically routed into structured quality-based subdirectories based on lyrics inspection: standard/high-quality lyric videos, substandard lyric videos, and no-lyric chill videos.

**Why this priority**: Keeps the workspace organized, isolates scratch files into a single cleanable folder, and lets users distinguish publish-ready lyric videos from substandard ones or instrumental chill videos without manual screening.

**Independent Test**: Render 3 test videos representing (1) clean well-formatted lyrics, (2) substandard/too-short lyrics, and (3) no lyrics. Verify zero temporary artifacts exist in root or outside the centralized temp subfolder, and each MP4 lands in its corresponding `outputs/` subdirectory with valid playback in the UI.

**Acceptance Scenarios**:

1. **Given** any render or test job executes, **When** intermediate audio/canvas files are written, **Then** they reside exclusively under the dedicated temporary folder inside `outputs/` and are cleaned up after completion.
2. **Given** final lyrics are evaluated right before video export, **When** the video finishes rendering, **Then** it is routed into the corresponding `outputs/` subfolder (standard lyrics, substandard lyrics, or no-lyrics) and accurately recorded in `videos_db.json` and the web management UI.

---

### Edge Cases

- **Simultaneous pre-fetch and active render (`temp_audio` contention)**: Temporary file names per run/stage must prevent pre-fetch cleanup or image-swap resets from deleting or colliding with another active render's `temp_audio` file (`FileNotFoundError: 'outputs\temp_audio_0.mp3' not found`).
- **Continuous non-spaced strings or extremely long single words**: Word wrapping must gracefully character-split unusually long unbroken tokens rather than overflowing horizontally.
- **Excessively long transcripts (e.g., 50+ lines)**: Line pruning for the 80% height cap must remove whole trailing lines from the bottom rather than cropping halfway through a character glyph.
- **API timeout latency**: Wait threshold on Gemini AI must remain bounded so failed/slow API calls quickly transition to the pure-code formatter without stalling batch renders.
- **Legacy videos in `videos_db.json`**: Existing entries pointing to previous folders (`outputs`, `outputs-no-lyrics`) must still play and download seamlessly in `/manage` and `/`, while any stale root/top-level temp files are automatically cleaned up.
- **Subdirectory layout inside `outputs/`**: All runtime outputs live inside `outputs/standard/` (valid standard lyrics), `outputs/substandard/` (lyrics failing quality standards), `outputs/no-lyrics/` ("Cuộc sống chill [timestamp]" videos without lyrics), and `outputs/temp/` (all temporary scratch files).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST eliminate the `UnboundLocalError: cannot access local variable 'file_prefix' where it is not associated with a value` by persisting and restoring `file_prefix` cleanly across both pre-fetched (pipelined) and direct render execution paths, while guarding `temp_audio_path` creation/isolation inside `outputs/temp/` so `FileNotFoundError` on temp audio cannot occur during concurrent prefetch/resets.
- **FR-002**: System MUST implement pixel-width word wrapping in `create_lyrics_image_pil()` (using actual Pillow font bounding measurements against `img_width - 2*margin`) so lyrics NEVER render off-screen on a single line even when raw transcripts lack newline characters.
- **FR-003**: System MUST cap the vertical height of the rendered lyrics block at **80% of the video frame height (`1536px` out of `1920px`)** and implement whole-line truncation prioritizing leading/top lines so long lyrics never fill the whole screen and bottom lines are cleanly hidden without half-clipped characters.
- **FR-004**: System MUST implement a pure-code local lyrics formatter (`format_lyrics_by_code`) capable of stripping promo/subscribe chatter and splitting continuous raw text into well-proportioned multi-line stanzas without external API calls.
- **FR-005**: System MUST implement a deterministic lyrics quality evaluator (`evaluate_lyrics_quality`) checking objective criteria—at least 2 non-empty lines, >= 6 words (or >= 25 characters), balanced max line length without excessive single-line crowding, zero promo/AI-disclaimer noise, and sufficient word retention vs raw input—to decide whether to fall back to `format_lyrics_by_code` and classify the final video tier as `standard` vs `substandard`.
- **FR-006**: System MUST isolate ALL temporary artifacts (temp audio MP3, canvas PNG, slide PNGs, test scratch MP3, MoviePy intermediate temp files) exclusively inside `outputs/temp/` (auto-cleaning stale root/top-level temp files on startup/render), ensuring zero temp files clutter project root or `outputs/` root.
- **FR-007**: System MUST route ALL exported MP4 videos into structured subdirectories inside `outputs/`: `outputs/standard/` for quality-passing lyric videos, `outputs/substandard/` for rendered lyric videos failing quality criteria, and `outputs/no-lyrics/` for `"Cuộc sống chill [timestamp].mp4"` videos without lyrics, updating `app.py`, `videos_db.json`, `index.html`, and `manage.html` to serve, preview, download, and badge each tier cleanly.
- **FR-008**: System MUST preserve backward-compatible HTTP serving, previewing, and downloading for existing records previously stored under root `outputs/` or `outputs-no-lyrics/` in `videos_db.json`.

### Key Entities

- **LyricsEvaluationResult**: Structured assessment containing `tier` (`standard` | `substandard` | `no_lyrics`), `is_api_acceptable` (`bool`), `reasons` (`List[str]`), `line_count`, `max_line_chars`, and `word_count`.
- **OutputDirectoryLayout**: Structured path configuration rooted inside `outputs/` separating temporary scratch artifacts and quality-classified output videos.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Zero occurrences of `cannot access local variable 'file_prefix'` or `'temp_audio_*.mp3' not found` across consecutive multi-video batch renders using pre-fetch pipelining.
- **SC-002**: 100% of exported lyric videos display text wrapped cleanly within horizontal margins across multiple lines (0 single-line off-screen clips) and occupy <= 80% of vertical frame height with whole-line top-down priority.
- **SC-003**: 100% of failed, timed-out, or single-line AI API responses automatically fall back to pure-code multi-line formatting in under 50ms post-Whisper.
- **SC-004**: Zero temporary files (`temp_audio*`, `temp_canvas*`, `temp_slide*`, `temp_test_audio*`) are created in project root or outside the centralized `outputs/` temp subfolder, and 100% of exported videos are cleanly sorted into their quality subdirectories and playable in the UI.

## Assumptions

- Target canvas remains vertical 9:16 `1080x1920` per Constitution Principle II.
- `arial.ttf` (with Pillow fallback) remains used for Vietnamese UTF-8 text rendering; character width wrapping will use exact Pillow `textbbox` / `textlength` measurements rather than naive fixed-character heuristics alone.
- Whisper (`TranscriptionService`) continues generating initial raw transcripts before hybrid AI + code refinement.
