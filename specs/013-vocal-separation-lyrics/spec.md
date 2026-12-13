# Feature Specification: Pre-Transcription Vocal Separation Step

**Feature Branch**: `013-vocal-separation-lyrics`  
**Created**: 2026-12-12  
**Status**: Draft  
**Input**: User description: "Thêm bước tách vocal trước khi trích xuất lyrics"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Isolate Vocals Before Lyrics Extraction in Render Pipeline (Priority: P1)

As a content creator rendering music videos with heavy background instrumentals, beats, or ambient accompaniment, the system should automatically isolate the human singing/vocal track from the extracted audio before running speech recognition so extracted lyrics are significantly cleaner and more accurate—while still preserving the full original mixed audio (music + vocals) in the final exported video.

**Why this priority**: Background beats and loud instrumentals frequently distort automated speech-to-text recognition, causing garbled words or missed verses; separating vocals directly improves lyric accuracy and reduces false transcriptions without altering the final soundtrack heard by viewers.

**Independent Test**: Render a music video containing both loud instrumental accompaniment and clear singing; verify that the vocal separation step executes before speech transcription, feeds the isolated vocal track to lyric extraction, exports the final video with the original full music + vocal mix intact, and cleans up all temporary isolated audio files afterward.

**Acceptance Scenarios**:

1. **Given** a source video containing singing over background music, **When** the render pipeline runs audio extraction followed by vocal separation, **Then** the lyrics extraction stage receives the isolated vocal audio rather than the unseparated background mix.
2. **Given** a video finishes rendering through the vocal separation pipeline, **When** the user plays or downloads the final output video, **Then** the output video retains the complete original soundtrack (vocals plus background accompaniment), not the vocal-only track.
3. **Given** background pre-fetching prepares an upcoming queue item ahead of encoding, **When** pre-fetching runs, **Then** it executes the same vocal separation step before transcription so pre-fetched and non-prefetched renders deliver consistent lyric quality.

---

### User Story 2 - Consistent Vocal Separation in Lyrics Testing Tool & Pipeline Progress Visibility (Priority: P1)

As a creator evaluating extraction accuracy in the Test Lyrics page or monitoring live render stages in the main queue, I want vocal separation to be applied identically during Test Lyrics runs and displayed as a distinct progress step with timing and clear fallback handling if separation fails or yields no speech.

**Why this priority**: Test Lyrics results must match production rendering results, and users tracking long queues need accurate stage-by-stage visibility rather than seeing transcription appear stalled while vocal isolation runs.

**Independent Test**: Run a sample video through the Test Lyrics tool and a main queue render; confirm Test Lyrics uses vocal-separated transcription, main queue timeline displays the vocal separation stage transitioning smoothly with elapsed duration, and any failed separation gracefully falls back to the original audio without crashing.

**Acceptance Scenarios**:

1. **Given** a user runs Test Lyrics on one or more videos, **When** extraction completes, **Then** the transcription reflects the vocal-separated audio track and reports processing results consistently with the main pipeline.
2. **Given** a video is rendering on the main dashboard, **When** the pipeline moves from audio extraction to vocal separation and then to lyrics recognition, **Then** the queue timeline clearly reflects the vocal separation stage status and completion duration.
3. **Given** vocal separation encounters an error or fails to produce a usable isolated track on a particular file, **When** the pipeline catches the failure, **Then** it automatically falls back to using the original extracted audio track so rendering continues without failing the batch.

---

### User Story 3 - Pure Instrumental Detection & Temp Artifact Hygiene (Priority: P2)

As a creator mixing lyric videos and pure instrumental ("Cuộc sống chill") clips in one batch, separating vocals prior to recognition should allow instrumental-only audio to resolve cleanly as having no vocals/lyrics (routing to the no-lyrics folder with standardized naming) while guaranteeing all temporary vocal audio files remain isolated in the temp folder and are removed after completion or failure.

**Why this priority**: Instrumental tracks often trick speech recognition into hallucinating random words from drums or melodies; cleanly stripping music before transcription prevents junk lyrics, while strict temp cleanup prevents disk bloat.

