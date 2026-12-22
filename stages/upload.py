"""Apply a diff Plan to the vector store.

Order for updated articles: delete the old file first, then upload the new one.
Uploading first would leave two versions of an article in the store for a moment.
A failure on one article is logged and counted; the rest still run.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from stages.diff import Plan

log = logging.getLogger(__name__)

CHARS_PER_TOKEN = 4  # rough estimate only; the real chunk count is not returned by the API


@dataclass
class UploadResult:
    added: int = 0
    updated: int = 0
    orphans_removed: int = 0
    estimated_chunks: int = 0
    failed: list[str] = field(default_factory=list)


def estimate_chunks(markdown: str, chunk_size: int) -> int:
    approx_tokens = max(1, len(markdown) // CHARS_PER_TOKEN)
    return max(1, -(-approx_tokens // chunk_size))  # ceiling division


def _try(result: UploadResult, slug: str, action) -> bool:
    try:
        action()
        return True
    except Exception:
        log.exception("Failed on %s", slug)
        result.failed.append(slug)
        return False


def run(plan: Plan, store, settings) -> UploadResult:
    result = UploadResult()
    chunk_size = settings.chunk_size

    for doc in plan.added:
        if _try(result, doc.slug, lambda: store.upload(doc)):
            result.added += 1
            result.estimated_chunks += estimate_chunks(doc.markdown, chunk_size)

    for doc, old in plan.updated:
        def replace(doc=doc, old=old):
            store.delete(old.file_id)
            store.upload(doc)
        if _try(result, doc.slug, replace):
            result.updated += 1
            result.estimated_chunks += estimate_chunks(doc.markdown, chunk_size)

    for orphan in plan.orphans:
        if _try(result, orphan.slug, lambda: store.delete(orphan.file_id)):
            result.orphans_removed += 1
            log.info("Removed orphan %s (%s)", orphan.slug, orphan.file_id)

    log.info(
        "Upload: added=%d updated=%d orphans_removed=%d failed=%d estimated_chunks=%d (estimate)",
        result.added, result.updated, result.orphans_removed,
        len(result.failed), result.estimated_chunks,
    )
    return result