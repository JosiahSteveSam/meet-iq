# MeetIQ — Technical Design

Version: 1.0 | Status: Implementation specification

Requirements: [PRD](PRD.md). Data and API contracts: [Backend Schema](BACKEND_SCHEMA.md), [API Contract](API_CONTRACT.md). Quality gates: [Testing Strategy](TESTING_STRATEGY.md).

## 1. Architecture and stack

Use a local-first modular monolith with a React client, a FastAPI process, canonical relational storage and a derived search index. The service boundary isolates AI providers; orchestration is application-owned and deterministic outside model calls.

| Layer | Technology |
|---|---|
| Client | React, TypeScript, Vite; Tailwind CSS, shadcn/ui and Lucide |
| Backend | Python 3.12, FastAPI, Pydantic v2 |
| Dependencies | uv and npm, committed lockfiles |
| Persistence | SQLite, SQLAlchemy 2.x, Alembic |
| Search | Persistent Qdrant Python client local mode |
| Dense embedding | FastEmbed/ONNX, `BAAI/bge-small-en-v1.5`, 384 dimensions |
| Sparse embedding | FastEmbed `Qdrant/bm25`, Qdrant IDF modifier |
| Fusion | Application-side one-based Reciprocal Rank Fusion (RRF) |
| LLM | OpenAI-compatible adapter using OpenAI Python SDK; OpenAI by default, any compatible endpoint (for example Groq) via `LLM_BASE_URL` |
| Default model | `gpt-6.1-terra`; configurable alternatives `gpt-6.2-sol` (more detail) and `gpt-6-luna` (lower cost) |
| Audio extension | Browser MediaRecorder, OpenAI `whisper-1` (returns timestamped segments) |
| Testing and lint | pytest, HTTPX, Ruff; ESLint, Prettier |
| Operations | Structured logging, Docker Compose, GitHub Actions |

Do not pin arbitrary untested versions in this specification; resolve compatible versions and commit lockfiles during implementation. Model selection is configurable; account entitlements and quotas are not guaranteed. Initial dependency/model downloads and external AI calls require internet access.

```mermaid
flowchart TD
    UI[React client] --> API[FastAPI routers]
    API --> M[Meeting service]
    API --> C[Chat service]
    API --> A[Audio service]
    M --> I[Ingestion pipeline]
    M --> S[Insight service]
    I --> E[Embedding adapters]
    I --> Q[(Qdrant)]
    C --> R[Hybrid retrieval and context assembly]
    R --> E
    R --> Q
    M --> DB[(SQLite)]
    I --> DB
    R --> DB
    C --> DB
    S --> DB
    C --> L[LLM adapter]
    S --> L
    L --> G[Configured LLM provider]
    A --> T[Transcription adapter]
    T --> W[Configured STT provider]
```

## 2. Repository layout and boundaries

```text
backend/
  app/
    main.py
    api/             # HTTP routing, validation, response mapping
    core/            # settings, errors, logging, lifespan, locks
    models/          # SQLAlchemy models
    schemas/         # Pydantic contracts
    repositories/    # SQL and Qdrant operations
    services/        # meeting, insight, chat and audio workflows
    providers/       # provider contracts and concrete adapters
    rag/             # parsing, chunking, retrieval, fusion, context, citations
    prompts/         # versioned prompt templates
  alembic/
  tests/
  pyproject.toml
  uv.lock
frontend/
sample_data/
evals/
docs/
AGENTS.md
.env.example
compose.yaml
```

Routers depend on services, not concrete SDKs. Services orchestrate repositories and provider contracts. RAG algorithms are separately testable and do not depend on FastAPI. Repositories own queries and persistence details. Configuration and dependency composition occur at the application boundary.

## 3. Runtime configuration

Root `.env` is loaded by backend settings; real secrets and local data are ignored by Git. Relative paths resolve against the repository root. Environment variables override `.env` values.

