from __future__ import annotations

import argparse
import logging
from datetime import datetime, timezone

from clients.openai_vs import OpenAIVectorStore
from config import ConfigError, load_settings
from models import RunSummary
from stages import clean, diff, fetch, report, upload

EXIT_OK = 0
EXIT_CONFIG = 1
EXIT_PIPELINE = 2

log = logging.getLogger("optibot")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="OptiBot daily ingestion")
    p.add_argument("--dry-run", action="store_true",
                   help="fetch and clean only, don't diff or upload")
    p.add_argument("--trigger", default="manual",
                   help="label to be written into the summary, e.g., 'scheduler'")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args(argv)

    try:
        settings = load_settings(require_openai=not args.dry_run)
    except ConfigError as exc:
        log.error("Configuration error: %s", exc)
        return EXIT_CONFIG

    summary = RunSummary(
        trigger=args.trigger,
        config_fingerprint=settings.config_fingerprint(),
        started_at=datetime.now(timezone.utc),
    )

    try:
        articles = fetch.run(settings)
        docs = clean.run(articles, settings)

        if args.dry_run:
            log.info("Dry-run: stopping before diff and upload")
            return EXIT_OK

        store = OpenAIVectorStore(settings)
        plan = diff.run(docs, store)
        result = upload.run(plan, store, settings)

        summary.added = result.added
        summary.updated = result.updated
        summary.skipped = len(plan.skipped)
        summary.failed = len(result.failed)
        summary.status = "partial" if result.failed else "ok"
        summary.finished_at = datetime.now(timezone.utc)
        report.run(summary, settings)
        return EXIT_OK
    except Exception:
        log.exception("Pipeline failed")
        summary.status = "failed"
        summary.finished_at = datetime.now(timezone.utc)
        try:
            report.run(summary, settings)
        except Exception:
            log.exception("Could not write the failure report")
        return EXIT_PIPELINE


if __name__ == "__main__":
    # Load environment variables from .env file if present
    from dotenv import load_dotenv

    load_dotenv()
    raise SystemExit(main())