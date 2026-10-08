# Development and testing

## Local services

Create a virtual environment inside `backend` and install `requirements-dev.txt`. Activate it with `source .venv/bin/activate` on Linux/macOS or `.venv\Scripts\Activate.ps1` in PowerShell. When activation is disabled, invoke `.venv\Scripts\python.exe` directly.

The API and worker must use the same database, provider settings, and `DOCUMENT_STORAGE_DIR`. Local defaults use PostgreSQL at localhost and private files under `backend/data/company_documents`. Set environment variables before starting either process; a root `.env` is used by Compose, while local Python commands load `.env` from their working directory.

From `backend`:

```bash
alembic upgrade head
python -m app.modules.auth.create_admin --email admin@example.com --name "Administrator"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal with the same virtual environment and settings:

```bash
python -m app.workflows.worker
```

Run one worker process. It handles AI requests and company document extraction. Queued documents persist; interrupted document processing is requeued at startup. Interrupted AI requests become failed and require manual retry.

From `frontend`, run `npm ci` and `npm run dev`. Vite proxies `/api` to `http://127.0.0.1:8000`; set `API_PROXY_TARGET` if the backend port differs. In PowerShell with script execution disabled, use `npm.cmd`.

## Automated checks

From `backend`:

```bash
python -m pytest -q
python -m pytest tests/test_documents.py -q
python -m pytest tests/test_job_generation.py tests/test_model_catalog.py -q
python -m pip check
```

Tests migrate temporary SQLite databases and use synthetic accounts/files. Document tests cover admin permissions, upload validation, real PDF/DOCX extraction, a fresh-process worker, retrieval scope, recovery, and deletion races. Provider tests simulate HTTP responses; they do not need cloud credentials. SQLite does not verify PostgreSQL behavior.

From `frontend`:

```bash
npm test
npm run build
node --test tests/documents.test.js
```

Frontend checks cover access/session policies, AI polling/retries, profiles, registration, and authenticated multipart uploads. They do not replace browser interaction checks.

For a live local Ollama check, keep Ollama running with the selected model installed, then run from `backend`:

```bash
python tests/manual_ollama_check.py --model qwen2.5:0.5b
```

This uses a temporary database, the real graph, and a separate worker. It does not modify application accounts.

For a real complete-document job check with an installed local model, run `python tests/manual_job_check.py --model qwen2.5:3b` from `backend`. It uses synthetic company policies, a temporary database and a separate worker, then cleans up. It checks a saved complete body, source references and supplied policy values. Model accuracy varies; failures return a nonzero exit code.

## Job generation

Open **Jobs -> Create job description**, enter a title and confirmed role information, choose company documents/provider/model and generate. Submission opens document/progress details. Cards open full read-only details; **Edit**, **Delete** and **Score weights** are separate list actions. Details provide **Back to Jobs**, a wider document/refinement column and workflow/history beside it. Short missing/recommended bullets have their own right-hand panel below Version history. Apply migrations through 0011 and rebuild/restart API, worker and frontend; Compose startup applies migrations automatically.

`POST /api/v1/jobs/generate` returns 202. Owner-scoped `/jobs/{id}/detail`, `/generation`, `/events`, `/history` and `/retry` expose drafts, progress and history. Lists return summaries. PATCH accepts title, description (up to 30,000 characters) and `base_version`; generated edits require that version, while legacy manual clients may omit it. Changed saves atomically add a minimal "Manual update" history marker, not a copy of the title/body. Unchanged saves add no marker. History appears only in details, never the editor. DELETE requires `{ "base_version": n }` and removes linked JD records, including manual markers.

