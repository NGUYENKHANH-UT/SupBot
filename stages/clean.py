from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

import tiktoken
from bs4 import BeautifulSoup, NavigableString
from markdownify import markdownify as to_markdown

from models import Article, CleanedDoc

log = logging.getLogger(__name__)

CLEAN_DIR = Path("data/clean")
STATS_PATH = Path("data/stats.json")
VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com")
ICON_MAX_PX = 32
FILENAME_ALT = re.compile(r"\.(png|jpe?g|gif|webp|svg)$", re.IGNORECASE)
REF_PARAM = re.compile(r"[?&]ref=[^&#]*")
MARKETING_HOSTS = {"optisigns.com", "www.optisigns.com"}
EMPHASIS_TAGS = ("strong", "b", "em", "i")
PUNCT_AFTER = (",", ".", ";", ":", "!", "?", ")")


def caption_image(url: str) -> str | None:
    """Block 6: VLM caption with a local cache. Stub: no caption yet."""
    return None


# --- Site chrome and navigation ---------------------------------------------

def _remove_related_articles(soup: BeautifulSoup) -> None:
    """Drop the 'Related Articles' section; its links point to other articles."""
    for heading in soup.find_all(["h2", "h3"]):
        if heading.get_text(strip=True).lower() == "related articles":
            for sibling in list(heading.find_next_siblings()):
                if sibling.name in ("h2", "h3"):
                    break
                sibling.decompose()
            heading.decompose()


def _is_same_page_anchor(href: str, article_url: str) -> bool:
    """True for '#x' links and for absolute links to a fragment on this article."""
    if href.startswith("#"):
        return True
    target = urlparse(href)
    own = urlparse(article_url)
    return bool(target.fragment) and target.path == own.path


def _is_toc_item(li, article_url: str) -> bool:
    """A TOC item is a list item whose entire text is one same-page link."""
    link = li.find("a", href=True)
    return (
        link is not None
        and _is_same_page_anchor(link["href"], article_url)
        and li.get_text(strip=True) == link.get_text(strip=True)
    )


def _remove_in_page_toc(soup: BeautifulSoup, article_url: str) -> None:
    """Drop lists where every item is only a link to this article's own anchors."""
    for lst in soup.find_all(["ul", "ol"]):
        items = lst.find_all("li", recursive=False)
        if items and all(_is_toc_item(li, article_url) for li in items):
            lst.decompose()


def _unwrap_same_page_links(soup: BeautifulSoup, article_url: str) -> None:
    """Keep the link text, drop the link to an anchor on this article."""
    for anchor in soup.find_all("a", href=True):
        if _is_same_page_anchor(anchor["href"], article_url):
            anchor.unwrap()


def _unwrap_marketing_links(soup: BeautifulSoup) -> None:
    """Keep the text of marketing links (pricing, blog); drop the link itself."""
    for anchor in soup.find_all("a", href=True):
        if urlparse(anchor["href"]).netloc.lower() in MARKETING_HOSTS:
            anchor.unwrap()


def _remove_rules(soup: BeautifulSoup) -> None:
    for hr in soup.find_all("hr"):
        hr.decompose()


def _remove_empty_anchors(soup: BeautifulSoup) -> None:
    """Drop links with no visible text left, e.g. attachment links whose video was removed."""
    for anchor in soup.find_all("a"):
        if not anchor.get_text(strip=True):
            anchor.decompose()


# --- Callouts, images, iframes, links ---------------------------------------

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
    """Keep a placeholder for every content image; drop only tracking pixels and icons."""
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
            # Filename-like or empty alt: keep a bare placeholder so the reader knows an image was here
            img.replace_with("[Image]")


def _absolutise_links(soup: BeautifulSoup, base_url: str) -> None:
    for anchor in soup.find_all("a", href=True):
        href = urljoin(base_url, anchor["href"])
        anchor["href"] = REF_PARAM.sub("", href)


def _tighten_emphasis(soup: BeautifulSoup) -> None:
    """Keep whitespace outside emphasis tags so markdown markers hug the text.

    '<strong> Plan </strong>.' becomes ' **Plan**.' instead of '** Plan **.'
    """
    for tag in soup.find_all(EMPHASIS_TAGS):
        if not tag.get_text(strip=True) or not tag.contents:
            continue

        first = tag.contents[0]
        if isinstance(first, NavigableString) and str(first) != str(first).lstrip():
            first.replace_with(str(first).lstrip())
            prev = tag.previous_sibling
            if prev is not None and not (
                isinstance(prev, NavigableString) and str(prev).endswith((" ", "\n"))
            ):
                tag.insert_before(" ")

        last = tag.contents[-1]
        if isinstance(last, NavigableString) and str(last) != str(last).rstrip():
            last.replace_with(str(last).rstrip())
            nxt = tag.next_sibling
            if nxt is not None and not (
                isinstance(nxt, NavigableString) and str(nxt).startswith(PUNCT_AFTER)
            ):
                tag.insert_after(" ")


# --- Assembly ----------------------------------------------------------------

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

    # Order matters: remove whole sections before touching individual links
    _remove_related_articles(soup)
    _remove_in_page_toc(soup, article.html_url)
    _remove_rules(soup)
    _unwrap_same_page_links(soup, article.html_url)
    _unwrap_marketing_links(soup)
    _rewrite_callouts(soup)
    _rewrite_iframes(soup, article)
    _rewrite_images(soup, image_mode)
    # After iframes and images, so links left empty by their removal are caught here
    _remove_empty_anchors(soup)
    _tighten_emphasis(soup)
    _absolutise_links(soup, article.html_url)

    body = to_markdown(str(soup), heading_style="ATX", escape_underscores=False).strip()
    body = re.sub(r"\n{3,}", "\n\n", body)

    # Hash body plus fingerprint only, so an updated_at change alone is not a content change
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