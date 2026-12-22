from __future__ import annotations

import logging
import re
import time
import unicodedata
from collections.abc import Iterator

import requests

from models import Article

log = logging.getLogger(__name__)

RETRY_STATUSES = {429, 500, 502, 503, 504}


def make_slug(article_id: int, title: str) -> str:
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9]+", "-", ascii_title.lower()).strip("-")[:60].strip("-")
    return f"{article_id}-{words}" if words else str(article_id)


class ZendeskClient:
    """Reads published Help Center articles. Implements SourceClient."""

    def __init__(
        self,
        base_url: str,
        *,
        session: requests.Session | None = None,
        timeout: float = 20.0,
        max_retries: int = 4,
        backoff: float = 1.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.session = session or requests.Session()
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff

    def _get_json(self, url: str, params: dict | None = None) -> dict:
        for attempt in range(self.max_retries + 1):
            is_last = attempt == self.max_retries
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                if is_last:
                    raise
                self._wait(attempt, None, reason=f"request error: {exc}")
                continue

            if resp.status_code in RETRY_STATUSES and not is_last:
                self._wait(attempt, resp.headers.get("Retry-After"),
                           reason=f"HTTP {resp.status_code}")
                continue

            resp.raise_for_status()
            return resp.json()
        raise RuntimeError("unreachable")

    def _wait(self, attempt: int, retry_after: str | None, reason: str) -> None:
        if retry_after and retry_after.isdigit():
            delay = float(retry_after)
        else:
            delay = self.backoff * (2 ** attempt)
        log.warning("%s, retrying in %.1fs", reason, delay)
        time.sleep(delay)

    def list_articles(self) -> Iterator[Article]:
        url: str | None = f"{self.base_url}/api/v2/help_center/en-us/articles.json"
        params: dict | None = {"per_page": 100}
        while url:
            page = self._get_json(url, params)
            params = None  # next_page already carries its own query string
            for raw in page.get("articles", []):
                if raw.get("draft"):
                    continue
                yield Article(
                    slug=make_slug(raw["id"], raw["title"]),
                    title=raw["title"],
                    html_url=raw["html_url"],
                    updated_at=raw["updated_at"],
                    body_html=raw.get("body") or "",
                )
            url = page.get("next_page")
            