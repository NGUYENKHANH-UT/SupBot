"""Retrieval eval: Hit@3 on the text_only rows of the golden set.

Usage:
    python eval/run_retrieval_eval.py --limit 5            # try 3-5 articles first
    python eval/run_retrieval_eval.py                      # all 50 text_only rows

Hit@3 = the expected article URL appears among the top 3 results returned by the
vector store search. outside_scope rows have no expected article and are not scored.
Block 3 skeleton: delta_vs_baseline is added in Block 6.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from clients.openai_vs import OpenAIVectorStore
from config import load_settings

GOLDEN = Path("eval/golden_queries.jsonl")
TOP_K = 3


def load_text_rows(limit: int | None) -> list[dict]:
    rows = [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = [r for r in rows if r["group"] == "text_only"]
    return rows[:limit] if limit else rows


def hit_at_k(client, store_id: str, question: str, expected_url: str, k: int = TOP_K) -> bool:
    response = client.vector_stores.search(
        vector_store_id=store_id, query=question, max_num_results=k
    )
    urls = [(item.attributes or {}).get("article_url") for item in response.data]
    return expected_url in urls


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Hit@3 on text_only golden rows")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    settings = load_settings(require_openai=True)
    store = OpenAIVectorStore(settings)
    rows = load_text_rows(args.limit)
    if not rows:
        print("No text_only rows found", file=sys.stderr)
        return 1

    hits = 0
    for row in rows:
        ok = hit_at_k(store.client, store.store_id, row["question"], row["expected_url"])
        hits += ok
        print(f"{'HIT ' if ok else 'MISS'} {row['id']}")

    score = hits / len(rows)
    print(f"Hit@{TOP_K} = {hits}/{len(rows)} = {score:.3f} on store {store.store_name}")
    out = Path(f"eval/retrieval_{settings.config_fingerprint()}.json")
    out.write_text(json.dumps({
        "store_name": store.store_name,
        "top_k": TOP_K,
        "n": len(rows),
        "hit_at_k": score,
    }, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())