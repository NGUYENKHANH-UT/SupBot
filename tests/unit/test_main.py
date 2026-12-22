from main import EXIT_CONFIG, EXIT_OK, main
from stages import fetch


def test_invalid_chunking_exits_1(monkeypatch):
    monkeypatch.setenv("CHUNKING", "foo")
    assert main(["--dry-run"]) == EXIT_CONFIG


def test_dry_run_exits_0_without_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("CHUNKING", raising=False)
    monkeypatch.setattr(fetch, "run", lambda settings: [])
    assert main(["--dry-run"]) == EXIT_OK
