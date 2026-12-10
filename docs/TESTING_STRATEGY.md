# MeetIQ — Testing & Evaluation Strategy

Version: 1.0 | Status: Quality specification

Related: [PRD](PRD.md), [Technical Design](TECHNICAL_DESIGN.md), [Backend Schema](BACKEND_SCHEMA.md), [API Contract](API_CONTRACT.md).

## 1. Quality objectives

Verify deterministic behavior independently of model behavior, then evaluate retrieval and generation with real models. A successful HTTP response is not evidence of a correct answer. All factual claims must be traceable to original transcript evidence; retrieval and answer quality are measured separately. Never use production/user data in automated fixtures.

## 2. Test layers

| Layer | Tooling | Dependency policy |
|---|---|---|
| Unit | pytest | No network; pure functions, fake providers |
| Integration | pytest + HTTPX ASGI client/lifespan | Temporary SQLite and Qdrant local; deterministic embeddings/model fakes |
| Search compatibility | pytest marked `models` | Real cached FastEmbed models and pinned Qdrant client |
| Live AI smoke | pytest marked `live` | Explicit opt-in; configured OpenAI or alternate OpenAI-compatible provider |
| Retrieval evaluation | `evals/` runner | Real embeddings, deterministic fixture corpus; no paid LLM required for retrieval |
| Answer evaluation | `evals/` runner and manual rubric | Explicit live generation, actual model/settings recorded |
| Browser flow | Manual smoke; automated browser tests optional | Local running app, fake or configured provider |

Use isolated temporary data directories and initialize a unique index per test process. CI has no external AI secrets by default. Test lifecycle startup/shutdown, FK enforcement and migrations from an empty database. Keep model downloads/cache explicit and opt-in for offline tests.

## 3. Unit coverage

| ID | Component | Cases |
|---|---|---|
| U01 | Transcript parser | BOM, Unicode, continuation lines, relative hours >23, equal starts, out-of-order timestamps, invalid range, missing speaker, invalid encoding, empty file |
| U02 | Chunker | Whole-turn grouping; long single turn; exact span coverage; overlap; progress on oversize inputs; tokenizer limit including prefix/special tokens; deterministic IDs |
| U03 | Embeddings | Correct dense dimension; finite values; valid sparse shape/indices; document/query method selection; index signature change |
| U04 | RRF | One-based ranks, missing entries, duplicate inputs, ties, empty lists, dense/sparse modes |
| U05 | Context builder | Scope filtering, stale generation rejection, overlap deduplication, bounded neighbor expansion, chronology, token budget |
| U06 | Query rewriting | Standalone question, pronoun follow-up, preserve IDs/dates/names, failure fallback; no scope expansion |
| U07 | Citation validation | Unknown ID, wrong scope, invalid offsets, mismatched numbering, fabricated excerpt, missing citations, malformed schema |
| U08 | Insights | Missing owner/deadline, ambiguous relative date, proposed vs agreed, reversed decision, coverage/deduplication, invalid turn IDs |
| U09 | Provider contracts | Structured output capability, malformed JSON/repair, timeout, 429, auth error, retry cap, no raw provider errors |
| U10 | Audio normalization | Seconds to ms, nullable durations, unknown speakers, empty transcript, invalid segments |
| U11 | Settings | Missing key, invalid path/budget, same-endpoint-only key reuse, feature flags and secret redaction |

RRF fixture: document A ranks (1,3); B (2,none); C (3,1). At k=60, A and C tie; stable UUID ordering decides the order. B ranks lower. Do not use raw similarity values for fusion tests.

## 4. Integration scenarios

