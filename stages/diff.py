"""Compare local CleanedDocs with the vector store and decide what to change.

content_hash already includes the config fingerprint (see clean.py), so a config change
produces a different hash for every article. Under the one-store-per-fingerprint design
that means a new, empty store: every article is 'added' there, and the old store is untouched.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass

from models import CleanedDoc, RemoteFile

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Plan:
    added: tuple[CleanedDoc, ...]
    updated: tuple[tuple[CleanedDoc, RemoteFile], ...]   # (new doc, old remote file)
    skipped: tuple[CleanedDoc, ...]
    orphans: tuple[RemoteFile, ...]                      # in the store, no local article


def build_plan(docs: Iterable[CleanedDoc], remote: dict[str, RemoteFile]) -> Plan:
    local: dict[str, CleanedDoc] = {}
    for doc in docs:
        if doc.slug in local:
            raise ValueError(f"Duplicate local slug: {doc.slug}")
        local[doc.slug] = doc

    added: list[CleanedDoc] = []
    updated: list[tuple[CleanedDoc, RemoteFile]] = []
    skipped: list[CleanedDoc] = []
    for slug, doc in local.items():
        old = remote.get(slug)
        if old is None:
            added.append(doc)
        elif old.content_hash != doc.content_hash:
            updated.append((doc, old))
        else:
            # updated_at is deliberately ignored: only the content hash decides
            skipped.append(doc)

    orphans = tuple(rf for slug, rf in remote.items() if slug not in local)
    return Plan(tuple(added), tuple(updated), tuple(skipped), orphans)


def run(docs: Iterable[CleanedDoc], store) -> Plan:
    """List the remote store once, then build the plan."""
    remote = store.list_remote()
    plan = build_plan(docs, remote)
    log.info(
        "Diff: added=%d updated=%d skipped=%d orphans=%d",
        len(plan.added), len(plan.updated), len(plan.skipped), len(plan.orphans),
    )
    return plan