# MeetIQ — Backend Schema

Version: 1.0 | Status: Implementation specification

Related: [PRD](PRD.md), [Technical Design](TECHNICAL_DESIGN.md), [API Contract](API_CONTRACT.md), [Testing Strategy](TESTING_STRATEGY.md).

## 1. Persistence conventions

SQLite is the source of truth for meetings, source text, normalized turns, chunk mappings, generated insights and chat. Qdrant is a derived index and contains no independently authoritative content. The application must be able to rebuild vectors from SQLite.

Use SQLAlchemy 2.x models and Alembic migrations. UUIDs are canonical lowercase strings in SQLite; timestamps are UTC ISO 8601; meeting dates are ISO calendar dates without a time zone. All relative transcript times are integer milliseconds. Character offsets refer to Unicode code points in canonical turn text, half-open `[start,end)`, not byte offsets. JSON columns are serialized as TEXT and validated against application-owned Pydantic schemas. Enable SQLite foreign keys on every connection, WAL where supported, a bounded busy timeout and short transactions. Nullable fields are explicitly marked `?`; all others are NOT NULL. All enum values are lowercase and constrained in SQL where practicable. Use server-side UTC timestamp generation.

## 2. Logical model

```mermaid
erDiagram
    MEETINGS ||--o{ TRANSCRIPT_TURNS : contains
    MEETINGS ||--o{ CHUNKS : indexes
    CHUNKS ||--|{ CHUNK_TURN_SPANS : maps
    TRANSCRIPT_TURNS ||--o{ CHUNK_TURN_SPANS : referenced_by
    MEETINGS ||--|| MEETING_INSIGHTS : owns
    CHAT_SESSIONS ||--o{ CHAT_MESSAGES : contains
    CHAT_MESSAGES ||--o{ MESSAGE_CITATIONS : cites
    TRANSCRIPT_TURNS ||--o{ MESSAGE_CITATIONS : supports
    CHAT_MESSAGES ||--o{ MESSAGE_EVIDENCE_MEETINGS : depends_on
    MEETINGS ||--o{ MESSAGE_EVIDENCE_MEETINGS : supplies
```

## 3. Tables

### 3.1 `meetings`

| Field | Type | Constraint / meaning |
|---|---|---|
| id | TEXT | PK UUIDv4 |
| title | TEXT | 1–200 characters, trimmed |
| meeting_date | TEXT ? | Valid YYYY-MM-DD |
| source_type | TEXT | uploaded, recorded, audio_upload, demo |
| source_filename | TEXT ? | Sanitized basename, never a path |
| demo_key | TEXT ? | Unique stable fixture key, present only for demo |
| raw_transcript | TEXT | Decoded upload text or reviewed audio draft serialized in canonical form |
| duration_ms | INTEGER ? | Nonnegative, only known recording duration; never infer exact duration from last start |
| status | TEXT | indexing, ready, failed, deleting, delete_failed |
| active_generation | TEXT ? | UUID; required in ready state, null in other states |
| index_signature | TEXT ? | Signature of active index; required when ready |
| error_code | TEXT ? | Safe error code for failure |
| created_at | TEXT | UTC timestamp |
| updated_at | TEXT | UTC timestamp |

Indexes: unique non-null demo_key; `(created_at,id)`; `(status)`; `(source_type,meeting_date)`. Participants and turn count are derived from turns; participants omit `Unknown`. Title substring search may scan small local data; do not claim a B-tree accelerates arbitrary substring matching.

### 3.2 `transcript_turns`

| Field | Type | Constraint / meaning |
|---|---|---|
| id | TEXT | PK UUIDv4; immutable after save |
| meeting_id | TEXT | FK meetings.id ON DELETE CASCADE |
| ordinal | INTEGER | Nonnegative, unique within meeting |
| speaker | TEXT | Nonempty, max 120 chars; unknown literal `Unknown` |
| start_ms | INTEGER | Nonnegative, non-decreasing by ordinal |
| end_ms | INTEGER ? | >= start_ms when known |
| text | TEXT | Nonempty original turn text |

