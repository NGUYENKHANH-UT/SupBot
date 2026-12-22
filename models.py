from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True)
class Article:
    slug: str
    title: str
    html_url: str
    updated_at: str          # ISO string from Zendesk
    body_html: str


@dataclass(frozen=True)
class CleanedDoc:
    slug: str
    markdown: str
    content_hash: str        # sha256(markdown + config_fingerprint)
    updated_at: str
    article_url: str


@dataclass(frozen=True)
class RemoteFile:
    file_id: str
    slug: str
    content_hash: str
    updated_at: str


@dataclass
class RunSummary:
    trigger: str
    config_fingerprint: str
    started_at: datetime
    added: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    finished_at: datetime | None = None
    status: Literal["ok", "partial", "failed"] = "ok"

    def to_dict(self) -> dict[str, object]:
        return {
            "trigger": self.trigger,
            "config_fingerprint": self.config_fingerprint,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "added": self.added,
            "updated": self.updated,
            "skipped": self.skipped,
            "failed": self.failed,
            "status": self.status,
        }