`POST /jobs/{id}/revise` accepts `prompt`, `provider`, `model` and `base_version`, freezes the latest saved title/body temporarily and returns 202. Ready company evidence is required. The worker replaces the latest saved JD/recommendations automatically and advances the concurrency counter; no new full-JD snapshots are stored. Request history retains only submitted instructions and generation metadata. Queued/running input copies are cleared on success/failure and refilled from the unchanged JD for manual retries. Failures, source deletion and a changed base preserve saved content. Legacy pending previews still support `/revisions/{versionId}/accept` and `/reject`. History/event APIs retain newest-first pagination; the UI requests only current execution events with optional `generation_id=<requestId>` and displays them newest first with stable server-supplied execution numbers (3, 2, 1). Seven workflow steps remain in execution order and show the real JD attempts/budget. Version history combines generation requests and minimal manual-update markers, newest first, without full historical JD payloads. PUT `/weights` accepts `base_version` and `score_weights` containing `technical_skills`, `relevant_experience`, `qualifications`: integer percentages totaling 100. POST `/approve` records review of the saved version with valid saved weights; edits, weight changes and successful regeneration clear approval. Actual posting/scoring belong to later features. Migration 0010 backfills latest `Job.jd_details` and request `result_version`; 0011 backfills manual markers from legacy edits. Existing snapshots remain privately for compatibility, with no new writes. Downgrades block changes that cannot be reconstructed without losing data.

`tests/manual_revision_check.py` provides an isolated Docker/PostgreSQL check with synthetic users, evidence and provider output. It requires `POSTGRES_DB=niyogayna_feature23_check` and the migrated database, never the application database. Mount the test directory at `/checks` in the backend image: `seed` creates fixtures; `serve` runs the API with synthetic model discovery; `verify --url http://frontend` exercises the Nginx/API/worker flow and linked deletion; `worker` handles one queued request and is invoked by the verifier in a fresh process. The frontend container must resolve as `frontend`, and its Nginx upstream must resolve the API as `backend`. This checks production containers and persistence, not live cloud inference.

Generation uses submitted role information/current saved JD, new corrections and retrieved private company excerpts; no web search is used. It requests a complete Markdown JD without strict section schemas, JSON mode or recommendation notes. Afterwards a separate ordinary-text call to the same provider/model reviews that completed JD and supplied information for at most eight concise missing/recommended bullets. Stored `missing_information` items contain `kind` and `message`, with first-sentence/18-word/140-character limits. `information_status` distinguishes `generated`, `unavailable` and `not_generated`; review failure preserves the completed JD with a general review bullet. The extra call has its own deadline and consumes no JD attempt. Legacy combined output still has its recommendation section removed. No partial streamed response is saved. Ready-source locks and optimistic versions protect persistence, but claims and completeness need human review. Manual edits clear outdated recommendations; weight changes retain them. Vue renders documents and suggestions through escaped text without raw HTML. Provider progress reports JD character counts and stage percentages. See [model discovery and progress](model-discovery.md).

## Company document behavior

`/api/v1/admin/documents` lists documents and accepts multipart uploads; individual routes read status, retry failed processing, and delete documents. `POST /api/v1/admin/documents/retrieve` accepts a query, an optional document ID list, and a result limit. Every route requires an admin session and mutations require `X-Requested-With: NiyogAyna`.

The deployment has one server-selected company scope. The uploading admin is recorded as provenance, not the document owner. No raw file download or public file route is exposed. Retrieval returns only ready documents in the explicit scope with document/chunk IDs, filenames, and page/paragraph references. It uses local term-count ranking, without embeddings or a cloud service.

Limits: 10 MB per upload; 200 company documents; 200 PDF pages; 1 million extracted characters; 2,000 chunks per document; DOCX archives limited to 1,000 entries and 30 MB expanded size. Body and ZIP checks bound ingestion. DOCX body paragraphs, including table paragraphs, are read; headers, footers, and OCR are not included. Parsing has a 30-second subprocess timeout and, on Unix, CPU/address-space limits. Windows does not enforce that Unix memory limit. This is not a malware scanner or a complete OS sandbox.

Deletion first marks a document as deleting and removes searchable chunks, then removes its private file and database record. A file-cleanup failure remains visible and can be retried. A worker discards results for deleted/deleting documents. Document content is untrusted evidence; future AI workflows must preserve that boundary when assembling prompts.

## Docker operations

```bash
docker compose ps
docker compose logs --tail=100 backend worker
docker compose exec backend alembic current
docker compose down
```

The `postgres_data`, `company_documents`, and `app_logs` named volumes persist across normal shutdown. API and worker share the document volume; the backend image prepares its ownership for the non-root application user. Nginx allows 11 MB requests on the upload path for multipart overhead, while the API enforces the 10 MB file limit. Back up the database and documents together. Changing ports or environment settings requires restarting the services. Exposed deployments require HTTPS and secure session cookies.

Latest verification and remaining environment limits are recorded in [progress.md](progress.md).