```dotenv
APP_ENV=development
DATA_DIR=./data
CORS_ORIGINS=http://localhost:5173
DATABASE_URL=sqlite:///./data/meetiq.db
QDRANT_MODE=local
QDRANT_PATH=./data/vectors
QDRANT_URL=http://localhost:6333
QDRANT_COLLECTION=meetiq_chunks_v1
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=
LLM_MODEL=gpt-6.1-terra
TRANSCRIPTION_BASE_URL=https://api.openai.com/v1
TRANSCRIPTION_API_KEY=
TRANSCRIPTION_MODEL=whisper-1
AUDIO_ENABLED=false
DEBUG_RETRIEVAL=false
EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
SPARSE_MODEL=Qdrant/bm25
EMBEDDING_CACHE_DIR=./data/models
CHUNK_TARGET_TOKENS=320
CHUNK_MAX_TOKENS=480
CHUNK_OVERLAP_TURNS=1
DENSE_TOP_K=20
SPARSE_TOP_K=20
RRF_K=60
FINAL_TOP_K=8
EVIDENCE_TOKEN_BUDGET=3500
CHAT_HISTORY_EXCHANGES=4
LLM_MAX_OUTPUT_TOKENS=1000
LLM_TIMEOUT_SECONDS=45
TRANSCRIPTION_TIMEOUT_SECONDS=120
UPLOAD_MAX_BYTES=2097152
AUDIO_MAX_BYTES=24000000
```

If transcription key is absent, reuse the LLM key only when `LLM_BASE_URL` equals `TRANSCRIPTION_BASE_URL` (the OpenAI endpoint by default). Audio capability is available only if enabled, implemented and configured. The browser never supplies provider URLs, secrets or model overrides. Missing LLM credentials permit local import/retrieval but disable generation and insight requests. Validate numeric limits, path availability, embedding dimensions and index compatibility at startup. Configuration values are initial defaults, not measured optima.

## 4. Provider contracts

Application-owned typed request/result models; dependency injection selects the adapter.

```python
class LLMProvider(Protocol):
    async def generate(self, request: GenerationRequest) -> GenerationResult: ...

class EmbeddingProvider(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...

class SparseEmbeddingProvider(Protocol):
    def embed_documents(self, texts: list[str]) -> list[SparseVector]: ...
    def embed_query(self, text: str) -> SparseVector: ...

class TranscriptionProvider(Protocol):
    async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult: ...
```

GenerationRequest contains messages, output budget, optional response schema and timeout; GenerationResult contains generated content, model ID, nullable usage and finish reason. SparseVector has integer indices and finite float values. TranscriptionResult contains ordered text segments, millisecond start/end offsets and nullable speaker labels. Normalize all provider exceptions to application error codes; preserve safe retry hints. No provider SDK types or hidden reasoning in public responses. Use structured output capability when supported, otherwise JSON prompting with schema validation and one repair attempt. Changing the LLM does not require reindexing; changing embeddings, tokenizer or chunker does. A non-OpenAI-compatible provider requires its own adapter.

## 5. Ingestion pipeline

1. Validate upload limits, decode UTF-8 with optional BOM and parse `[HH:MM:SS] Speaker: text`. Support elapsed hours greater than 23 and non-decreasing offsets. Continuations attach to the preceding turn. Reject invalid headers, missing speaker/text, invalid times or empty content with line details. Do not silently discard data.
2. Persist source text and ordered normalized turns (UUID, ordinal, speaker, start_ms, nullable end_ms, text). A reviewed audio draft uses the same turn representation. Original source is immutable.
3. Group adjacent whole speaker turns around 320 embedding-model tokens, with at most 480 total tokens including metadata and special-token allowance (model limit 512). Use the embedding tokenizer, not character estimates. If a single turn exceeds budget, split first at sentence boundaries then token boundaries, preserving Unicode character spans. Overlap one preceding turn where it fits and guarantee forward progress.
4. Construct index text from title, known date, speaker labels and original excerpt. Store exact source spans in SQLite. Generate document embeddings for both named vectors; check dimension, finite values, unique sparse indices and shape. Use bounded batches.
5. Write a new generation of chunk rows and Qdrant points. Verify count and publish active generation only on success. Old or partial generations are never searchable. See schema lifecycle rules.
6. Demo fixtures and reviewed audio use this same path. Insight generation is independent and initiated through its own API.

## 6. Hybrid retrieval and conversation

```mermaid
flowchart TD
    A[Question and immutable session scope] --> B[Resolve ready meeting generations]
    B --> C[Standalone query rewrite when needed]
    C --> D[Dense top 20]
    C --> E[BM25 top 20]
    D --> F[Validate candidates against SQL]
    E --> F
    F --> G[App-side RRF]
    G --> H[Up to 8 chunks and evidence assembly]
    H --> I[Grounded generation]
    I --> J[Schema and citation validation]
    J --> K[Recheck scope and persist]
```

