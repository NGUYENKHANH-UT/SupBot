"""Compare the three production chunking presets on one fixed corpus.

This script keeps IMAGE_MODE=strip and runs the full offline-to-OpenAI path for
each chunking preset: fetch once, clean, diff/upload into the preset's vector
store, then measure Hit@3 on the same text_only golden questions.

Usage:
    python eval/run_chunking_eval.py --limit 5   # quick smoke test
    python eval/run_chunking_eval.py             # full comparison

The result is written to eval/results.json. Existing stores are reused and
only missing/changed files are uploaded, so rerunning the script is safe.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

# Make direct execution (`python eval/run_chunking_eval.py`) behave like
# module execution from the repository root.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from clients.openai_vs import OpenAIVectorStore
from config import load_settings
from stages import clean, diff, fetch, upload
from eval.run_retrieval_eval import load_text_rows

log = logging.getLogger("chunking_eval")

PRESETS = ("small", "auto", "large")
IMAGE_MODE = "strip"
RESULTS_PATH = Path("eval/results.json")


def make_settings(chunking: str):
    env = dict(os.environ)
    env.update({
        "CHUNKING": chunking,
        "IMAGE_MODE": IMAGE_MODE,
        # Evaluation should not upload a public production report.
        "GCS_BUCKET": "",
    })
    return load_settings(env, require_openai=True)


def evaluate_store(store, rows: list[dict]) -> tuple[int, int, int]:
    hits_at_1 = 0
    hits_at_3 = 0
    for row in rows:
        response = store.client.vector_stores.search(
            vector_store_id=store.store_id,
            query=row["question"],
            max_num_results=3,
        )
        urls = [
            (item.attributes or {}).get("article_url")
            for item in response.data
        ]
        expected_url = row["expected_url"]
        hit1 = bool(urls and urls[0] == expected_url)
        hit3 = expected_url in urls
        hits_at_1 += int(hit1)
        hits_at_3 += int(hit3)
        log.info("%s %s (rank=%s)",
                 "HIT" if hit3 else "MISS", row["id"],
                 1 if hit1 else (urls.index(expected_url) + 1 if hit3 else "-"))
    return hits_at_1, hits_at_3, len(rows)


def save_results(payload: dict) -> None:
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Compare chunking presets")
    parser.add_argument("--limit", type=int, default=None,
                        help="score only the first N text_only questions")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    rows = load_text_rows(args.limit)
    if not rows:
        print("No text_only rows found", file=sys.stderr)
        return 1

    # Fetch once so all three configurations evaluate the identical corpus.
    base_settings = make_settings("auto")
    articles = fetch.run(base_settings)
    results: list[dict] = []
    started_at = datetime.now(timezone.utc).isoformat()

    for chunking in PRESETS:
        settings = make_settings(chunking)
        log.info("=== Evaluating CHUNKING=%s (%s) ===",
                 chunking, settings.config_fingerprint())

        docs = clean.run(articles, settings)
        store = OpenAIVectorStore(settings)
        plan = diff.run(docs, store)
        upload_result = upload.run(plan, store, settings)
        if upload_result.failed:
            raise RuntimeError(
                f"Upload failed for {chunking}: {upload_result.failed}"
            )

        hits_at_1, hits_at_3, total = evaluate_store(store, rows)
        score_at_1 = hits_at_1 / total
        score_at_3 = hits_at_3 / total
        result = {
            "chunking": chunking,
            "image_mode": IMAGE_MODE,
            "config_fingerprint": settings.config_fingerprint(),
            "store_id": store.store_id,
            "store_name": store.store_name,
            "queries": total,
            "hits_at_1": hits_at_1,
            "hit_at_1": score_at_1,
            "hits_at_3": hits_at_3,
            "hit_at_3": score_at_3,
            "added": upload_result.added,
            "updated": upload_result.updated,
            "skipped": len(plan.skipped),
            "failed": len(upload_result.failed),
        }
        results.append(result)
        save_results({
            "kind": "chunking_comparison",
            "image_mode": IMAGE_MODE,
            "started_at": started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "selection_rule": "highest Hit@1, then Hit@3; auto wins ties",
            "winner": _winner(results),
            "results": results,
        })
        log.info("CHUNKING=%s Hit@1=%d/%d=%.3f Hit@3=%d/%d=%.3f",
                 chunking, hits_at_1, total, score_at_1,
                 hits_at_3, total, score_at_3)

    winner = _winner(results)
    print(f"Winner: {winner}")
    print(f"Results: {RESULTS_PATH}")
    return 0


def _winner(results: list[dict]) -> str | None:
    if not results:
        return None
    best_hit1 = max(item["hit_at_1"] for item in results)
    tied = [item for item in results if item["hit_at_1"] == best_hit1]
    best_hit3 = max(item["hit_at_3"] for item in tied)
    tied = [item["chunking"] for item in tied
            if item["hit_at_3"] == best_hit3]
    return "auto" if "auto" in tied else tied[0]


if __name__ == "__main__":
    raise SystemExit(main())
