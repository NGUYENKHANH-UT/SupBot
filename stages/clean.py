from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from urllib.parse import urljoin

import tiktoken
from bs4 import BeautifulSoup
from markdownify import markdownify as to_markdown

from models import Article, CleanedDoc

log = logging.getLogger(__name__)

CLEAN_DIR = Path("data/clean")
STATS_PATH = Path("data/stats.json")
VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com")
ICON_MAX_PX = 32
FILENAME_ALT = re.compile(r"\.(png|jpe?g|gif|webp|svg)$", re.IGNORECASE)


def caption_image(url: str) -> str | None:
    """Block 6: VLM caption with a local cache. Stub: no caption yet."""
    return None


def _rewrite_callouts(soup: BeautifulSoup) -> None:
    """Turn NOTE/TIP/IMPORTANT boxes (one-column tables) into blockquotes."""
    for figure in soup.find_all("figure"):
        cells = figure.find_all("td")
        if len(cells) != 2:
            continue
        label = cells[0].get_text(strip=True)
        if not label.isupper():
            continue
        quote = soup.new_tag("blockquote")
        quote.string = f"{label.title()}: {cells[1].get_text(' ', strip=True)}"
        figure.replace_with(quote)


def _remove_empty_anchors(soup: BeautifulSoup) -> None:
    for anchor in soup.find_all("a"):
        if not anchor.get("href") and not anchor.get_text(strip=True):
            anchor.decompose()


def _is_icon(img) -> bool:
    for attr in ("width", "height"):
        value = img.get(attr, "")
        if value.isdigit() and int(value) < ICON_MAX_PX:
            return True
    return False


def _is_meaningful_alt(alt: str) -> bool:
    return len(alt) >= 3 and not FILENAME_ALT.search(alt)


def _rewrite_iframes(soup: BeautifulSoup, article: Article) -> None:
    for iframe in soup.find_all("iframe"):
        src = iframe.get("src", "")
        if any(host in src for host in VIDEO_HOSTS):
            link = soup.new_tag("a", href=src)
            link.string = f"Video: {article.title}"
            iframe.replace_with(link)
        else:
            iframe.decompose()


def _rewrite_images(soup: BeautifulSoup, image_mode: str) -> None:
    for img in soup.find_all("img"):
        src = img.get("src", "")
        if not src or src.startswith("data:") or "mceclip" in src.lower() or _is_icon(img):
            img.decompose()
            continue

        alt = (img.get("alt") or "").strip()
        if image_mode == "vlm_caption":
            alt = caption_image(src) or alt

        if _is_meaningful_alt(alt):
            img.replace_with(f"[Image: {alt}]")
        else:
            img.decompose()


def _absolutise_links(soup: BeautifulSoup, base_url: str) -> None:
    for anchor in soup.find_all("a", href=True):
        anchor["href"] = urljoin(base_url, anchor["href"])


def _with_frontmatter(article: Article, body: str) -> str:
    title = article.title.replace('"', "'")
    return (
        "---\n"
        f'title: "{title}"\n'
        f"Article URL: {article.html_url}\n"
        f"updated_at: {article.updated_at}\n"
        f"slug: {article.slug}\n"
        "---\n\n"
        f"{body}\n"
    )


def clean_article(article: Article, fingerprint: str, image_mode: str) -> CleanedDoc:
    soup = BeautifulSoup(article.body_html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header"]):
        tag.decompose()

    _rewrite_callouts(soup)
    _remove_empty_anchors(soup)
    _rewrite_iframes(soup, article)
    _rewrite_images(soup, image_mode)
    _absolutise_links(soup, article.html_url)

    body = to_markdown(str(soup), heading_style="ATX").strip()
    body = re.sub(r"\n{3,}", "\n\n", body)

    # Hash the body plus fingerprint only, so an updated_at change alone is not a content change
    content_hash = hashlib.sha256(
        f"{body}\n{fingerprint}".encode("utf-8")
    ).hexdigest()

    return CleanedDoc(
        slug=article.slug,
        markdown=_with_frontmatter(article, body),
        content_hash=content_hash,
        updated_at=article.updated_at,
        article_url=article.html_url,
    )


def _write_stats(docs: list[CleanedDoc]) -> None:
    encoding = tiktoken.get_encoding("cl100k_base")
    counts = {doc.slug: len(encoding.encode(doc.markdown)) for doc in docs}
    values = sorted(counts.values())
    stats = {
        "count": len(values),
        "median_tokens": values[len(values) // 2] if values else 0,
        "over_800": sum(v > 800 for v in values),
        "over_1200": sum(v > 1200 for v in values),
        "per_article": counts,
    }
    STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATS_PATH.write_text(json.dumps(stats, indent=2), encoding="utf-8")


def run(articles: list[Article], settings) -> list[CleanedDoc]:
    fingerprint = settings.config_fingerprint()
    docs = [clean_article(a, fingerprint, settings.image_mode) for a in articles]

    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    for doc in docs:
        (CLEAN_DIR / f"{doc.slug}.md").write_text(doc.markdown, encoding="utf-8")

    _write_stats(docs)
    log.info("Cleaned %d articles", len(docs))
    return docs