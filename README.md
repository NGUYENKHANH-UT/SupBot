# SupBot

SupBot is a small OptiBot clone for the OptiSigns full-stack take-home test. It
fetches OptiSigns Help Center articles, converts them to clean Markdown, loads
them into an OpenAI Vector Store, and runs as a daily Cloud Run Job.

## What is included

- 50+ Zendesk Help Center articles are fetched through the API and normalized to
  Markdown under `data/clean/`; five representative files are used for the
  reviewer-facing sample upload.
- API-only vector-store ingestion with delta detection: `added`, `updated`, and `skipped` are logged on every run.
- The required system prompt is preserved verbatim in [`prompts/system_prompt.txt`](prompts/system_prompt.txt).
- Dockerized single-run pipeline with a non-zero exit code on failure.
- GCP deployment: Artifact Registry → Cloud Run Job → Cloud Scheduler, with
  OpenAI credentials supplied by Secret Manager.

## Repository structure

```text
.
├── clients/              # Zendesk and OpenAI Vector Store clients
├── stages/               # fetch, clean, diff, upload, and reporting stages
├── eval/                 # golden questions, retrieval evaluation, and results
├── tests/unit/           # unit tests for stages and configuration
├── prompts/              # required verbatim assistant system prompt
├── assets/               # reviewer-facing sanity-check screenshot
├── data/                 # local runtime data; ignored by Git
├── main.py               # single-run pipeline entrypoint
├── config.py             # environment settings and chunking presets
├── models.py             # pipeline data models and run summary
├── Dockerfile            # container runtime definition
└── requirements.txt      # Python dependencies
```

## Setup

Requirements: Python 3.12, Docker, an OpenAI API key, and optionally the Google
Cloud CLI for deployment.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env`. The file is ignored by Git and is never copied
into the Docker image. Useful optional settings are:

```dotenv
CHUNKING=auto       # small, auto, or large
IMAGE_MODE=strip    # strip or vlm_caption
GCS_BUCKET=         # empty for local-only reports
```

## Run locally

```bash
python main.py --dry-run       # fetch and clean only
python main.py                 # fetch, delta-upload, and write the report
```

The local report is written to `data/last_run_summary.json`.

Run the same pipeline in Docker:

```bash
docker build -t optibot-job .
docker run --rm \
  --env-file .env \
  --mount type=bind,source="$(pwd)/data",target=/app/data \
  optibot-job
```

## Vector-store evaluation

The chunking comparison uses the same 50 text questions against `small`
(`400/200`), `auto` (`800/400`), and `large` (`1200/600`) chunking. The selected
configuration is the highest Hit@1, then Hit@3; the current result is `small`:

| Chunking | Hit@1 | Hit@3 |
| --- | ---: | ---: |
| small | 49/50 (0.98) | 50/50 (1.00) |
| auto | 48/50 (0.96) | 50/50 (1.00) |
| large | 48/50 (0.96) | 50/50 (1.00) |

Re-run it with:

```bash
python eval/run_chunking_eval.py --limit 5  # smoke test
python eval/run_chunking_eval.py            # full comparison
```

Results are stored in [`eval/results.json`](eval/results.json). VLM captioning
was intentionally cut because the available test set does not require new
information from images.

## Unit tests

Unit tests cover configuration validation, fetching and cleaning, delta
classification, reporting, and the main pipeline wiring.

```bash
pytest -q
pytest -q tests/unit
```

## Sanity-check screenshot

The repository includes a Playground sanity check showing a cited answer:

[![Assistant citation sanity check](assets/How-do-you-zoom-in-Designer-2.0.png)](assets/How-do-you-zoom-in-Designer-2.0.png)

The screenshot is also available at
[`assets/How-do-you-zoom-in-Designer-2.0.png`](assets/How-do-you-zoom-in-Designer-2.0.png).

## GCP deployment

The deployment uses Artifact Registry for the Docker image, a Cloud Run Job for
the single-run ingestion pipeline, Secret Manager for `OPENAI_API_KEY`, and a
Cloud Storage bucket for the masked run summary. Cloud Scheduler triggers the
Cloud Run Job every day at 02:00 (`Asia/Ho_Chi_Minh`); it does not build or push
images. The runtime service account can read the secret and write the summary
object, while the scheduler service account can invoke the job.

Public last-run summary:
[last_run_summary.json](https://storage.googleapis.com/supbot-518507-optibot-summary/last_run_summary.json)

The latest verified scheduled run completed with `status=ok`, `skipped=50`, and
`failed=0`.

## Scope and trade-offs

- The required ingestion, delta upload, Docker, daily scheduling, reporting,
  prompt, and citation sanity check are included.
- VLM/image understanding and automated E2E answer scoring were cut because
  they were not required by the available screenshot/test cases. Chunking
  retrieval evaluation remains included.
- The public GCS object contains only the masked run summary; API keys are
  injected at runtime through Secret Manager and are not stored in the image or
  repository.