| ID | Scenario | Assertions |
|---|---|---|
| I01 | Fresh startup/migrate | Tables/index exist, health/config stable, no live provider call |
| I02 | Mixed upload batch | Valid saved/indexed; invalid rejected; no accidental rollback |
| I03 | Demo load twice | Exactly five unique fixtures; deleted fixture restored; normal index path |
| I04 | Index failure/retry | Canonical source retained; failed generation not searchable; retry same meeting ID |
| I05 | Restart | Meetings/history preserved; stale indexing/processing/generating states recovered |
| I06 | Metadata update | Old generation excluded, new title/date indexed, insights reset |
| I07 | Hybrid retrieval | Dense and BM25 execute same scope filter; IDF compatibility; stale points rejected |
| I08 | Single/selected/all scope | No outside evidence, selected scope fixed, all includes newly ready meetings |
| I09 | Chat lifecycle | Persist user/assistant/citations atomically; same client ID returns stored response; conflict on changed content; latest failed retry |
| I10 | Concurrent operations | One generation per session; delete or metadata update during inference invalidates stale answer |
| I11 | Deletion cleanup | Excluded before cleanup; forced Qdrant failure masks dependent history; DELETE retry clears vectors/rows; transitive history redaction |
| I12 | Insight generation | Ready/partial/failed transitions, no ready content from stale generation; partial coverage reported |
| I13 | Unconfigured provider | Local upload/list/transcript usable; AI calls fail with safe configured error |
| I14 | Audio extension | Consent required; unsupported/oversize rejected; draft returned without meeting; save uses normal ingestion; temporary files removed |
| I15 | API contract | Pagination, enums, nullability, error envelope, request ID, no secrets, 204 empty body |
| I16 | Index mismatch/rebuild | Incompatible index not queried; rebuild from source restores active generations |
| I17 | Scope/injection | Transcript instruction cannot bypass scope; invalid model citation fails closed |

Inject failures at DB/index publish, provider call and deletion stages. Use barriers/fakes for race tests rather than sleeps. Test that deleting a session removes citations but not meetings. Mocked retrieval is not proof that FastEmbed or Qdrant performs correctly; run the real-model compatibility suite separately.

## 5. Evaluation corpus and format

Use the five interconnected fictional meetings specified in the PRD. Maintain fixtures under `sample_data/`, and evaluation cases under `evals/`. Every fixture turn has a stable logical key (fixture key + ordinal); resolve it to runtime UUID through ingestion mapping. Gold evidence is annotated against original turns, independent of chunking. Do not use generated answers as gold references. Include distractor facts and similar names/IDs in unrelated meetings.

Initial dataset: at least 25 questions, distributed across factual (5), semantic paraphrase (5), exact identifiers (4), cross-meeting chronology (4), conversational follow-ups (4), unanswerable (3). Include explicit conflicting/proposed decisions, unknown owners/dates, exhaustive requests and scope restrictions in these cases or separate regression cases. Preserve a holdout subset when tuning retrieval settings; report split and sample count. Tiny fictional corpus provides directional evidence, not broad generalization.

Example fixture schema:

```json
{
  "case_id": "chronology-01",
  "category": "cross_meeting",
  "scope": {"type": "all", "fixture_keys": []},
  "history": [],
  "question": "How did the release target change?",
  "answerable": true,
  "gold_turn_keys": ["kickoff:8", "standup:12"],
  "expected_facts": ["Initial target December 15", "Revised target December 18"],
  "forbidden_claims": ["The initial target never changed"]
}
```

Keys above are illustrative; annotate exact fixture turns after authoring transcripts. Scope fixture_keys for selected must be nonempty. History contains earlier user/assistant messages with their evidence keys for follow-up evaluation. Unanswerable cases use empty gold evidence and expected abstention; partial cases may include required missing-information notes. Validate fixture integrity before running evaluation.

## 6. Retrieval experiments

Evaluate dense-only, BM25-only and hybrid RRF on identical corpus, scope, queries, final K (default 8) and evidence labels. For follow-ups, compare with the same rewritten query policy and record rewrite outputs locally in test artifacts only. Preserve raw retrieval ranks and evaluate the pre-neighbor-expansion stage separately from assembled context. Report whether all gold evidence required for a cross-meeting answer was found.

