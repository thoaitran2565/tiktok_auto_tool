# Feature Specification: Faster 2.5-Second Multi-Image Slideshow Interval

**Feature Branch**: `015-slideshow-slide-interval`  
**Created**: 2026-12-13  
**Status**: Draft  
**Input**: User description: "giảm thời gian cuộn slide xuống 2.5 s"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Brisk 2.5-Second Slide Advancement in Multi-Image Videos (Priority: P1)

As a creator rendering multi-image slideshow videos (typically 30–60+ seconds long with 10 assigned photos), I want the video to advance smoothly to the next background image every 2.5 seconds instead of lingering 4–6+ seconds per photo, keeping viewer engagement high while continuously cycling through the assigned image set across the full video duration without consuming extra unique images from the bookmark pool.

**Why this priority**: Longer per-slide holds feel static on fast-paced short-form feeds (TikTok, Shorts, Reels); capping the slide display cycle at 2.5 seconds makes multi-image videos noticeably more dynamic across all rendered lengths.

**Independent Test**: Render a 10-second+ multi-image video (e.g., 2–3 assigned images across a 10s audio track, or 10 images across a 40s track) using both primary and fallback slideshow renderers; measure the exact timestamps between consecutive horizontal slide transitions and verify transitions occur every 2.5 seconds without cutting short before audio ends or consuming additional images.

**Acceptance Scenarios**:

1. **Given** a multi-image video whose duration exceeds `image_count * 2.5s` (e.g., 10 images across a 45-second song), **When** the system renders the slideshow, **Then** a horizontal slide transition occurs every 2.5 seconds (`0s, 2.5s, 5.0s, ...`), sequentially cycling cleanly through the item's assigned image set until the audio ends.
2. **Given** a multi-image video whose duration is shorter than `image_count * 2.5s` (e.g., 10 images across a 15-second song), **When** the system renders the slideshow, **Then** the interval adjusts proportionally (`duration / image_count`, here 1.5s) so every assigned image still appears before the clip ends.
3. **Given** fallback software slideshow composition triggers instead of primary hardware encoding, **When** fallback runs, **Then** it applies the exact same 2.5-second slide cycle and cycling behavior consistently.

---

### Edge Cases

- What happens if a multi-image video lasts 60 seconds with only 2–3 assigned images? Rather than repeating only once and holding the last image still for 50 seconds, the slideshow cycles smoothly (`[0, 1, 2, 0, 1, 2, ...]`) every 2.5 seconds until the full audio finishes—without requesting new images from the bookmark pool.
- What happens if an extremely short clip lasts less than 2.5 seconds total? Minimum safe transition overlap scales proportionally so slide transitions never overlap or produce negative/clipped frame ranges.
- What happens to stationary overlays (lyrics & corner logo) during faster 2.5-second slide cycles? Only the background photos slide horizontally; lyrics and logo remain strictly stationary at fixed coordinates across every transition.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Multi-image slideshow rendering MUST cap the per-slide interval at a maximum of **2.5 seconds** (computed as `min(2.5, total_duration / num_images)`), ensuring background images never stay static longer than 2.5 seconds before scrolling to the next slide.
- **FR-002**: Whenever `total_duration` requires more than `num_images` slide intervals at 2.5 seconds each, the slideshow MUST cycle sequentially through the video's existing assigned image list rather than reserving additional images from the image folder or bookmark history.
- **FR-003**: Both the primary fast encoding pipeline and any fallback slideshow compositor MUST use the identical 2.5-second interval calculation and image-cycling behavior.
- **FR-004**: Smooth right-to-left horizontal slide transition duration MUST scale safely against the interval (preserving ~0.65s smooth slide motion when interval is 2.5s, or shrinking proportionally on very short clips so adjacent transitions never collide).
- **FR-005**: Final slideshow duration MUST continue matching the audio duration accurately with stationary lyrics and logo overlays fixed above every transition.

### Key Entities *(include if feature involves data)*

- **Slideshow Timing Schedule**: Derived timing parameters (`max_slide_interval_s = 2.5`, effective `interval_s`, `slide_sequence` length `ceil(total_duration / interval_s)`, and bounded `transition_duration_s`) governing slideshow timeline construction.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of multi-image slideshow videos longer than `num_images * 2.5s` trigger a smooth slide transition every `2.5s` (`±0.1s`) across the entire playback duration.
- **SC-002**: Zero additional unused images are consumed from the persistent bookmark history when cycling images to cover long audio tracks at 2.5-second intervals.
- **SC-003**: Both primary and fallback slideshow outputs match total audio duration cleanly without visual freezes, overlapping transitions, or shifting lyrics/logo overlays.

## Assumptions

- The 2.5-second limit governs the **interval per slide** (time between consecutive slide starts), while each slide animation itself continues to glide smoothly over ~0.65 seconds (`transition_duration`), leaving ~1.85 seconds of clear viewing time per slide cycle.
- Default multi-image selection count (`10` images per item, customizable `2..50` via queue controls) remains unchanged.
