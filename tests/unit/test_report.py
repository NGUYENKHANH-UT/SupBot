import json
from datetime import datetime, timezone

from models import RunSummary
from stages import report


class Settings:
    gcs_bucket = None


def test_writes_masked_local_summary(tmp_path, monkeypatch):
    path = tmp_path / "last_run_summary.json"
    monkeypatch.setattr(report, "SUMMARY_PATH", path)
    summary = RunSummary(
        trigger="manual sk-live-secret",
        config_fingerprint="v1-c800o400-strip",
        started_at=datetime.now(timezone.utc),
    )

    report.run(summary, Settings())

    payload = json.loads(path.read_text())
    assert "sk-live-secret" not in path.read_text()
    assert payload["trigger"] == "manual ***REDACTED***"


def test_uploads_summary_when_bucket_is_configured(tmp_path, monkeypatch):
    path = tmp_path / "last_run_summary.json"
    monkeypatch.setattr(report, "SUMMARY_PATH", path)
    uploads = []
    monkeypatch.setattr(
        report,
        "_upload_to_gcs",
        lambda local_path, bucket: uploads.append((local_path, bucket)),
    )
    settings = Settings()
    settings.gcs_bucket = "public-summary-bucket"

    report.run(
        RunSummary(
            trigger="scheduler",
            config_fingerprint="v1-c800o400-strip",
            started_at=datetime.now(timezone.utc),
        ),
        settings,
    )

    assert uploads == [(path, "public-summary-bucket")]
