"""Thin wrapper around the OpenAI Files and Vector Store APIs.

One vector store per config fingerprint (store name = optibot-<fingerprint>).
Changing CHUNKING or IMAGE_MODE creates a new store and leaves the old one alone,
which is what the Block 6 comparison needs.

Verified against the OpenAI API reference:
- vector_stores.files.create(vector_store_id, file_id, chunking_strategy, attributes)
- chunking_strategy = {"type": "static", "static": {"max_chunk_size_tokens", "chunk_overlap_tokens"}}
- vector_stores.files.list() returns each file with its attributes
- vector_stores.files.update(file_id, vector_store_id, attributes) exists (not used here)
Not verified yet: the exact attribute limits (number of keys, value length).
"""
from __future__ import annotations

import io
import logging
import time

from openai import NotFoundError, OpenAI

from config import Settings
from models import CleanedDoc, RemoteFile

log = logging.getLogger(__name__)

STORE_PREFIX = "optibot"
POLL_SECONDS = 2.0
POLL_TIMEOUT_SECONDS = 300.0


class IndexingError(RuntimeError):
    """A file was attached but did not reach the completed state."""


class OpenAIVectorStore:
    def __init__(
        self,
        settings: Settings,
        client: OpenAI | None = None,
        poll_seconds: float = POLL_SECONDS,
    ) -> None:
        self.client = client or OpenAI(api_key=settings.openai_api_key, timeout=60, max_retries=2)
        self.poll_seconds = poll_seconds
        self.chunking = {
            "type": "static",
            "static": {
                "max_chunk_size_tokens": settings.chunk_size,
                "chunk_overlap_tokens": settings.chunk_overlap,
            },
        }
        self.store_name = f"{STORE_PREFIX}-{settings.config_fingerprint()}"
        self.store_id = self._get_or_create_store()
        log.info("Using vector store %s (%s)", self.store_id, self.store_name)

    def _get_or_create_store(self) -> str:
        for store in self.client.vector_stores.list(limit=100):
            if store.name == self.store_name:
                return store.id
        return self.client.vector_stores.create(name=self.store_name).id

    def list_remote(self) -> dict[str, RemoteFile]:
        """Return the store's files keyed by slug. Called once per run."""
        remote: dict[str, RemoteFile] = {}
        for item in self.client.vector_stores.files.list(
            vector_store_id=self.store_id, limit=100
        ):
            attrs = item.attributes or {}
            slug = attrs.get("slug")
            if not slug:
                log.warning("Vector store file %s has no slug attribute; ignored", item.id)
                continue
            if slug in remote:
                raise IndexingError(f"Duplicate slug in vector store: {slug}")
            remote[slug] = RemoteFile(
                file_id=item.id,
                slug=slug,
                content_hash=attrs.get("content_hash", ""),
                updated_at=attrs.get("updated_at", ""),
            )
        return remote

    def upload(self, doc: CleanedDoc) -> str:
        """Upload the Markdown, attach it with chunking and attributes, wait until indexed."""
        uploaded = self.client.files.create(
            file=(f"{doc.slug}.md", io.BytesIO(doc.markdown.encode("utf-8")), "text/markdown"),
            purpose="assistants",
        )
        try:
            self.client.vector_stores.files.create(
                vector_store_id=self.store_id,
                file_id=uploaded.id,
                chunking_strategy=self.chunking,
                attributes={
                    "slug": doc.slug,
                    "content_hash": doc.content_hash,
                    "updated_at": doc.updated_at,
                    "article_url": doc.article_url,
                },
            )
            self._wait_completed(uploaded.id)
        except Exception:
            # Do not leave an attached-but-broken or unattached file behind
            self.delete(uploaded.id)
            raise
        return uploaded.id

    def delete(self, file_id: str) -> None:
        """Detach the file from the store, then delete the file itself."""
        try:
            self.client.vector_stores.files.delete(
                file_id=file_id, vector_store_id=self.store_id
            )
        except NotFoundError:
            pass
        try:
            self.client.files.delete(file_id=file_id)
        except NotFoundError:
            pass

    def _wait_completed(self, file_id: str) -> None:
        deadline = time.monotonic() + POLL_TIMEOUT_SECONDS
        while True:
            item = self.client.vector_stores.files.retrieve(
                file_id=file_id, vector_store_id=self.store_id
            )
            if item.status == "completed":
                return
            if item.status in ("failed", "cancelled"):
                raise IndexingError(f"{file_id} indexing {item.status}: {item.last_error}")
            if time.monotonic() > deadline:
                raise IndexingError(f"{file_id} still {item.status} after {POLL_TIMEOUT_SECONDS}s")
            time.sleep(self.poll_seconds)