Unique `(meeting_id,ordinal)`, index `(meeting_id,start_ms)`. Equal starts and overlapping segments are allowed. Never infer exact end time from the next start. Preserve original turn text and raw source separately. Service validates order and optional known duration bounds.

### 3.3 `chunks`

| Field | Type | Constraint / meaning |
|---|---|---|
| id | TEXT | PK deterministic UUIDv5 of meeting ID, generation and ordinal |
| meeting_id | TEXT | FK meetings.id ON DELETE CASCADE |
| generation | TEXT | UUIDv4, shared by one indexing attempt |
| ordinal | INTEGER | Nonnegative position within generation |
| index_text | TEXT | Exact text passed to document embedding adapters |
| token_count | INTEGER | Positive, within configured embedding budget |
| start_ms | INTEGER | Earliest mapped source start |
| end_ms | INTEGER ? | Latest mapped end if all relevant ends are known |
| index_signature | TEXT | Dense/sparse model, tokenizer, normalization and chunker version/config fingerprint |

Unique `(meeting_id,generation,ordinal)`, index `(meeting_id,generation)`. Each chunk has at least one source span. Chunks may overlap; source text must not be lost.

### 3.4 `chunk_turn_spans`

| Field | Type | Constraint / meaning |
|---|---|---|
| chunk_id | TEXT | FK chunks.id ON DELETE CASCADE; composite PK |
| ordinal | INTEGER | Nonnegative, composite PK; span order in chunk |
| turn_id | TEXT | FK transcript_turns.id ON DELETE CASCADE |
| char_start | INTEGER | >=0 |
| char_end | INTEGER | > char_start; <= length of turn text |

Index `turn_id`. Service validates that the turn belongs to the chunk's meeting, that offsets are valid, and that sequence is chronological. Offsets cover only canonical source text, not generated metadata prefixes.

### 3.5 `meeting_insights`

| Field | Type | Constraint / meaning |
|---|---|---|
| meeting_id | TEXT | PK and FK meetings.id ON DELETE CASCADE |
| status | TEXT | pending, generating, ready, partial, failed |
| generation | TEXT ? | Source generation used for extraction |
| content_json | TEXT ? | Validated InsightsContent; present for ready/partial only |
| model_id | TEXT ? | Actual generation model |
| prompt_version | TEXT ? | Versioned prompt identifier |
| generated_at | TEXT ? | UTC timestamp of completed extraction |
| error_code | TEXT ? | Safe failure or partial reason |
| updated_at | TEXT | UTC timestamp |

One record per meeting, initialized pending. Insights are an aggregate, not mutable task records. Example `InsightsContent` (symbolic turn IDs shown for readability; real values are UUIDs):

```json
{
  "summary": {"text": "Authentication was prioritized.", "turn_ids": ["turn-a"]},
  "topics": [{"label": "Authentication", "turn_ids": ["turn-a"]}],
  "decisions": [{"text": "Defer payments", "status": "agreed", "turn_ids": ["turn-d"]}],
  "action_items": [{"task": "Complete auth API", "owner": "Alex", "due_date": "2026-12-11", "due_text": "Friday", "turn_ids": ["turn-b"]}],
  "blockers": [{"text": "Frontend depends on auth API", "turn_ids": ["turn-c"]}],
  "open_questions": [],
  "coverage": {"processed_turns": 4, "total_turns": 4}
}
```

Summary may be null for partial output. Decisions use `agreed`, `proposed`, `reversed`, `unclear`; nullable action owner, due_date and due_text; blockers and open questions are `{text,turn_ids}`. Every substantive item has at least one valid same-meeting turn ID from processed content. Count unique turns fully processed (not repeated overlapping chunks). A ready record requires complete source processing and successful merge; partial may have incomplete coverage or merge limitations. Metadata edit resets insight state and clears obsolete content. Never infer task completion.

### 3.6 `chat_sessions`

| Field | Type | Constraint / meaning |
|---|---|---|
| id | TEXT | PK UUIDv4 |
| title | TEXT | 1–200 chars, default New conversation |
| scope_type | TEXT | all, selected |
| meeting_ids_json | TEXT | `[]` for all; nonempty unique UUID array, max 50, for selected |
| created_at | TEXT | UTC timestamp |
| updated_at | TEXT | UTC timestamp |