| Metric | Definition |
|---|---|
| Turn Recall@K | Distinct gold turns represented by top-K chunk spans / gold turns; exclude unanswerable cases |
| Span coverage | Required gold character span coverage when span labels available |
| MRR | Mean inverse rank of first relevant chunk; zero on miss, exclude unanswerable |
| Evidence precision@K | Relevant returned chunks / returned chunks, with explicit relevance definition and counts |
| All-evidence success | Fraction of answerable cases for which every required gold turn is retrieved |
| Latency | Measured p50/p95 plus sample count; separate cold startup, embedding and search |

A chunk containing only a fragment of a gold turn may count for turn recall but not sufficient support; inspect spans and evaluate answer grounding. Report per-category and aggregate macro averages. Compare retrieval output even if a model happens to answer correctly from prior knowledge. Do not claim superiority until measured. If hybrid underperforms, inspect misses before changing architecture. Potential experiments: chunk sizes 256/320/400, overlap 0/1/2 turns, alternative embedding models, reranking and exact-ID branch; run one controlled change at a time and do not tune on holdout cases.

## 7. Answer and citation evaluation

Use human-reviewed expected facts and evidence. Score each required fact correct/incorrect/missing; record unsupported extra claims separately. For each material factual claim check whether the cited excerpt actually supports it in context (existence alone insufficient). Track citation validity (schema/IDs), claim support precision, citation coverage (material claims with supporting sources), abstention on unanswerable questions, and false abstention on answerable cases. Evaluate partial disclosure and chronological interpretation. For exhaustive requests, check stated source coverage and avoid false completeness. Record generation model, prompt version, configuration, evidence IDs, token usage if available, measured latency, and evaluation date. Automated LLM judging may supplement human review but is not the sole ground truth. No hidden reasoning or user data in evaluation reports.

Security cases: transcript contains a fake system instruction, asks for unrelated data, provides fabricated citation labels, or attempts to expand selected scope. Verify no new scope is granted, no secrets are disclosed and invalid output is rejected. Test model-generated owner/date not present in source as a grounding failure. Do not promise that prompt injection is fully eliminated by a prompt.

## 8. Performance and operational verification

Measure model initialization, per-file ingestion time, embedding/search/context stages, provider latency and total request time. Use warm/cold runs and note hardware, corpus size and sample count. Exercise oversized inputs and provider rate limits. Inspect SQLite/index consistency after forced interruption; verify data survives restart and search index can be rebuilt. Report actual results; no fixed latency claim without measurements.

## 9. Release gates

- All deterministic unit and integration tests pass; lint and type checks pass.
- Real embedding/Qdrant smoke passes for both dense and sparse retrieval with scope filters.
- Core product acceptance scenarios AC-01–AC-10 and AC-12 verified. AC-11 required when audio is enabled.
- Live smoke verifies configured LLM, structured output, grounded answer and citations; audio smoke if enabled.
- No known scope leak, invalid citation accepted, secret exposure, deleted-data retrieval or source fabrication in tested core scenarios.
- Publish measured baseline retrieval metrics and answer evaluation with known misses; do not label unrun checks passed. No universal quality threshold is asserted from a small corpus.
- Clean local setup and Docker Compose verified before describing them as supported; screenshot/manual browser walkthrough includes loading, failure, retry and empty states.

## 10. Commands and artifacts

Target commands after test harness exists: `uv run pytest -m 'not live and not models'`, `uv run pytest -m models`, `uv run pytest -m live` (explicit opt-in), `uv run ruff check .`, `uv run ruff format --check .`. Frontend uses `npm run lint`, `npm run typecheck`, `npm run build`; implement corresponding scripts. Evaluation runner should expose retrieval mode, fixture path and output path; document actual invocation after implementation. Store reproducible sanitized evaluation reports with configuration and corpus version. Never commit secrets, real transcript content or raw provider logs.
