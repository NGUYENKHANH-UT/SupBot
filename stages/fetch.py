from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path

from bs4 import BeautifulSoup

from clients.zendesk import ZendeskClient
from contracts import SourceClient
from models import Article

log = logging.getLogger(__name__)

RAW_DIR = Path("data/raw")
MIN_ARTICLES = 30   # fail the run if fewer usable articles exist
MAX_ARTICLES = 50   # stop collecting here; also stops pagination early


def _has_text(html: str) -> bool:
    return bool(BeautifulSoup(html, "html.parser").get_text(strip=True))


def _save_raw(article: Article) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"{article.slug}.json"
    path.write_text(
        json.dumps(asdict(article), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def run(settings, client: SourceClient | None = None) -> list[Article]:
    client = client or ZendeskClient(settings.zendesk_base_url)

    seen: set[str] = set()
    articles: list[Article] = []
    for article in client.list_articles():
        if article.slug in seen or not _has_text(article.body_html):
            continue
        seen.add(article.slug)
        articles.append(article)
        _save_raw(article)
        if len(articles) >= MAX_ARTICLES:
            break

    if len(articles) < MIN_ARTICLES:
        raise RuntimeError(
            f"Only {len(articles)} usable articles; expected at least {MIN_ARTICLES}"
        )
    log.info("Fetched %d usable articles", len(articles))
    return articles