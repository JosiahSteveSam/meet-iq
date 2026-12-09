# MeetIQ — Product Requirements

Version: 1.0 | Status: Product specification

## 1. Product overview

MeetIQ is a meeting intelligence workspace that turns conversations into searchable, actionable knowledge. Users can import existing meeting transcripts, review structured meeting insights, and ask questions about an individual meeting or a collection of meetings. Audio capture and transcription provide an additional path into the same workspace.

### Goals

- Reduce the time required to find decisions, responsibilities, deadlines and discussions.
- Preserve the original conversation as the source of truth for generated insights.
- Connect related meetings so users can understand changes in plans over time.
- Make the product useful immediately through an optional sample workspace.

### Intended users

Project managers, engineering teams and other professionals who conduct recurring meetings. The initial product supports a single-user, English-language workspace running locally. It is not a shared or publicly accessible workspace.

## 2. Scope

| ID | Capability | Priority |
|---|---|---|
| FR-01 | Import one or more timestamped text transcripts | Core |
| FR-02 | Load interconnected sample meetings | Core |
| FR-03 | Browse, search, rename and delete meetings | Core |
| FR-04 | Read original speaker-labelled, timestamped transcripts | Core |
| FR-05 | Generate and review meeting summaries, topics, decisions, actions, blockers and open questions | Core |
| FR-06 | Ask questions about one, selected or all meetings | Core |
| FR-07 | Ask follow-up questions within a conversation | Core |
| FR-08 | Inspect source citations and navigate to the corresponding transcript | Core |
| FR-09 | Persist meetings and chat history across application restarts | Core |
| FR-10 | Show processing, partial completion, error and retry states | Core |
| FR-11 | Record microphone audio with consent | Audio extension |
| FR-12 | Import audio, transcribe, review/correct speakers and save the transcript | Audio extension |
| FR-13 | Inspect retrieval diagnostics | Optional diagnostic extension |

Core capabilities form the first usable release. Audio is a separately enabled capability, not a prerequisite for using text import or chat. Retrieval diagnostics are optional. Feature availability is disclosed by the application.

Out of scope: real-time transcription, automatic conferencing bots, system audio capture, calendar integration, multi-user collaboration, task synchronization, multilingual quality guarantees, external web research, and autonomous actions. MeetIQ does not infer that an assigned task was completed, send emails or modify third-party systems.

## 3. Product areas

| Area | User outcome |
|---|---|
| Home | Start an import or recording, load sample data, resume a recent meeting |
| Meeting library | Find and manage saved meetings; identify source type and processing state |
| Meeting workspace | Read insights and transcript, ask questions within this meeting |
| AI assistant | Start or resume conversations across all or selected meetings |
| Recording/import workspace | Capture or upload audio, review draft text, save or discard |

Visual layout, components and interaction styling are specified separately from this document.

## 4. User journeys and behavior

### 4.1 First visit and sample data (FR-02)

The empty workspace offers transcript import and a sample-data action. Loading sample data creates five fictional meetings for the same project using the normal ingestion path. Repeating the action does not duplicate existing samples; a deleted sample can be restored by loading again. Sample meetings are labelled and can be filtered or deleted like other meetings. All-meeting chat includes sample data unless the user chooses a narrower scope.

Sample collection:

| Meeting | Narrative |
|---|---|
| Project Kickoff | Initial release target of December 15, 2026, owners and scope |
| Technical Design | Authentication design, dependencies and ticket identifiers |
| Sprint Planning | Alex commits to an authentication API by Friday; payment integration deferred |
| Engineering Standup | Integration blockers; release moves to December 18 |
| Product Review | Revised release date confirmed and remaining work discussed |

Fixtures must contain original dialogue supporting those facts, speaker labels and timestamps. They are fictional, not customer records. Sample answers are generated from retrieved evidence, never hardcoded.

### 4.2 Transcript import (FR-01, FR-10)

1. Select one or more supported UTF-8 `.txt` files (up to five per request, 2 MiB each).
2. Optionally set a title and meeting date for each file. Default title is the filename stem; unknown date remains unknown.
3. Submit the import. Each file is validated and processed independently.
4. View the outcome for each file. Successfully indexed meetings become available to search. A failed index can be retried without uploading the original file again. Invalid files are not saved.
5. Open a saved meeting. Generate meeting insights when desired.

Supported transcript convention:

```text
[00:00:12] Sarah: Let's prioritize authentication for this sprint.
[00:00:28] Alex: I can complete the authentication API by Friday.
[00:00:42] Priya: I'll integrate the frontend after the API is ready.
[00:01:05] Sarah: Agreed. Payment integration moves to next sprint.
```

Continuation lines belong to the previous speaker turn. Timestamps are offsets from the meeting start, not times of day. Source order and speaker labels are preserved. Unsupported formats receive a useful validation error; PDF, DOCX, subtitle formats and free-form text without timestamped speaker turns are not supported by the initial text importer.

### 4.3 Meeting library (FR-03, FR-09, FR-10)

The library displays title, date when known, source type, participants when known, duration when known, and processing status. Users can search by title and filter by source, date and status. Unknown metadata must not be fabricated.

Opening a ready meeting exposes its transcript and insights. Renaming or changing the date updates metadata and reindexes the meeting; it temporarily becomes unavailable to chat. Failed/indexing meetings may still be reviewed, except meetings pending deletion. Saved transcripts are immutable in this release. To correct a saved transcript, import a corrected copy and delete the old meeting.

### 4.4 Review a meeting (FR-04, FR-05)