**Independent Test**: Process a pure instrumental video (no singing voice) and inspect both its routed output behavior and the temporary workspace directory after completion/failure; confirm no leftover isolated vocal files remain on disk and instrumental audio routes cleanly as no-lyrics when no vocal content exists.

**Acceptance Scenarios**:

1. **Given** a source video with instrumental background music and no singing voice, **When** vocal isolation filters out the non-vocal instruments, **Then** lyric recognition identifies the lack of spoken/sung lyrics cleanly so the video renders as a clean no-lyrics output rather than displaying hallucinated text.
2. **Given** temporary isolated vocal audio files are generated during normal rendering, background pre-fetch cancellation, or errors, **When** processing finishes or aborts, **Then** all temporary vocal files created inside the designated temp directory are reliably removed.

---

### Edge Cases

- What happens when a video has clean spoken dialogue with little or no background music? Vocal isolation preserves speech intelligibility (or falls back cleanly if isolation suppresses quiet audio), producing accurate text without stripping dialogue.
- What happens when isolated vocal audio turns out empty/silent despite audible speech in the original track due to extreme audio mixing? If separated output is missing, empty, or corrupted on disk, the system MUST fall back to the original extracted audio file before running transcription.
- What happens if background pre-fetching is cancelled mid-way (e.g., user toggles single/multi-image or edits queue) while or after generating a temporary vocal file? All pre-fetched temporary audio and vocal tracks must be deleted safely alongside visual scratch files.
- What happens if the user checks the output directory listing or tries downloading from web playback? Temporary vocal files must live strictly in the excluded temporary directory and remain inaccessible via web output serving routes.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST perform a dedicated vocal separation step on the extracted source audio prior to speech-to-text lyrics transcription in both the main render pipeline (including background pre-fetching) and the Test Lyrics workflow.
- **FR-002**: System MUST feed the separated vocal audio track into lyrics recognition while ensuring the final exported video always muxes the original full extracted soundtrack (vocals + instrumental accompaniment).
- **FR-003**: System MUST fall back automatically to the original extracted audio track if vocal separation is unavailable, encounters a processing error, or produces a missing/empty output file, ensuring batch renders never abort needlessly.
- **FR-004**: System MUST store all intermediate vocal-separated audio files exclusively inside the designated temporary outputs folder and clean them up reliably upon stage completion, item failure, or pre-fetch cancellation.
- **FR-005**: Render progress tracking and UI stage timelines MUST expose the vocal separation step distinctly between audio extraction and lyrics transcription, recording stage duration accurately for progress predictions and telemetry.
- **FR-006**: When vocal separation yields no detectable vocal/lyric content (e.g., pure instrumental tracks), the pipeline MUST preserve the existing no-lyrics routing and `"Cuộc sống chill [timestamp]"` naming flow cleanly.

### Key Entities *(include if feature involves data)*

- **Pipeline Stage Definition**: Ordered render timeline entry representing `"Tách giọng hát (Vocal)"` positioned between audio extraction and speech transcription, tracking active/completed/failed state and duration.
- **Separated Vocal Artifact**: Ephemeral isolated audio track derived from the source audio inside the temp folder solely for transcription input and disposed immediately after finalization or cleanup.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of render and Test Lyrics runs execute the vocal separation step prior to transcription (or log clean fallback to original audio on failure) without losing original music audio in the final exported video.
- **SC-002**: Zero leftover temporary vocal-separated audio files remain anywhere in the workspace or output directories after successful renders, failed renders, or cancelled pre-fetches.
- **SC-003**: Videos with heavy instrumental backing achieve visibly higher transcription completeness and fewer instrument-induced noise tokens compared to raw unseparated transcription in side-by-side test runs, while pure instrumental clips cleanly route as no-lyrics without fabricated lyrics.
- **SC-004**: Render progress timeline accurately advances through the new vocal separation stage and completes full stage duration reporting with zero skipped or stuck progress indicators.

## Assumptions

- Vocal separation runs locally offline without requiring paid external cloud separation APIs or user internet access during normal operation.
- Separation operates primarily via standard local audio/DSP or lightweight installed separation tooling compatible with Windows CPU/GPU environments, keeping total batch overhead practical for short-form clips.
- Users do not need to export or download the isolated vocal track separately; it exists solely to boost lyrics extraction accuracy.
