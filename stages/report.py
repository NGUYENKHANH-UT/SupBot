from __future__ import annotations

import json
import re
from pathlib import Path

from models import RunSummary

SUMMARY_PATH = Path("data/last_run_summary.json")
SUMMARY_OBJECT = "last_run_summary.json"

_SENSITIVE_KEY = re.compile(
    r"(?:api[_-]?key|authorization|credential|password|secret|token)",
    re.IGNORECASE,
)
_SECRET_VALUE = re.compile(
    r"(?:sk-[A-Za-z0-9_-]+|Bearer\s+\S+|AKIA[0-9A-Z]{16}|"
    r"(?:api[_-]?key|token|password|secret)\s*[=:]\s*\S+)",
    re.IGNORECASE,
)


def _mask(value, key: str = ""):
    """Mask secret-looking values before a summary leaves the container."""
    if _SENSITIVE_KEY.search(key):
        return "***REDACTED***"
    if isinstance(value, dict):
        return {k: _mask(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(item, key) for item in value]
    if isinstance(value, str):
        return _SECRET_VALUE.sub("***REDACTED***", value)
    return value


def _upload_to_gcs(path: Path, bucket_name: str) -> None:
    # Lazy import: local runs with an empty GCS_BUCKET do not need GCP runtime use.
    from google.cloud import storage

    client = storage.Client()
    blob = client.bucket(bucket_name).blob(SUMMARY_OBJECT)
    blob.upload_from_filename(str(path), content_type="application/json")


def run(summary: RunSummary, settings) -> None:
    SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = _mask(summary.to_dict())
    SUMMARY_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # GCS is optional. Local development only writes the local report.
    bucket = getattr(settings, "gcs_bucket", None)
    if bucket:
        _upload_to_gcs(SUMMARY_PATH, bucket)