Index `(updated_at,id)`. Scope is immutable. IDs are stored as JSON to preserve the requested scope even when meetings disappear; validate existing IDs at creation, and compute availability from current SQL state. For selected scope unavailable sources remain listed as unavailable, never silently substituted. All scope is dynamic.

### 3.7 `chat_messages`

| Field | Type | Constraint / meaning |
|---|---|---|
| id | TEXT | PK UUIDv4 |
| session_id | TEXT | FK chat_sessions.id ON DELETE CASCADE |
| ordinal | INTEGER | Nonnegative, unique per session |
| role | TEXT | user, assistant |
| content | TEXT | Question or validated generated answer |
| status | TEXT | processing, ready, failed, redacted (role-specific) |
| client_message_id | TEXT ? | UUID, required only for user; unique per session |
| reply_to_id | TEXT ? | FK chat_messages.id ON DELETE CASCADE; unique, required only for assistant |
| answer_status | TEXT ? | answered, partial, insufficient_evidence; ready assistant only |
| model_id | TEXT ? | Actual model; null when no model called |
| error_code | TEXT ? | Safe generation failure code; failed user only |
| diagnostics_json | TEXT ? | Optional structured diagnostics; no raw prompts, questions or transcript |
| created_at | TEXT | UTC timestamp |
| updated_at | TEXT | UTC timestamp |

Unique `(session_id,ordinal)`, `(session_id,client_message_id)`, `reply_to_id`. Service enforces same-session user reply target and one assistant reply per user. User states processing → ready/failed; assistant ready → redacted. A failed user message may retry with same ID/content only when it is the latest user turn; older failed turns cannot be inserted into a later conversation. New message while session processing receives conflict. Retry completed ID returns existing response without model calls; same ID/different content conflicts. Preserve only complete ready non-redacted exchanges as history. Redaction clears answer_status, model_id and diagnostics and replaces content with fixed notice. User message text is retained.

### 3.8 `message_citations`

| Field | Type | Constraint / meaning |
|---|---|---|
| message_id | TEXT | FK chat_messages.id ON DELETE CASCADE; composite PK |
| citation_number | INTEGER | Positive; composite PK, contiguous starting at 1 |
| turn_id | TEXT | FK transcript_turns.id ON DELETE CASCADE |
| char_start | INTEGER | >=0 |
| char_end | INTEGER | > char_start, <= length of turn text |

Index `turn_id`. Only assistant messages may cite; every cited span must be in model-supplied evidence. Render metadata and exact excerpt from canonical SQL. Multi-turn support uses multiple citations. The inline marker `[n]` maps to one row. Metadata reflects current meeting record; historical wording may reflect earlier metadata.

### 3.9 `message_evidence_meetings`

| Field | Type | Constraint / meaning |
|---|---|---|
| message_id | TEXT | FK chat_messages.id ON DELETE CASCADE; composite PK |
| meeting_id | TEXT | FK meetings.id ON DELETE CASCADE; composite PK |

Index `meeting_id`. Track all meetings supplied to any model call for an answer, including query rewriting and transitive dependencies of prior assistant messages used as history, even if not cited. This conservative dependency set drives deletion redaction. Do not store unneeded prompt copies.

## 4. Qdrant collection

Collection `meetiq_chunks_v1`, configurable. Point ID equals the SQL chunk UUID. Named dense `dense`: float vector length 384, cosine distance. Named sparse `bm25`: indices/values using FastEmbed `Qdrant/bm25` with Qdrant `Modifier.IDF`.

```python
vectors_config = {"dense": models.VectorParams(size=384, distance=models.Distance.COSINE)}
sparse_vectors_config = {"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)}
```

Payload contract:

```json
{
  "meeting_id": "77fa8f83-e75e-4f90-8d0d-691c2c210df9",
  "generation": "f2eef643-1cd6-4395-905c-ddc2a003478d",
  "chunk_position": 3,
  "meeting_date": "2026-12-07",
  "speakers": ["Sarah", "Alex"],
  "start_ms": 70000,
  "end_ms": null,
  "source_type": "uploaded",
  "index_signature": "bge-small+bm25+turn-chunker-v1"
}
```

