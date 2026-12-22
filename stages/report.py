from __future__ import annotations

import json
from pathlib import Path

from models import RunSummary

SUMMARY_PATH = Path("data/last_run_summary.json")


def run(summary: RunSummary, settings) -> None:
    SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_PATH.write_text(json.dumps(summary.to_dict(), indent=2), encoding="utf-8")