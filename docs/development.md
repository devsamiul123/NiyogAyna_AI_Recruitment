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

For a real structured job check with an installed local model, run `python tests/manual_job_check.py --model llama3.2:latest` from `backend`. It uses synthetic company policies, a temporary database and a separate worker that exits after one job, then cleans up. The check requires all four policy-provided job details to survive generation. Model capability/schema quality may differ; failures return a nonzero exit code.

## Job generation

Open **Jobs**, provide a title and role requirements, choose ready company documents (or search all), select a provider/model, and generate a draft. Click a job title to open structured sections, company references, progress and generation metadata. `/ai` redirects to Jobs. Apply migration 0007 and restart both API and worker; Compose startup applies it automatically.

`POST /api/v1/jobs/generate` returns 202. Owner-scoped `/jobs/{id}/detail`, `/generation`, `/events` and `/retry` expose the saved draft or processing state. Lists return summaries, not full descriptions. Existing manual record APIs remain; the basic PATCH editor rejects generated jobs to preserve version consistency. Future structured editing/revisions belong to Feature 2.3.

Generation uses only the submitted request and retrieved private company excerpts; it does not search the web. Retrieval covers the role and company job-detail policies. Non-null details must quote the request or cited evidence; the prompt gives explicit request values precedence. Unambiguous colon-labeled request values and explicit default/current-role policies cannot be omitted; conflicting policies are left for review. Native Ollama schemas also constrain these recognized values. Generation normally uses one call for all sections. Strict validation and citation checks can trigger bounded repair; no partial output becomes a saved job. Provider streams update real received-character counts, while the percentage remains stage-based. See [model discovery and progress](model-discovery.md) for catalogs, legacy Gemini access and provider limits.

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