| Information | Required behavior |
|---|---|
| Transcript | Ordered speaker turns, relative timestamps, original text |
| Summary | Concise factual overview with source references |
| Topics | Key themes supported by transcript evidence |
| Decisions | Distinguish agreed, proposed, reversed and unclear decisions |
| Actions | Task, owner if stated, deadline if stated, supporting source |
| Blockers | Explicit obstacles or dependencies |
| Open questions | Unresolved issues supported by the source |

The user can generate or regenerate insights from a ready meeting. Insight availability is independent of chat availability. Partial extraction must be visibly distinguished from complete extraction; an empty list is not evidence that nothing exists in unprocessed content. An unspecified owner or date is displayed as “Not specified.” Relative deadlines are resolved only when the meeting date and wording allow an unambiguous interpretation; preserve the original wording. Clicking an evidence reference reveals the corresponding source turn.

### 4.5 Conversational intelligence (FR-06–FR-09)

1. Start a conversation from a meeting or the assistant.
2. Select one meeting, a set of meetings, or all meetings. Scope is fixed for that conversation; all-meeting scope dynamically includes ready meetings.
3. Ask a natural-language question. The assistant searches only within the allowed scope.
4. Read the response and inspect its numbered source citations. Citations reveal the meeting, speaker, relative timestamp and exact excerpt.
5. Ask a follow-up question, or start a new conversation with a different scope.
6. Reopen previous conversations or delete them.

Example queries:

- What did the team decide about authentication?
- Who owns AUTH-104 and what deadline was mentioned?
- Why was the release delayed?
- How did the release deadline change between kickoff and product review?
- When is it due? (following a question about a specific task)
- List all action items from the selected meetings.

The assistant distinguishes confirmed facts from proposals and identifies conflicting or superseded decisions when the evidence supports it. A later meeting does not automatically override an earlier decision. For unanswerable questions it states that the information was not found. Partial answers distinguish supported facts from missing information. For exhaustive requests it discloses which meetings were processed and whether coverage is incomplete. It does not treat previous model answers as primary evidence.

### 4.6 Audio capture and import (FR-11, FR-12)

1. Choose Record or Import Audio and confirm permission to process the participants' conversation.
2. Record through the browser microphone with a visible recording state and stop/discard controls, or choose a supported audio file.
3. Submit the audio for post-recording transcription. Display a processing or error state.
4. Review a draft of timestamped text and correct speaker labels and wording as needed.
5. Set meeting title/date and save. The draft enters the normal indexing workflow.

No recording starts automatically. Unknown speakers are labelled `Unknown`; speaker identification is not promised. Audio is not permanently retained by default. A failed transcription must not create a fictitious meeting or lose the user's ability to retry with the available local recording. The app supports microphone capture, not automatic capture of remote conferencing audio. Discarding a draft saves no meeting.

### 4.7 Privacy and deletion (FR-03, FR-09)

Deleting a meeting requires confirmation. It is excluded from retrieval immediately, even if physical cleanup fails. The app removes saved transcript, insights and vectors and redacts affected generated chat answers and source references. User-authored chat text remains until the conversation is deleted. Deleting a conversation removes its messages, not its meetings. Neither operation can recall previously downloaded or externally transmitted data.

Users must be informed that the configured external AI provider receives selected transcript evidence, conversation context or audio as needed. Local storage does not mean offline processing. No provider credentials are exposed in the browser.

## 5. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-01 | Local single-user operation on a CPU; no mandatory hosted data store |
| NFR-02 | Persist canonical source data; recover search index from source records |
| NFR-03 | Ground factual AI claims in source evidence; avoid invented people, deadlines and commitments |
| NFR-04 | Communicate loading, partial results and failures; offer safe retry where supported |
| NFR-05 | Keep secrets server-side; treat uploaded and transcribed text as untrusted data |
| NFR-06 | Keyboard-accessible controls, readable source text and clear status messages |
| NFR-07 | Measure retrieval quality and response latency; avoid unsupported performance claims |
| NFR-08 | No transcript, question, audio or prompt logging by default |

## 6. Acceptance criteria

| ID | Acceptance scenario |
|---|---|
| AC-01 | A valid text file becomes a searchable meeting; a malformed file returns a specific error without affecting valid files in the same batch. |
| AC-02 | Sample import is repeatable and creates no duplicate meetings. |
| AC-03 | Meeting metadata and original transcript survive restart; title and date edits are reflected in search. |
| AC-04 | Generated insights distinguish proposals from agreed decisions and do not invent unspecified owners or deadlines. |
| AC-05 | A single-meeting question never retrieves evidence from outside that meeting. |
| AC-06 | Cross-meeting questions can cite the initial and revised release plans with their chronology. |
| AC-07 | A contextual follow-up resolves the referenced subject while preserving scope. |
| AC-08 | Every displayed citation points to an actual source excerpt; unsupported questions abstain or explicitly indicate partial evidence. |
| AC-09 | Index or provider failure is visible and recoverable; retry does not create duplicate chat messages. |
| AC-10 | A deleted meeting is excluded from future answers and affected generated history is redacted. |
| AC-11 | When audio is enabled, a recording or audio upload produces a reviewable timestamped draft, which can be saved and queried; no meeting exists before save. |
| AC-12 | Missing provider configuration disables AI-dependent operations without blocking the local meeting library and transcript import. |

Companion specifications: [Technical Design](TECHNICAL_DESIGN.md), [Backend Schema](BACKEND_SCHEMA.md), [API Contract](API_CONTRACT.md), [Testing Strategy](TESTING_STRATEGY.md).