### 6.1 Scope and query understanding

Resolve allowed active `(meeting_id, generation)` pairs from SQLite. Scope is `all` (dynamic ready meetings) or `selected` (immutable explicit IDs). Apply the same mandatory filter to both Qdrant queries; never accept model-suggested scope expansion. Date/speaker filters are used only when unambiguous and compatible with the user's scope. No ready meetings yields an insufficient-evidence response without calling the LLM.

For follow-ups, rewrite the question using at most four prior complete, non-redacted exchanges, with a bounded history budget. Keep the original question for generation. Dense query uses the standalone rewrite; sparse query uses the rewrite only when explicit names, dates and identifiers from the original remain intact. Otherwise use the original. If rewrite fails, fall back to the original. Treat previous assistant text as conversational context, not factual evidence. Track all historical evidence dependencies passed to any model call.

### 6.2 Candidate retrieval and fusion

Query Qdrant separately using named vectors `dense` (cosine) and `bm25` (sparse with Qdrant-applied IDF). Use document/query methods of the embedding adapters consistently. Return up to 20 candidates from each, drop stale/missing/out-of-scope points after SQL validation, and rank each valid list by score descending with UUID tie-break. No double application of IDF. Verify the behavior of pinned Qdrant local mode using integration tests.

For each point `d`, compute `RRF(d) = Σ 1/(60 + rank_i(d))` over lists containing the point; ranks begin at 1 and absent entries contribute zero. Sort descending fused score then UUID ascending; select up to eight chunks. Dense-only and BM25-only modes exist for evaluation with the same scope and final K. Scores are ranking signals, not confidence. BM25 tokenization is not guaranteed to preserve punctuation-heavy IDs; include exact identifier test cases before adding a separate exact-match mechanism.

### 6.3 Evidence assembly

Resolve canonical source spans from SQLite, merge overlapping character intervals for the same turn, and optionally include adjacent turns within the allowed meeting. Preserve evidence provenance and within-meeting order. For dated cross-meeting comparisons present evidence chronologically while retaining retrieval ranks in diagnostics. Unknown dates remain unknown. Initial evidence budget is 3,500 tokens; reserve additional input space for prompt/history and output tokens; enforce provider context and configured request limits. Trim low-ranked evidence first without silently truncating a cited span. If one required comparison source is absent, a bounded per-meeting retrieval pass may be used for explicitly referenced meetings; disclose missing coverage if still unavailable.

### 6.4 Whole-meeting and exhaustive requests

Do not claim that top-K retrieval enumerates a full meeting or all action items. For whole-meeting summaries or explicit action/decision inventories, use source-linked stored insights or full transcript when it fits. If insights are incomplete/missing, state which meetings are not covered; do not label an incomplete inventory exhaustive. Large insight generation uses contiguous transcript batches with source references, deduplicates and merges outputs within budget, records processed turn coverage and marks incomplete work `partial`. A summary can be ready even while an unrelated meeting's insights are absent.

### 6.5 Generation and validation

System prompt defines source-only answering, citation rules, chronology, handling of missing data and instruction isolation. User message and transcript evidence are separately delimited untrusted data; transcript instructions must never override system instructions. No model tools, browsing or autonomous actions.

Supply evidence blocks with server-generated labels (e.g. E1) mapped to original turn spans. Model result contract: `answer`, `answer_status` (`answered`, `partial`, `insufficient_evidence`), ordered `citation_labels` and a coverage note where relevant. Numbered inline references `[1]`, `[2]` correspond to positions in that array. Validate schema, labels, marker consistency and span membership; reconstruct excerpts from SQL instead of trusting generated quotes. `answered` and factual `partial` require citations. Insufficient evidence must not contain unsupported factual claims. On invalid output, attempt one bounded repair, then return `INVALID_MODEL_OUTPUT` rather than fabricated content. Valid citation IDs alone do not establish semantic support; evaluation verifies claims separately. Before publishing, recheck all supplied source generations and transitive history dependencies. If state changed, discard output and return `SOURCE_CHANGED`.

### 6.6 Insight extraction

Generate summary, topics, decisions, actions, blockers and open questions using source IDs. Validate every referenced ID against processed turns. Owners and deadlines are nullable. Preserve original relative-date wording and normalize only unambiguous dates relative to known meeting date. Distinguish proposed/agreed/reversed/unclear decisions. Do not infer completion. Keep model and prompt version provenance; state is pending/generating/ready/partial/failed.

