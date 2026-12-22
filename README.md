# SupBot

## Run locally

The job is a single-run container. It fetches and cleans articles when the
container starts, then diffs/uploads them and writes `last_run_summary.json`.

```bash
docker build -t optibot-job .
docker run --rm \
  -e OPENAI_API_KEY="$OPENAI_API_KEY" \
  -e CHUNKING=auto \
  -e GCS_BUCKET="" \
  optibot-job
```

The image does not contain `.env`; production credentials must be injected by
Cloud Run from Secret Manager.

## GCP deployment

Build and push the image once, then configure a Cloud Run Job to use the image.
Cloud Scheduler only triggers executions of that job; it does not build or
push images.

```bash
PROJECT_ID="your-project"
REGION="asia-southeast1"
REPOSITORY="optibot"
IMAGE="$REGION-docker.pkg.dev/$PROJECT_ID/$REPOSITORY/optibot-job:v1"

gcloud artifacts repositories create "$REPOSITORY" \
  --repository-format=docker --location="$REGION" \
  --project="$PROJECT_ID"
gcloud builds submit --tag "$IMAGE" . --project="$PROJECT_ID"

gcloud run jobs create optibot-job \
  --image "$IMAGE" \
  --region "$REGION" \
  --task-timeout 15m \
  --max-retries 1 \
  --set-env-vars "CHUNKING=auto,GCS_BUCKET=your-public-summary-bucket" \
  --set-secrets "OPENAI_API_KEY=OPENAI_API_KEY:latest" \
  --service-account "YOUR_JOB_SERVICE_ACCOUNT" \
  --project "$PROJECT_ID"

gcloud run jobs execute optibot-job --region "$REGION" --project "$PROJECT_ID"
```

Grant the job service account Secret Manager access and grant `allUsers`
object-level read access to only `last_run_summary.json` in the summary bucket.
Configure Scheduler to call the Cloud Run Jobs `run` API at `0 2 * * *` with
timezone `Asia/Ho_Chi_Minh` and a service account allowed to run the job.

## Deployed resources

- Cloud Run Job: `optibot-job` in `asia-southeast1`
- Cloud Scheduler: `optibot-daily`, daily at `02:00` (`Asia/Ho_Chi_Minh`)
- Public run summary: https://storage.googleapis.com/supbot-518507-optibot-summary/last_run_summary.json
- Latest verified status: `ok`, `trigger=scheduler`, `skipped=50`, `failed=0`
