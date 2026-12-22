from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from models import Article, CleanedDoc, RemoteFile


class SourceClient(Protocol):
    def list_articles(self) -> Iterable[Article]: ...


class VectorStoreClient(Protocol):
    def list_remote(self) -> dict[str, RemoteFile]: ...
    def upload(self, doc: CleanedDoc) -> str: ...
    def delete(self, file_id: str) -> None: ...