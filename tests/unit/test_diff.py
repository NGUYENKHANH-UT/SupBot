import hashlib

from config import Settings
from models import CleanedDoc, RemoteFile
from stages import diff, upload


def _settings():
    return Settings(
        openai_api_key="test",
        zendesk_base_url="https://support.optisigns.com",
        chunking="auto",
        image_mode="strip",
        gcs_bucket=None,
        gcp_region="asia-southeast1",
    )


def _doc(slug, body="content", updated_at="2026-01-01T00:00:00Z"):
    markdown = f"---\nslug: {slug}\n---\n\n{body}\n"
    return CleanedDoc(
        slug=slug,
        markdown=markdown,
        content_hash=hashlib.sha256(markdown.encode("utf-8")).hexdigest(),
        updated_at=updated_at,
        article_url=f"https://support.optisigns.com/hc/en-us/articles/{slug}",
    )


class FakeStore:
    """In-memory stand-in for OpenAIVectorStore; records every write call."""

    def __init__(self, fail_on=()):
        self.files: dict[str, RemoteFile] = {}
        self.calls: list[tuple[str, str]] = []
        self.fail_on = set(fail_on)
        self._next = 0

    def list_remote(self):
        return {rf.slug: rf for rf in self.files.values()}

    def upload(self, doc):
        self.calls.append(("upload", doc.slug))
        if doc.slug in self.fail_on:
            raise RuntimeError("simulated upload failure")
        self._next += 1
        file_id = f"file-{self._next}"
        self.files[file_id] = RemoteFile(file_id, doc.slug, doc.content_hash, doc.updated_at)
        return file_id

    def delete(self, file_id):
        self.calls.append(("delete", file_id))
        self.files.pop(file_id)


def _sync(store, docs):
    plan = diff.run(docs, store)
    result = upload.run(plan, store, _settings())
    return plan, result


def test_first_run_adds_everything():
    store = FakeStore()
    docs = [_doc("a"), _doc("b"), _doc("c")]
    plan, result = _sync(store, docs)
    assert len(plan.added) == 3
    assert result.added == 3
    assert result.failed == []
    assert len(store.files) == 3


def test_second_run_skips_everything():
    store = FakeStore()
    docs = [_doc("a"), _doc("b"), _doc("c")]
    _sync(store, docs)
    plan, result = _sync(store, docs)
    assert len(plan.skipped) == 3
    assert plan.added == () and plan.updated == ()
    assert result.added == 0 and result.updated == 0


def test_changed_article_is_updated_and_old_file_deleted_first():
    store = FakeStore()
    _sync(store, [_doc("a"), _doc("b"), _doc("c")])
    old_id = next(fid for fid, rf in store.files.items() if rf.slug == "b")

    store.calls.clear()
    plan, result = _sync(store, [_doc("a"), _doc("b", body="new text"), _doc("c")])

    assert len(plan.updated) == 1
    assert result.updated == 1
    assert store.calls == [("delete", old_id), ("upload", "b")]
    assert len(store.files) == 3


def test_updated_at_change_alone_is_skipped():
    store = FakeStore()
    _sync(store, [_doc("a")])
    plan, result = _sync(store, [_doc("a", updated_at="2026-06-01T00:00:00Z")])
    assert len(plan.skipped) == 1
    assert plan.updated == ()
    assert store.calls.count(("upload", "a")) == 1


def test_article_missing_from_capped_fetch_is_retained():
    store = FakeStore()
    _sync(store, [_doc("a"), _doc("b"), _doc("c")])
    plan, result = _sync(store, [_doc("a"), _doc("b")])
    assert plan.added == () and plan.updated == ()
    assert result.added == 0 and result.updated == 0
    assert sorted(rf.slug for rf in store.files.values()) == ["a", "b", "c"]


def test_failed_upload_does_not_stop_other_articles():
    store = FakeStore(fail_on={"b"})
    plan, result = _sync(store, [_doc("a"), _doc("b"), _doc("c")])
    assert result.failed == ["b"]
    assert result.added == 2
    assert sorted(rf.slug for rf in store.files.values()) == ["a", "c"]