No duplicate canonical source text in payload. Filters must match allowed active meeting/generation *pairs*, not independent lists. Apply identical filters to dense and sparse queries. Recheck candidates against SQLite. Add payload indexes on relevant fields when using Qdrant server mode; embedded local mode may not use them. Changes to embedding configuration require compatible collection rebuild; never mix vector spaces or silently search with a different index signature.

## 5. Consistency and lifecycle

No cross-store ACID transaction exists. Use recoverable staged publication and short SQL transactions. Serialize lifecycle/index mutations with a process-local lock; remote LLM calls execute outside locks and DB transactions.

```mermaid
stateDiagram-v2
    [*] --> indexing
    indexing --> ready: verified generation
    indexing --> failed: error
    failed --> indexing: retry
    ready --> indexing: metadata change or rebuild
    ready --> deleting
    failed --> deleting
    deleting --> delete_failed: cleanup error
    delete_failed --> deleting: retry
    deleting --> [*]: cleanup complete
```

**Import / retry:** Parse and validate before saving. Commit meeting, turns and pending insight row in indexing state. Allocate generation, write chunk rows/spans, upsert points in bounded batches, verify exact count of generation. Publish ready state and active generation in SQL only after verification. Clean inactive generations. On error preserve canonical source, mark failed and best-effort remove partial points. A retry rebuilds with a fresh generation, removing or ignoring stale points. Invalid files create no meeting. Demo import uses stable keys and checks uniqueness under lock.

**Metadata update:** Ready or failed meeting only. Set indexing, clear active generation, reset insights, update metadata, rebuild; if error preserve updated metadata and failed state. Old historical citations remain valid because turns are immutable. Querying indexing/failed meetings is disallowed. Transcript can still be read unless deleting.

**Insights:** Start only when ready. Set generating, capture active generation, release lock, call provider. Publish only if current generation still matches. Clear stale content when starting regeneration; on failure mark failed or partial if validated partial extraction exists. Interrupted generating records become failed on startup.

**Chat:** Reserve one user message under session lock, resolve scope and generation snapshot. Generate outside mutation lock. At final publish recheck all supplied evidence generations, history dependencies and session state. If changed, discard result and mark failed with SOURCE_CHANGED (if session still exists). Persist assistant row, citation rows and dependency rows in one SQL transaction, mark user ready. A model-free abstention may have zero dependencies. Session deletion is blocked during processing.

**Meeting deletion:** Set deleting, clear active generation and commit before physical cleanup; block source access and mask dependent assistant messages in all history reads immediately. Delete Qdrant points for every meeting generation and verify zero. In one SQL transaction redact all dependent assistant rows, delete their citations and dependency records, then delete canonical meeting rows via cascade. Redaction also clears diagnostics and model metadata. If any step fails set delete_failed, keep excluded/masked and allow DELETE retry. New answers cannot use masked or redacted history. User-authored questions remain; previous external transmissions cannot be recalled. Repeated DELETE of already absent meeting returns 204.

**Restart and maintenance:** Mark stale indexing/generating/processing rows failed, stale deleting rows delete_failed. Verify ready generation counts and index signature at startup; mark mismatches failed and require retry/rebuild. If entire index is incompatible, recreate collection in an exclusive maintenance operation and mark all affected meetings failed until reindexed. Database remains authoritative. Back up SQLite using its backup mechanism or a quiesced consistent copy; index can be recreated. Restore tests must ensure vectors and canonical data agree.

## 6. Implementation invariants

- All schema changes go through Alembic migrations; test upgrade of an empty DB.
- Enable FK enforcement and test cascades; no dangling citations or searchable orphan points.
- Source spans, enum transitions, role-specific fields and cross-table ownership are validated in services where SQL alone is insufficient.
- All lifecycle checks use the canonical SQL state; no search result can bypass scope or generation checks.
- Never hold a DB transaction across embedding or external inference; bound concurrency and maintain a single embedded-index owner.
- Do not persist provider credentials, raw audio, raw provider payloads or hidden reasoning.