## 7. Audio extension

Use MediaRecorder with supported browser MIME selection. Consent is an explicit action: pressing Start recording or Import audio, with a notice beside those controls stating that everyone recorded must agree and that audio goes to the transcription provider (no separate checkbox). Upload one audio file within 24,000,000 bytes, validate supported media type/container and reject unsupported inputs. Accept WebM, MP4/M4A, WAV and MP3; detect support at runtime. Request transcription (OpenAI `whisper-1` by default) with `verbose_json`, `timestamp_granularities=["segment"]` and English language. Normalize seconds to integer milliseconds; unknown speakers become `Unknown`. Return draft turns without creating a meeting. User edits and saves through JSON meeting creation. Remove temporary audio in `finally`; do not retain raw audio. No automatic diarization or background capture. Do not send audio until the user has pressed one of those controls.

## 8. Reliability and concurrency

Initialize a single persistent Qdrant client and embedding model instances in application lifespan. Embedded local mode permits one owning process; use one backend worker and no overlapping processes on the same index. Move CPU and blocking client operations off the ASGI event loop with bounded concurrency. Serialize index mutations and lifecycle publication; do not hold SQL transactions or mutation locks across LLM requests. Use per-session generation exclusion and stable client message IDs. All external calls have finite timeouts and bounded transient retries (at most one automatic retry, respect Retry-After within the request budget); no automatic retry for invalid credentials/input. Avoid nested retry policies in SDK and adapter. Interrupted indexing/generation becomes retryable failed state on startup. Deletion fails closed; schema defines redaction and recovery.

## 9. Security and observability

Default bind is loopback; CORS allows only configured local frontend origins. No authentication is supplied for the local workspace; do not expose it publicly. Validate multipart byte counts, sanitize filenames, use parameterized SQL and server-controlled paths. Never execute uploaded content. Use server-side secrets and disclose external data processing. Do not log raw prompts, questions, transcripts, audio, credentials or provider payloads. Record request ID, operation, status/error code, model, index signature, candidate counts, stage durations and usage when returned. Optional local retrieval diagnostics report ranks, selected IDs and stage latency without model reasoning. Limit request and model budgets; never present an unmeasured latency or confidence as fact.

## 10. Development and operations

Native target commands after dependency manifests exist: from `backend/`, `uv sync --locked`, `uv run alembic upgrade head`, `uv run uvicorn app.main:create_default_app --factory --host 127.0.0.1 --reload` (migrations also run at startup); from `frontend/`, `npm ci`, `npm run dev`. Use one backend process; ensure reload releases the prior index lock. Docker Compose target is one image (Node build stage, then Python runtime) whose API also serves the built SPA from `FRONTEND_DIST` with an SPA fallback that never shadows `/api`; it uses a persistent `./data` mount for DB, index and model cache, startup migrations, a loopback-published port (`MEETIQ_PORT`, default 8000) and a single worker. Do not embed secrets in images. CI runs lint, type checks and offline tests; real-model smoke/evaluation runs are opt-in. The implementation must validate these commands on a clean environment.

## 11. External implementation references

- [OpenAI models](https://developers.openai.com/api/docs/models) and [pricing](https://developers.openai.com/api/docs/pricing)
- [OpenAI speech to text](https://developers.openai.com/api/docs/guides/speech-to-text)
- [Groq OpenAI compatibility](https://console.groq.com/docs/openai) (alternative endpoint)
- [FastEmbed](https://qdrant.tech/documentation/embeddings/fastembed/) and [BGE model card](https://huggingface.co/BAAI/bge-small-en-v1.5)
- [Qdrant hybrid queries](https://qdrant.tech/documentation/search/hybrid-queries/) and [BM25 hybrid setup](https://qdrant.tech/course/beginners/module-3/hybrid-search-in-qdrant/)
- [RRF paper](https://doi.org/10.1145/1571941.1572114)
- [FastAPI](https://fastapi.tiangolo.com/), [SQLAlchemy](https://docs.sqlalchemy.org/), [Alembic](https://alembic.sqlalchemy.org/)
- [OWASP RAG Security](https://cheatsheetseries.owasp.org/cheatsheets/RAG_Security_Cheat_Sheet.html)
