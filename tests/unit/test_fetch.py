import pytest
import requests

from clients.zendesk import ZendeskClient, make_slug
from models import Article
from stages import fetch


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[str] = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(url)
        return self.responses.pop(0)


class ListClient:
    """Fake SourceClient that returns prepared articles."""

    def __init__(self, articles):
        self._articles = articles

    def list_articles(self):
        return iter(self._articles)


def raw_article(article_id, title="T", body="<p>text</p>", draft=False):
    return {
        "id": article_id,
        "title": title,
        "html_url": f"https://x/{article_id}",
        "updated_at": "2026-01-01T00:00:00Z",
        "body": body,
        "draft": draft,
    }


def make_article(i, body="<p>text</p>"):
    return Article(
        slug=f"{i}-t",
        title="T",
        html_url=f"https://x/{i}",
        updated_at="2026-01-01T00:00:00Z",
        body_html=body,
    )


# --- ZendeskClient ---

def test_follows_next_page_until_done():
    session = FakeSession([
        FakeResponse(payload={"articles": [raw_article(1)],
                              "next_page": "https://x/p2"}),
        FakeResponse(payload={"articles": [raw_article(2)], "next_page": None}),
    ])
    client = ZendeskClient("https://x", session=session, backoff=0)

    slugs = [a.slug for a in client.list_articles()]

    assert slugs == ["1-t", "2-t"]
    assert session.calls[1] == "https://x/p2"


def test_retries_on_429_then_succeeds():
    session = FakeSession([
        FakeResponse(status_code=429),
        FakeResponse(payload={"articles": [raw_article(1)], "next_page": None}),
    ])
    client = ZendeskClient("https://x", session=session, backoff=0)

    assert len(list(client.list_articles())) == 1
    assert len(session.calls) == 2


def test_skips_drafts():
    session = FakeSession([
        FakeResponse(payload={
            "articles": [raw_article(1), raw_article(2, draft=True)],
            "next_page": None,
        }),
    ])
    client = ZendeskClient("https://x", session=session, backoff=0)

    assert [a.slug for a in client.list_articles()] == ["1-t"]


def test_slug_is_ascii_and_stable():
    assert make_slug(7, "Add a YouTube video!") == "7-add-a-youtube-video"


# --- fetch.run ---

def test_run_caps_at_50_articles(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "RAW_DIR", tmp_path)
    items = [make_article(i) for i in range(60)]

    result = fetch.run(None, client=ListClient(items))

    assert len(result) == 50
    assert len(list(tmp_path.glob("*.json"))) == 50


def test_run_rejects_fewer_than_30_articles(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "RAW_DIR", tmp_path)
    items = [make_article(i) for i in range(5)]

    with pytest.raises(RuntimeError, match="expected at least 30"):
        fetch.run(None, client=ListClient(items))


def test_run_skips_empty_bodies_and_duplicates(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "RAW_DIR", tmp_path)
    items = [make_article(i) for i in range(35)]
    items.append(make_article(0))                       # duplicate slug
    items.append(make_article(99, body="<p>  </p>"))    # empty after strip

    result = fetch.run(None, client=ListClient(items))

    assert len(result) == 35
    assert "99-t" not in {a.slug for a in result}