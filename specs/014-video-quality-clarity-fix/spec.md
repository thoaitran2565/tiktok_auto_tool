# Feature Specification: Crisp Full-HD Video Output Quality Fix (Single & Multi-Image)

**Feature Branch**: `014-video-quality-clarity-fix`  
**Created**: 2026-12-13  
**Status**: Draft  
**Input**: User description: "Kiểm tra và khắc phục lỗi video bị mờ kể cả dạng video 1 hay nhiều ảnh điều bị mờ"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Crisp, High-Definition Single-Image & Multi-Image Video Exports (Priority: P1)

As a content creator exporting vertical short-form videos for TikTok, Reels, and Shorts, both single-image videos and multi-image slideshow videos must export with sharp photo detail, crisp legible lyrics typography, clean logo edges, and sufficient video bitrate/quality across both fast and balanced performance modes—eliminating the blurry, overly compressed output currently produced across all rendered videos.

**Why this priority**: Severely blurry output renders exported videos unusable on social platforms regardless of audio or lyric accuracy. Fixing visual fidelity restores core production quality across every video type.

**Independent Test**: Render one single-image video and one multi-image slideshow video in both fast and balanced performance modes; inspect exported visual quality (sharpness, absence of heavy blockiness/compression blur on text strokes, logos, and photo textures) and confirm consistent high-definition output stream metrics suitable for Full HD vertical video.

**Acceptance Scenarios**:

1. **Given** a source video and a photo rendered in single-image mode (under either speed-first or balanced settings), **When** encoding completes, **Then** the exported Full HD vertical video preserves sharp photo details, crisp lyric edges, and high-definition encoding quality without noticeable compression blur or block artifacts.
2. **Given** a source video and multiple photos rendered in multi-image slideshow mode, **When** encoding completes, **Then** both stationary overlay lyrics/logo and sliding background photos remain clear before, during, and after horizontal slide transitions without heavy motion smudging or blurring.
3. **Given** an exported video falls back from hardware acceleration to software encoding, **When** fallback completes, **Then** visual clarity matches high-definition targets cleanly without silently dropping back to blurry low-bitrate defaults.

---

### User Story 2 - Consistent Visual Sharpness Across Source Image Scaling & Canvas Composition (Priority: P2)

As a creator using diverse source images (vertical portraits, landscape photos, or moderate-resolution photos), image scaling and background dimming during visual canvas preparation must preserve edge clarity cleanly without introducing unnecessary double-scaling softening or color-range washout.

**Why this priority**: Even with adequate video compression quality, suboptimal image resizing or dull color/contrast handling can leave photos looking softer than the original artwork.

**Independent Test**: Process a high-resolution image and a smaller-resolution image through both single-image canvas composition and slideshow frame preparation; confirm edges, aspect ratios, and color fidelity remain sharp with no stretching or blurriness.

**Acceptance Scenarios**:

1. **Given** a high-detail photo or smaller-resolution source photo, **When** prepared for single-image or multi-image video frames, **Then** high-quality resampling and color preservation maintain crisp edges without aspect distortion or soft blur.
2. **Given** lyrics and corner branding overlaid onto the canvas, **When** inspected at native vertical Full HD dimensions, **Then** text strokes, characters, and brand graphics render sharply against dimmed backgrounds.

---

### Edge Cases

- What happens if hardware acceleration drivers ignore quality hints unless explicit target quality/bitrate controls are supplied? Both target quality level and explicit high-definition bitrate/rate-control parameters must be enforced per hardware/software encoder path, verified automatically before rendering.
- What happens when `Cân bằng` (balanced) vs `Tốc độ tối đa` (max speed) profile is selected? Both modes must deliver genuinely sharp, watchable Full HD video (`Cân bằng` offering even cleaner compression fidelity while `Tốc độ tối đa` stays crisp without blurring).
- What happens to file size and TikTok/browser compatibility? Output video bitrates must stay well-balanced for sharp 1080x1920 vertical video without excessive bloat or playback stutter in web modals or social platforms.
- What happens on multi-image transitions where many pixels change rapidly across 0.65s? Transition keyframes and rate-control buffering must maintain enough bit budget so sliding edges and fixed text do not smear or pixelate mid-slide.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST configure high-definition visual quality and rate-control targets across all supported video encoding paths (hardware-accelerated and software fallback) so exported Full HD vertical videos never fall back to ultra-low, blurry default bitrates.
- **FR-002**: Visual output clarity MUST apply uniformly to both single-image videos and multi-image slideshow videos (preserving sharpness across static holds and horizontal slide transitions alike).
- **FR-003**: Both `"Tốc độ tối đa"` and `"Cân bằng"` performance profiles MUST guarantee non-blurry, sharp Full HD output quality, with `"Cân bằng"` offering higher visual fidelity at moderate encode times.
- **FR-004**: Source image preparation and overlay composition MUST preserve aspect ratio, accurate color range/space, and crisp high-quality resampling without introducing double-compression or softening artifacts before video encoding.
- **FR-005**: Automated verification MUST inspect rendered single-image and multi-image exports to confirm healthy high-definition stream bitrates and structural sharpness fidelity relative to the prepared canvas.

### Key Entities *(include if feature involves data)*

- **Encoder Quality Profile**: Speed and visual fidelity parameters tailored per encoding backend and selected user performance mode ensuring crisp Full HD output without blurry low-bitrate defaults.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of newly exported Full HD (`1080x1920`) single-image and multi-image videos achieve crisp high-definition video stream bitrates/quality targets (eliminating `< 500 kbps` heavily compressed blurry outputs on textured/slideshow scenes) while maintaining clean visual edge similarity to source canvases.
- **SC-002**: 100% of lyrics text strokes, logos, and background photos remain visibly crisp before, during, and after multi-image slide transitions as well as across static single-image holds.
- **SC-003**: Both hardware encoding and software fallback paths produce consistent sharp exports playable directly in browser modals and major social video platforms.
- **SC-004**: Single-image fast export throughput remains practical for batch workflows while prioritizing uncompromised visual clarity.

## Assumptions

- Previously rendered videos already stored on disk remain untouched unless re-rendered by the user; this fix applies cleanly to all newly rendered outputs across all encoding paths.
- Hardware encoding backends (NVIDIA, Intel QuickSync, MediaFoundation) behave slightly differently in default rate-control modes, so explicit per-backend quality/bitrate tuning is required during implementation planning.
- Export resolution stays strictly vertical Full HD (`1080x1920`) per project standards.
