# Retrieval evaluation — 2026-12-09

Fictional five-meeting demo corpus; directional evidence only, not a general benchmark.
No tuning was done on these cases.

## Configuration

- Corpus: `sample_data/` version `5f305d6cb3e4`, 10 chunks
- Cases: 21 (18 answerable, 3 unanswerable excluded from metrics)
- Dense: `BAAI/bge-small-en-v1.5`; sparse: `Qdrant/bm25` (BM25 with IDF)
- Chunks: target 320 / max 480 tokens, overlap 1 turn(s)
- Candidates: dense top 20, sparse top 20; RRF k=60; final K=8
- Query: the original question for both dense and sparse branches (no rewrite, no LLM)
- Hardware: Windows 11, AMD64, 8 logical CPUs, Python 3.12.10
- Demo ingestion + indexing (incl. model load): 3.5 s

## Aggregate (answerable cases)

| Mode | n | Hit@1 | Hit@3 | MRR | Turn Recall@K | All-evidence@K | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| dense | 18 | 0.50 | 0.78 | 0.66 | 0.93 | 0.89 | 13 | 18 |
| sparse | 18 | 0.67 | 0.83 | 0.78 | 1.00 | 1.00 | 3 | 3 |
| hybrid | 18 | 0.61 | 0.89 | 0.77 | 1.00 | 1.00 | 12 | 16 |

Latency is per query (query embedding + search + SQL recheck), warm models, all 21 cases per mode.

## By category

| Category | n | Mode | Hit@1 | MRR | Turn Recall@K | All-evidence@K |
|---|---|---|---|---|---|---|
| factual | 5 | dense | 0.40 | 0.67 | 1.00 | 1.00 |
| factual | 5 | sparse | 1.00 | 1.00 | 1.00 | 1.00 |
| factual | 5 | hybrid | 0.80 | 0.90 | 1.00 | 1.00 |
| paraphrase | 5 | dense | 0.40 | 0.54 | 0.80 | 0.80 |
| paraphrase | 5 | sparse | 0.40 | 0.56 | 1.00 | 1.00 |
| paraphrase | 5 | hybrid | 0.40 | 0.64 | 1.00 | 1.00 |
| exact_id | 4 | dense | 0.50 | 0.67 | 1.00 | 1.00 |
| exact_id | 4 | sparse | 0.50 | 0.69 | 1.00 | 1.00 |
| exact_id | 4 | hybrid | 0.50 | 0.69 | 1.00 | 1.00 |
| cross_meeting | 4 | dense | 0.75 | 0.81 | 0.92 | 0.75 |
| cross_meeting | 4 | sparse | 0.75 | 0.88 | 1.00 | 1.00 |
| cross_meeting | 4 | hybrid | 0.75 | 0.88 | 1.00 | 1.00 |

## Per case (rank of first chunk containing gold evidence; – = not in top K)

| Case | Gold turns | Dense | BM25 | Hybrid | Hybrid all-evidence |
|---|---|---|---|---|---|
| factual-01 | kickoff:6 | 2 | 1 | 1 | yes |
| factual-02 | kickoff:13 | 2 | 1 | 1 | yes |
| factual-03 | kickoff:14 | 1 | 1 | 1 | yes |
| factual-04 | kickoff:24, kickoff:25 | 3 | 1 | 2 | yes |
| factual-05 | review:19 | 1 | 1 | 1 | yes |
| paraphrase-01 | kickoff:9 | 5 | 1 | 1 | yes |
| paraphrase-02 | design:9 | 1 | 1 | 1 | yes |
| paraphrase-03 | standup:2 | 2 | 4 | 2 | yes |
| paraphrase-04 | review:12 | – | 3 | 5 | yes |
| paraphrase-05 | review:17 | 1 | 5 | 2 | yes |
| exact-id-01 | design:4 | 1 | 2 | 1 | yes |
| exact-id-02 | design:2 | 1 | 1 | 1 | yes |
| exact-id-03 | design:12 | 6 | 4 | 4 | yes |
| exact-id-04 | planning:8 | 2 | 1 | 2 | yes |
| chronology-01 | kickoff:6, standup:14, review:3 | 4 | 2 | 2 | yes |
| chronology-02 | design:14, planning:8, review:12 | 1 | 1 | 1 | yes |
| chronology-03 | kickoff:16, standup:2, review:1 | 1 | 1 | 1 | yes |
| chronology-04 | planning:20, standup:20, review:19 | 1 | 1 | 1 | yes |

## Findings (hand-written after the run)

- **Saturation.** The corpus has only 10 chunks and K=8 returns 80% of it, so Turn Recall@8 and
  All-evidence@8 are close to 1.00 for every mode and say little. Hit@1, Hit@3 and MRR are the
  discriminating metrics here.
- **Hybrid vs BM25.** Hybrid has the best Hit@3 (0.89) and ties BM25 on MRR (0.77 vs 0.78); BM25
  has the best Hit@1 (0.67 vs 0.61). The fixtures reuse the same vocabulary across meetings
  ("release", "PAY-201", "certificate"), which favours lexical matching. With 18 answerable cases,
  one case moves a metric by 0.056, so these differences are not significant.
- **Dense-only miss:** `paraphrase-04` ("pay with a credit card" vs "card payments will follow in
  January") is outside the dense top 8; BM25 ranks it 3 via "card", hybrid 5.
- **Where fusion helps:** `paraphrase-03` (BM25 4 → hybrid 2) and `paraphrase-05` (BM25 5 → hybrid 2).
  **Where it costs a rank:** `factual-04` and `exact-id-04` (BM25 1 → hybrid 2).
- **Exact IDs:** `exact-id-03` (PAY-201 estimate) ranks 4 in BM25 and hybrid because PAY-201 appears in
  four meetings; the ID matches but the "estimate" intent does not. An exact-ID boost is a candidate
  experiment; it was not tried.
- **Not covered:** conversational follow-ups (they need the LLM rewrite step) and answer/citation quality
  (needs a live model; no key was available). No settings were tuned on these cases.
