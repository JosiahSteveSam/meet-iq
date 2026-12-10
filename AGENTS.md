# MeetIQ — Repository Instructions

## Scope and source of truth

Read the specifications before modifying behavior:

- [Product requirements](docs/PRD.md): product behavior and acceptance criteria.
- [Technical design](docs/TECHNICAL_DESIGN.md): architecture, dependencies and RAG algorithms.
- [Backend schema](docs/BACKEND_SCHEMA.md): persistence, lifecycle and data invariants.
- [API contract](docs/API_CONTRACT.md): public interface and validation.
- [Testing strategy](docs/TESTING_STRATEGY.md): verification and evaluation.

These documents describe intended behavior, not proof of implementation. If two specifications conflict, identify the conflict and resolve it explicitly before changing code; update affected specifications and tests together. Do not introduce product scope or visual design not requested. Frontend visual specification will be maintained separately when defined. Keep README user-authored; do not generate or overwrite personal design rationale without explicit instruction.

## Development workflow

1. Read existing code, relevant specs and tests before editing. Identify the smallest coherent change.
2. Implement within the specified module boundaries. Prefer existing dependencies and conventions; add a dependency only for a clear requirement.
3. Add tests for changed behavior, including failure paths where relevant. Use fakes for external providers in deterministic tests.
4. Run relevant checks and inspect actual output. Distinguish passed, failed and not run. Do not invent benchmark results, test success or completed functionality.
5. Summarize changed files, verification, known limitations and any specification deviation. Do not commit or push unless requested.

## Architectural rules

- Keep the backend a modular monolith. API routers are thin; services orchestrate workflows; repositories own storage; RAG algorithms remain framework-independent; provider adapters own SDK calls.
- No direct provider (OpenAI/Groq) SDK/client call from meeting/chat/RAG business logic. Use injected LLM, dense/sparse embedding and transcription interfaces. No provider-specific response objects outside adapters.
- SQLite is canonical. Qdrant is derived and rebuildable. Never trust vector payload as source content. Enforce active meeting/generation pair filters on both retrieval paths and recheck SQL.
- Keep hybrid retrieval as dense + BM25 + deterministic app-side one-based RRF. Do not replace it with dense-only search or an untested framework. Retrieval changes require evaluation against baseline.
- Preserve source turn IDs, timestamps and Unicode spans. Verify model-supplied citation labels against assembled evidence; reconstruct excerpts server-side. Do not invent metadata or facts.
- Keep blocking CPU/storage work off ASGI event loop, bound concurrency, use one embedded-Qdrant owning process. Never hold SQL transactions across remote calls. Follow lifecycle and deletion/redaction invariants.
- Use Alembic migrations for schema changes. Update SQLAlchemy models, Pydantic schemas, API contract and tests together. No destructive migration without explicit approval and data-preservation plan.
- Do not introduce distributed queues, microservices, agent frameworks, auth systems or hosted infrastructure as part of the local release unless specifications are revised.

## Coding standards

Python 3.12, typed public functions, Pydantic v2 at boundaries, SQLAlchemy 2.x, clear module/function names and small cohesive units. Use Ruff formatting/lint, explicit exceptions with safe error mapping, dependency injection and context-managed resources. Prefer composition over speculative abstractions. No broad `except` that hides failures, silent fallbacks or unbounded retries. Comments explain why, not obvious syntax.

TypeScript strict mode; typed API client and response contracts, feature-oriented organization, reusable accessible components. Avoid `any` without explanation and do not duplicate server business rules in UI. Render all loading/empty/error/partial states. No fabricated successful responses or hardcoded AI answers in application code. Test fixtures and mock responses must be clearly identified and isolated.

Use uv and npm lockfiles; avoid floating or unrelated dependency upgrades. Keep formatting changes scoped. Do not commit generated model caches, local DB/index files, recordings, secrets, logs or virtual environments. Keep `.env.example` secret-free.

## Security and privacy

Bind local runtime to loopback, allow only configured origins. Treat transcript, audio-derived text, user content and model output as untrusted. No shell execution, external fetching or tool invocation based on transcript instructions. Enforce upload/type/size constraints, parameterized SQL, canonical server-controlled paths, explicit recording consent and temporary audio cleanup. Provider keys stay on backend; never include them in client bundles, logs or error messages. Avoid logging transcript, question, prompt, raw audio or provider payloads. Never expose model hidden reasoning. Do not silently send data to a new provider or enable telemetry.

## Tests and verification

Follow [Testing Strategy](docs/TESTING_STRATEGY.md). Unit and integration tests must run without paid APIs. Live tests are opt-in; do not consume external quotas unexpectedly. Use deterministic fake providers and temporary SQLite/Qdrant for routine tests, real embeddings for compatibility/evaluation. Regression tests should cover scope isolation, source changes, index failure, idempotency, redaction and invalid model output.

Target backend checks: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest -m 'not live and not models'`. Target frontend checks: `npm run lint`, `npm run typecheck`, `npm run build`. Use actual repository scripts once established. Do not disable lint/tests to make a change pass. Report unavailable prerequisites and unrun checks transparently.

## Completion criteria

A change is complete when its intended product behavior, contract, error states and relevant acceptance criteria are implemented, tests added and executed where possible, documentation synchronized, and limitations disclosed. Optional extensions must be capability-gated; do not show unavailable functionality as operational. Keep the product usable when optional extensions are disabled.
