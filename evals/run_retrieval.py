"""Retrieval evaluation: dense vs BM25 vs hybrid RRF on the fictional demo corpus.

Run from backend/ (uses the backend environment and real FastEmbed models, no LLM):

    uv run python ../evals/run_retrieval.py --out ../evals/results/retrieval-<date>.md

Gold evidence is annotated as "<demo_key>:<ordinal>" against original transcript turns,
independent of chunking. Unanswerable cases are excluded from recall and MRR.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.settings import Settings  # noqa: E402
from app.models.tables import ChunkTurnSpan, TranscriptTurn  # noqa: E402

MODES = ("dense", "sparse", "hybrid")
CATEGORY_ORDER = ("factual", "paraphrase", "exact_id", "cross_meeting")


@dataclass(frozen=True)
class CaseMetrics:
    first_rank: int | None
    reciprocal_rank: float
    turn_recall: float
    all_evidence: bool
    hit_at_1: bool
    hit_at_3: bool


def case_metrics(ranked: list[set[str]], gold: set[str], k: int) -> CaseMetrics:
    """Score one ranked list of chunks, each given as the set of turn keys it spans."""
    top = ranked[:k]
    first = next((i for i, turns in enumerate(top, start=1) if turns & gold), None)
    found = set().union(*top) & gold if top else set()
    return CaseMetrics(
        first_rank=first,
        reciprocal_rank=1 / first if first else 0.0,
        turn_recall=len(found) / len(gold),
        all_evidence=found == gold,
        hit_at_1=first == 1,
        hit_at_3=first is not None and first <= 3,
    )


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _summary(rows: list[CaseMetrics]) -> dict[str, float]:
    return {
        "n": len(rows),
        "hit1": _mean([r.hit_at_1 for r in rows]),
        "hit3": _mean([r.hit_at_3 for r in rows]),
        "mrr": _mean([r.reciprocal_rank for r in rows]),
        "recall": _mean([r.turn_recall for r in rows]),
        "all": _mean([r.all_evidence for r in rows]),
    }


def _corpus_version(sample_dir: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(sample_dir.glob("*")):
        if path.is_file():
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def evaluate(cases_path: Path, model_cache: Path) -> str:
    from app.core.container import build_container
    from app.services.meetings import MeetingService
    from app.services.retrieval import RetrievalService

    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="meetiq-eval-") as tmp:
        settings = Settings(
            _env_file=None,
            data_dir=Path(tmp),
            llm_api_key=None,
            embedding_cache_dir=model_cache,
        )
        started = time.perf_counter()
        container = build_container(settings)
        try:
            outcomes = MeetingService(container).load_demo()
            ingest_s = time.perf_counter() - started
            failed = [o.demo_key for o in outcomes if o.outcome == "failed"]
            if failed:
                raise SystemExit(f"demo ingestion failed for {failed}")
            key_of = {o.meeting_id: o.demo_key for o in outcomes}
            meeting_ids = list(key_of)

            chunk_turns: dict[str, set[str]] = defaultdict(set)
            with container.session_factory() as session:
                rows = session.execute(
                    select(
                        ChunkTurnSpan.chunk_id, TranscriptTurn.meeting_id, TranscriptTurn.ordinal
                    ).join(TranscriptTurn, TranscriptTurn.id == ChunkTurnSpan.turn_id)
                ).all()
            for chunk_id, meeting_id, ordinal in rows:
                chunk_turns[chunk_id].add(f"{key_of[meeting_id]}:{ordinal}")

            retrieval = RetrievalService(container)
            k = settings.final_top_k
            results: dict[str, dict[str, CaseMetrics]] = defaultdict(dict)
            latency: dict[str, list[float]] = defaultdict(list)
            for mode in MODES:
                for case in cases:
                    t0 = time.perf_counter()
                    chunks = retrieval.retrieve(
                        case["question"], case["question"], meeting_ids, mode
                    )
                    latency[mode].append((time.perf_counter() - t0) * 1000)
                    if not case["answerable"]:
                        continue
                    ranked = [chunk_turns[c.chunk_id] for c in chunks]
                    results[mode][case["case_id"]] = case_metrics(
                        ranked, set(case["gold_turn_keys"]), k
                    )
        finally:
            container.close()

    return _report(cases, results, latency, settings, len(chunk_turns), ingest_s)


def _report(cases, results, latency, settings: Settings, chunk_count: int, ingest_s: float) -> str:
    answerable = [c for c in cases if c["answerable"]]
    by_cat: dict[str, list[str]] = defaultdict(list)
    for case in answerable:
        by_cat[case["category"]].append(case["case_id"])

    def pct(x: float) -> str:
        return f"{x:.2f}"

    lines = [
        f"# Retrieval evaluation — {datetime.now(UTC):%Y-%m-%d}",
        "",
        "Fictional five-meeting demo corpus; directional evidence only, not a general benchmark.",
        "No tuning was done on these cases.",
        "",
        "## Configuration",
        "",
        f"- Corpus: `sample_data/` version `{_corpus_version(settings.sample_data_dir)}`, "
        f"{chunk_count} chunks",
        f"- Cases: {len(cases)} ({len(answerable)} answerable, "
        f"{len(cases) - len(answerable)} unanswerable excluded from metrics)",
        f"- Dense: `{settings.embedding_model}`; sparse: `{settings.sparse_model}` (BM25 with IDF)",
        f"- Chunks: target {settings.chunk_target_tokens} / max {settings.chunk_max_tokens} "
        f"tokens, overlap {settings.chunk_overlap_turns} turn(s)",
        f"- Candidates: dense top {settings.dense_top_k}, sparse top {settings.sparse_top_k}; "
        f"RRF k={settings.rrf_k}; final K={settings.final_top_k}",
        "- Query: the original question for both dense and sparse branches (no rewrite, no LLM)",
        f"- Hardware: {platform.system()} {platform.release()}, {platform.machine()}, "
        f"{os.cpu_count()} logical CPUs, Python {platform.python_version()}",
        f"- Demo ingestion + indexing (incl. model load): {ingest_s:.1f} s",
        "",
        "## Aggregate (answerable cases)",
        "",
        "| Mode | n | Hit@1 | Hit@3 | MRR | Turn Recall@K | All-evidence@K | p50 ms | p95 ms |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for mode in MODES:
        s = _summary(list(results[mode].values()))
        lat = sorted(latency[mode])
        p95 = lat[min(len(lat) - 1, int(round(0.95 * (len(lat) - 1))))]
        lines.append(
            f"| {mode} | {s['n']} | {pct(s['hit1'])} | {pct(s['hit3'])} | {pct(s['mrr'])} | "
            f"{pct(s['recall'])} | {pct(s['all'])} | {statistics.median(lat):.0f} | {p95:.0f} |"
        )
    lines += [
        "",
        "Latency is per query (query embedding + search + SQL recheck), warm models, "
        "all 21 cases per mode.",
        "",
        "## By category",
        "",
        "| Category | n | Mode | Hit@1 | MRR | Turn Recall@K | All-evidence@K |",
        "|---|---|---|---|---|---|---|",
    ]
    for cat in CATEGORY_ORDER:
        ids = by_cat.get(cat, [])
        for mode in MODES:
            s = _summary([results[mode][i] for i in ids])
            lines.append(
                f"| {cat} | {s['n']} | {mode} | {pct(s['hit1'])} | {pct(s['mrr'])} | "
                f"{pct(s['recall'])} | {pct(s['all'])} |"
            )
    lines += [
        "",
        "## Per case (rank of first chunk containing gold evidence; – = not in top K)",
        "",
        "| Case | Gold turns | Dense | BM25 | Hybrid | Hybrid all-evidence |",
        "|---|---|---|---|---|---|",
    ]
    for case in answerable:
        cid = case["case_id"]
        ranks = [results[m][cid].first_rank for m in MODES]
        lines.append(
            f"| {cid} | {', '.join(case['gold_turn_keys'])} | "
            + " | ".join(str(r) if r else "–" for r in ranks)
            + f" | {'yes' if results['hybrid'][cid].all_evidence else 'no'} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", type=Path, default=REPO / "evals" / "retrieval_cases.json")
    parser.add_argument("--out", type=Path, help="write the Markdown report here")
    parser.add_argument(
        "--model-cache",
        type=Path,
        default=Path(os.environ.get("EMBEDDING_CACHE_DIR", REPO / "data" / "models")),
        help="FastEmbed model cache (downloaded on first use)",
    )
    args = parser.parse_args()
    report = evaluate(args.cases, args.model_cache.resolve())
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8", newline="\n")
    print(report)


if __name__ == "__main__":
    main()
