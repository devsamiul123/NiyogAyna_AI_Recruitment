# Development and testing

## Commit convention

For work outside a specified WBS feature, use `Update: <descriptive title>`, `Modify: <descriptive title>` or `Refactor: <descriptive title>`, followed by a blank line and bullet points describing actual changes and verification. Use an exact WBS-based title when explicitly requested. Stage all current non-ignored changes with `git add -A` and commit locally on the current branch. When explicitly authorized, split substantial work into meaningful commits.

## Local services

Create a virtual environment inside `backend` and install `requirements-dev.txt`. Activate it with `source .venv/bin/activate` on Linux/macOS or `.venv\Scripts\Activate.ps1` in PowerShell. When activation is disabled, invoke `.venv\Scripts\python.exe` directly.

The API and worker must use the same database, provider settings, and `DOCUMENT_STORAGE_DIR`. Local defaults use PostgreSQL at localhost and private files under `backend/data/company_documents`. Set environment variables before starting either process; a root `.env` is used by Compose, while local Python commands load `.env` from their working directory.

Compose supplies Ollama at `http://ollama:11434` and keeps models in `ollama_models`; it does not use a host Ollama URL. Native Python defaults to `http://localhost:11434` and still needs a reachable Ollama service. For native development against Docker, publish Ollama only on loopback using a local Compose override. The standard deployment exposes no Ollama port. Model setup installs `nomic-embed-text:latest`, `llama3.2:3b`, `qwen2.5:3b` and `qwen2.5:0.5b`, plus a different configured CV embedding model and optional `OLLAMA_TEXT_MODEL`, before API startup. Existing models are reused; `OLLAMA_PULL_MODELS=false` skips downloads for tests/cloud-only use. CPU is the default; `compose.gpu.yaml` adds NVIDIA devices when the host supports them.

From `backend`:

```bash
alembic upgrade head
python -m app.shared.auth.create_admin --email admin@example.com --name "Administrator"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal with the same virtual environment and settings:

```bash
python -m app.worker
```

Run one worker process. It handles AI requests, company documents, job publication, candidate CV extraction and persisted cleanup tasks. Queued work survives restarts. Interrupted AI requests become failed; document/CV extraction is requeued and publication recovers with idempotent reconciliation. CV/publication attempts remain bounded.

From `frontend`, run `npm ci` and `npm run dev`. Vite proxies `/api` to `http://127.0.0.1:8000`; set `API_PROXY_TARGET` if the backend port differs. In PowerShell with script execution disabled, use `npm.cmd`.

## AssemblyAI interview transcription

Set `ASSEMBLYAI_API_KEY`, `ASSEMBLYAI_SPEECH_MODEL` and `ASSEMBLYAI_LANGUAGE` in both API and worker environments. Model/language-only changes take effect after recreating backend/worker. `ASSEMBLYAI_LANGUAGE=en` sends JSON-encoded `language_codes=["en"]` for Universal Pro; `auto` (backend default) omits steering. Steering biases recognition rather than strictly rejecting other languages. The English-only model needs no steering; legacy Multilingual rejects `en` before upload because it does not support the parameter. Speech configuration is independent of the text-model selector; no local speech package, model cache or Groq audio adapter remains. `ASSEMBLYAI_TIMEOUT_SECONDS` bounds the whole streaming request (10-120 seconds, default 30); `INTERVIEW_TRANSCRIPTION_CONCURRENCY` remains 1-4, default 2. Each queued chunk uses a separate provider connection, preserving the existing storage/labels and final-result polling.

`integrations/assemblyai.py` handles fixed-host v3 streaming and `interviews/room/speech.py` validates WAV/silence and delegates. A key is obtained from AssemblyAI Dashboard > project > API Keys. Set `ASSEMBLYAI_SPEECH_MODEL` to `universal-3-6-pro` (default), `universal-3-5-pro`, `universal-streaming-english` or `universal-streaming-multilingual`. Unsupported/retired or pre-recorded-only IDs fail configuration validation. Universal streaming has no Bengali/Bangla support; other text/speech providers are not silent fallbacks. Set the key server-side only. New consent names AssemblyAI, and retired-provider queued audio is discarded without outbound transfer. Migration 0037 changes only the new-record provider default; saved text/provider metadata remains.

Run `python -m pytest tests/test_interview_speech.py tests/test_interview_transcripts.py -q` with the development environment. Connections and credentials in these tests are fictional; live recognition, streaming quotas, network latency and billing require separate checks. Existing unused speech-cache volumes are not deleted by this change.

## Finding backend code

`app/main.py` starts the API; `app/api/router.py` registers feature routers and the shared interviewer permission boundary. `app/worker.py` starts all background loops. Page/workspace code belongs in `app/modules/<workspace>/`; reusable services belong in `app/shared/`. See the [page-to-source map](codebase-map.md) for current routes, files and queued workflows:

| File | Responsibility |
| --- | --- |
| `router.py` | HTTP endpoints and access checks; page submodules have their own router, such as `jobs/generation/router.py`. |
| `schemas.py` | Validated request/response shapes. |
| `models.py` | SQLAlchemy database tables. |
| `service.py` | Business rules and persistence helpers. |
| `worker.py` | Queued background processing. Specialized loops use descriptive names such as `drive_worker.py`. |
| `workflow.py` | The feature's LangGraph steps and transitions, where a graph is needed. |

For JD generation, follow `modules/jobs/generation/router.py` -> `shared/ai/worker.py` -> `modules/jobs/generation/worker.py` and `workflow.py`. The shared AI queue keeps one concurrency budget for text requests and JDs. Interview evidence analysis belongs to `modules/analysis_reports/analysis/`; the complete five-stage coordinator belongs to `modules/analysis_reports/batches/`. The CV coordinator is `modules/cv_workspace/workflow/`, separate from collection and screening workers.

External service transports belong in `app/integrations/`. Drive import rules and processing live in `modules/cv_workspace/collection/drive_service.py` and `drive_worker.py`. Shared file limits/MIME types live in `core/files.py`; body limits live in `api/body_limit.py`. Both canonical and compatibility paths retain upload and call proxy protections. All modules use `db/session.py`; migrations remain in `migrations/versions/`.

## Shared text AI selection

`frontend/src/shared/components/AISelector.vue` is mounted once inside the interviewer's sidebar navigation as a collapsed **AI Provider** item. Expanding it reveals compact provider/model controls and refresh; collapsing it preserves the shared selection. `useAISelection.js` owns provider/model discovery, readiness, refresh and per-account browser preferences. Defaults are `gemini` / `gemini-3.5-flash-lite`. Unavailable defaults are shown explicitly; there is no silent provider fallback. Changing the selection affects subsequent requests on all feature pages. Each submission snapshots the pair; existing background jobs and historical results retain their recorded values. Logout clears the in-memory catalog, and slow old catalog requests cannot restore it. API keys stay in server configuration. Speech recognition and semantic embeddings retain their separate configuration.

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

Open **Jobs -> Create job description**, enter a title and confirmed role information, choose company documents and the global text model, then create the draft. A job card opens its single workspace: horizontal JD/intake/publishing progress, scrollable document and source names, missing-information review, one AI instruction box, score weights, publishing controls and unified history. Use **Edit document** for manual title/body changes; delete from the Jobs list. Old weight/publishing bookmarks redirect to this page. Apply migrations through 0038 and rebuild/restart API, worker and frontend; Compose startup applies migrations automatically.

The instruction field is at the bottom of the JD panel. Score weights follow missing information on the right; applications/publishing and history share the next row. The JD page no longer fetches or repeats the candidate application roster. An explicit Google Form URL or same-job application URL in an instruction can be saved through the authenticated MCP link tool before a requested post. The other saved link is preserved. The application URL is normalized to its origin; an edit-mode Google Form may still require choosing its CV upload question in Links & preview. Publication still requires JD approval, open intake and platform credentials; a supplied application origin can be used without starting Quick Tunnel.

`POST /api/v1/jobs/generate` returns 202. Owner-scoped `/jobs/{id}/detail`, `/generation`, `/events`, `/history` and `/retry` expose drafts, progress and history. Lists return summaries. PATCH accepts title, description (up to 30,000 characters) and `base_version`; generated edits require that version, while legacy manual clients may omit it. Changed saves atomically add a minimal "Manual update" history marker, not a copy of the title/body. Unchanged saves add no marker. History appears only in details, never the editor. DELETE requires `{ "base_version": n }` and removes linked JD records, including manual markers.

`POST /jobs/{id}/revise` accepts `prompt`, `provider`, `model` and `base_version`, freezes the latest saved title/body temporarily and returns 202. Ready company evidence is required. The worker replaces the latest saved JD/recommendations automatically and advances the concurrency counter; no new full-JD snapshots are stored. Request history retains only submitted instructions and generation metadata. Queued/running input copies are cleared on success/failure and refilled from the unchanged JD for manual retries. Failures, source deletion and a changed base preserve saved content. Legacy pending previews still support `/revisions/{versionId}/accept` and `/reject`. The workspace shows one latest-first history of generation/manual edits, score and intake actions, links, tunnel starts and platform posts. Its five steps are Generate & save JD, Approve JD, Open applications, Start live link and Publish JD; the status line retains the current technical generation stage. PUT `/weights` still accepts strict integer percentages for `technical_skills`, `relevant_experience` and `qualifications` totaling 100. Workspace chat/actions accept one, two or three explicit category weights in one versioned update: one proportionally balances the other two, two set the remainder, and three must total 100. The chat can also run several explicit synchronous tools in sequence, carrying the changed version into the next call. After starting a Quick Tunnel, it waits for a public URL before queuing publication; on failure it reports completed steps and stops. An async JD revision must finish before subsequent actions. The outer chat/action request releases its read transaction before the MCP callback writes through the guarded API. POST `/approve` records review of the saved version with valid weights; edits, weight changes and successful regeneration clear approval. Migration 0038 stores concise workspace actions. Existing snapshots remain privately for compatibility, with no new writes.

`tests/manual_revision_check.py` provides an isolated Docker/PostgreSQL check with synthetic users, evidence and provider output. It requires `POSTGRES_DB=niyogayna_feature23_check` and the migrated database, never the application database. Mount the test directory at `/checks` in the backend image: `seed` creates fixtures; `serve` runs the API with synthetic model discovery; `verify --url http://frontend` exercises the Nginx/API/worker flow and linked deletion; `worker` handles one queued request and is invoked by the verifier in a fresh process. The frontend container must resolve as `frontend`, and its Nginx upstream must resolve the API as `backend`. This checks production containers and persistence, not live cloud inference.

Generation uses submitted role information/current saved JD, new corrections and retrieved private company excerpts; no web search is used. It requests a complete Markdown JD without strict section schemas, JSON mode or recommendation notes. Afterwards a separate ordinary-text call to the same provider/model reviews that completed JD and supplied information for at most eight concise missing/recommended bullets. Stored `missing_information` items contain `kind` and `message`, with first-sentence/18-word/140-character limits. `information_status` distinguishes `generated`, `unavailable` and `not_generated`; review failure preserves the completed JD with a general review bullet. The extra call has its own deadline and consumes no JD attempt. Legacy combined output still has its recommendation section removed. No partial streamed response is saved. Ready-source locks and optimistic versions protect persistence, but claims and completeness need human review. Manual edits clear outdated recommendations; weight changes retain them. Vue renders documents and suggestions through escaped text without raw HTML. Provider progress reports JD character counts and stage percentages. See [model discovery and progress](model-discovery.md).

## 2.4 Job publishing and candidate applications

Feature 2.4 is implemented for Blogger and Bluesky. Migration 0012 adds intake state, posting/application/CV records and durable cleanup queues. Feature 2.5 combines CV collection, bulk parsing and candidate profiles; semantic matching/scoring are combined under 2.6 and graph diagrams are 2.7.

The candidate journey is: external job post -> application link -> candidate login or registration if required -> open-job list -> selected job -> Apply -> CV attachment -> submission status. The interviewer can also import multiple CVs into a selected owned job from the interviewer panel through Feature 2.5.

### Task implementation scope

| Task | Implemented behavior |
| --- | --- |
| 2.4.1 | Blogger publishes the full JD with escaped HTML headings/bullets and the application link at the end. Bluesky publishes only the title and trailing link, conservatively bounded to 300 Unicode code points with UTF-8 link facets. Both provide copy-ready previews and exclude recommendations, history, scores and private evidence. |
| 2.4.2 | The worker saves platform/URL/status/attempts/published version. One request per job/platform/version, deterministic Bluesky record keys and Blogger labels prevent blind duplicate inserts. Uncertain requests require reconciliation. Intake is separately draft/open/closed; owner actions open/close it. |
| 2.4.3 | Resolve the application link and check the authenticated role. Anonymous users see Login/Create account; registration creates candidates using existing authentication. Preserve a validated internal return path and linked-job context. Interviewer/admin sessions must not gain candidate permissions or have their roles changed. |
| 2.4.4 | After candidate authentication, show open jobs, highlighting the linked job when present. Selecting a job opens its description and Apply action. Create at most one application per candidate account/job, enforced in the database and under concurrent requests. Recheck that the job is open at application creation. |
| 2.4.5 | Let the authenticated candidate attach a CV to their selected application using Feature 2.5's shared private upload/extraction service. Expose stored/extraction status; a validated attachment submits the application and interviewer extraction/retry is handled in 2.5. |
| 2.4.6 | Show only the candidate's own submissions and intake/CV-processing status. Keep screening scores, rankings, reports and other applicants hidden. Closed or deleted jobs display a clear unavailable state rather than creating new applications. |

Configure `APPLICATION_BASE_URL` as the reachable HTTPS origin used for application links; loopback or RFC1918 IPv4 HTTP is accepted for private demos. On Windows, `powershell -ExecutionPolicy Bypass -File infra/set-lan-url.ps1` detects the host's active Wi-Fi adapter and updates only this `.env` setting, using `FRONTEND_PORT`. Specify `-AdapterName` when multiple wireless adapters are active, then recreate backend/worker. Repeat after an IP change; Docker cannot discover the host wireless adapter. New Blogger/Bluesky posts and default invitation links share this origin. Existing remote posts/sent messages are unchanged. A private IP is reachable only from the connected network; internet-facing links need a public HTTPS origin. `/apply?job=<job-id>` offers candidate sign-in/registration and preserves a validated `/candidate/jobs?job=<job-id>` return path. `/candidate/jobs/:jobId` shows read-only descriptions and an explicit Apply action; `/candidate/applications/:applicationId` accepts the CV and shows processing/submission status. Public `/api/v1/application-links/{id}` returns only availability. Candidate-only APIs use `/api/v1/candidate/jobs` and `/applications`; owner-only posting/intake/application-list APIs use `/api/v1/jobs/{id}`. Link visits never create applications.

In the JD workspace, approve the latest saved JD/weights, open applications, choose a platform and publish. Its bounded MCP server uses the signed-in interviewer's session to call the existing owner/version-checked APIs for revision, score weights, approval, intake, links, publication/retry and starting the configured Quick Tunnel. The selected text model routes short instructions to those tools; publishing from an instruction requires an explicit publish/post verb. Edits, weight changes and successful regeneration close intake and clear approval; previous posts are flagged outdated. Closing intake leaves external posts in place and blocks new applications/uploads. Publishing checks ownership/current approval both when queued and immediately before the remote write. Temporary title/body input copies are cleared at terminal states, with no new historical JD snapshots.

Application creation uses a database-unique job/account pair and job locking; each new application links a candidate record to the authenticated account without email-based ownership inference. CV uploads are PDF/DOCX files up to 10 MB, with MIME/extension/signature/archive checks, a body limit, UUID private names and 0600 permissions. A validated attachment submits the application; the interviewer starts extraction later through 2.5. Candidates receive metadata/status only. One CV per application remains supported; replacement is absent. Candidate and owning-interviewer downloads require sessions. The existing interviewer candidate APIs now enforce job ownership.

Job/account deletion transactionally removes associated records and queues private-file cleanup. The worker discards late CV output and removes files independently of account records. Remote-post cleanup uses Bluesky deleteRecord or Blogger labelled lookup/delete; failures remain in `posting_cleanup` for operator review, and local deletion does not imply confirmed remote removal. Restore credentials/destination and clear the cleanup row's error only after reviewing the remote state to retry it. Deleting a queued unsent post performs no remote write.

### Platform configuration

Set these server-only values in `.env` for both API and worker; Compose forwards them and shares the `candidate_cvs` volume. Local Python uses `CV_STORAGE_DIR=data/cvs`; container storage is `/app/data/cvs`. Never place credentials in Vue or commit credential JSON files.

| Platform | Settings and authorization |
| --- | --- |
| Bluesky | `BLUESKY_IDENTIFIER` is the posting account handle without `@`, DID or sign-in email; `BLUESKY_APP_PASSWORD` is its app password. The adapter trims surrounding whitespace and strips one leading `@` from a valid handle, including previously queued destinations. Profile URLs are rejected with setup guidance. `BLUESKY_SERVICE_URL` defaults to the HTTPS PDS origin `https://bsky.social`. The adapter obtains a session and writes a deterministic `app.bsky.feed.post` record. |
| Blogger | `BLOGGER_BLOG_ID`, `BLOGGER_CLIENT_ID`, `BLOGGER_CLIENT_SECRET` and `BLOGGER_REFRESH_TOKEN` authorize the posting blog. Enable Blogger API v3 and obtain an offline OAuth refresh token with `https://www.googleapis.com/auth/blogger` scope from a blog-author account. A downloaded OAuth client JSON alone is insufficient; the refresh token must also be configured. The worker refreshes access tokens without exposing them to the browser. |

The adapters follow the official [Bluesky post documentation](https://docs.bsky.app/docs/tutorials/creating-a-post), [record write schema](https://github.com/bluesky-social/atproto/blob/main/lexicons/com/atproto/repo/putRecord.json), [Blogger insertion API](https://developers.google.com/blogger/docs/3.0/reference/posts/insert), [labelled post lookup](https://developers.google.com/blogger/docs/3.0/reference/posts/list) and [Google offline authorization](https://developers.google.com/identity/protocols/oauth2/web-server#offline). Credentials and destination permissions require deployment-specific verification.

Bluesky uses the persisted request ID to derive a valid stable TID and reconciles getRecord before another write after uncertainty. Blogger checks a unique `niyogayna-<request-id>` label; once an insert may have been sent, retry only looks up that request and never inserts blindly. Definite rate-limit rejection uses bounded retries/backoff. Unconfirmed Blogger posts stay uncertain until found or reviewed externally; new posts for that job/platform are blocked while the old request remains unresolved. Changed/closed jobs can still reconcile an old uncertain request without reposting their content.

After a platform successfully publishes the current JD version, its publish button is replaced by Published and the post link. The API rejects another publish request for that successful version with 409. Failed/uncertain requests use their history retry/reconcile actions. A newly edited, approved version can publish again after intake is reopened. `InvalidEmail` during Bluesky login previously resulted from an `@handle`; the adapter now normalizes that format and returns safe, specific setup errors without exposing provider messages.

### Dependencies and acceptance checks

Reuse 1.3 authentication, 1.4 worker/deadline/retry settings and 2.3 approval/version checks. The candidate CV path supplies the shared storage/parser dependency; bulk import and profiles use 2.5; matching and scoring use the combined Feature 2.6. Run `python -m pytest tests/test_publishing_applications.py tests/test_application_migration.py -q` for synthetic protocol/API/cleanup checks. Frontend tests compile and exercise the Vue application/publishing screens and role/return-path rules.

`tests/manual_application_check.py` verifies an isolated PostgreSQL database named `niyogayna_feature24_check`, never the application database. Mount tests at `/checks`: `seed` creates synthetic accounts; `serve` starts the API; `verify --url http://127.0.0.1:8000` checks posting formats, fake-platform fresh workers, concurrent Apply requests, real PDF extraction, 0600 CV files and cleanup. Its `post` mode uses a synthetic adapter and its `cv` mode invokes the real parser in a fresh worker process. Live posting credentials are neither needed nor used.

Verified API/synthetic-protocol checks cover formats, role/ownership rejection, explicit application creation, duplicates, CV validation/failure/retry, intake closure, privacy, posting idempotency/reconciliation and deletion. PostgreSQL checks cover actual concurrent application uniqueness, schema compatibility, fresh workers and private storage. Remaining checks are browser visual interaction and live Bluesky/Blogger publication/removal with authorized credentials; test adapters do not prove real provider permissions or remote delivery.

## 2.5 Applied Jobs, text extraction and AI analysis

Open **Applied Jobs** in interviewer navigation and choose an owned job. Candidate attachments, interviewer imports and explicitly generated synthetic CVs share this collection. Upload stores only. **Extract text** snapshots up to 100 waiting files, extracts native text/OCR and saves source sections. **Analyze saved text** is a separate explicit action using the selected provider/model; it never reopens the original file. Later uploads require another text action. Completed text/AI phases are excluded from repeats. Failed files can retry individually, together from a batch, or through the failed-text/failed-AI buttons (up to 100 eligible files per new batch).

Processing limits are managed only in Admin > Processing limits: timeout_seconds 5-600 and max_attempts 1-5. New CV text/AI batches snapshot those server-owned values; public request schemas reject per-request overrides. The timeout applies separately to each CV attempt, so total elapsed time can exceed it with retries/backoff. Queued batches keep their original settings. Cancel CV stops one unfinished file and continues; Cancel batch stops remaining unfinished files and advances the FIFO queue. Saved results survive cancellation. Parser cancellation kills its subprocess tree; model cancellation closes the stream, but a remote provider may already have performed/billed work. Work persists across navigation, logout and restart.

Apply migration 0014 and rebuild backend, worker and frontend. Stop/restart services only after active work has drained. Existing source text, completed profiles and batch history are preserved; obsolete combined pending batches are cancelled during migration. Legacy profile facts remain readable, while new summaries use eight nullable strings: personal_info, skills, education, experience, projects, certifications, extracurricular, others. Missing fields and non-CV content can produce null values. Summaries can paraphrase and require review against retained source sections; Feature 2.6 implements matching, scoring and separate reviewed contacts; normalized individual skills remain outside this scope. Cloud models receive saved CV text. Imports/generated CVs never create login accounts.

Docker installs Tesseract English/Bengali data. Local workers need Tesseract on PATH; optional CV_TESSERACT_COMMAND selects the executable and CV_OCR_LANGUAGES defaults to eng+ben. PDF pages with images are rendered for OCR; DOCX body/header/footer text and embedded raster images are read. See the [Tesseract installation guide](https://tesseract-ocr.github.io/tessdoc/Installation.html) and [PDFium API](https://pypdfium2.readthedocs.io/en/stable/python_api.html). Original page/paragraph/image references and text/OCR methods are retained.

**Synthetic CVs** is a separate interviewer page. Choose a job, 1–50 files, PDF/DOCX, matching/close percentages (the remainder is unrelated), relevant/unrelated skills, unrelated role, experience range, sections, additional content, seed and image-based percentage. Generation is template-based and local; it does not call a model. Close matches include fewer relevant skills and at most two years' experience. Match labels are intended testing categories, not semantic scores. Fictional identities and example.invalid addresses distinguish generated data. Files enter the job collection unprocessed; the ZIP contains files plus test-manifest.json. The same seed/settings/JD reproduces content; set IDs and filenames remain unique. PDF rendering uses escaped [ReportLab paragraphs](https://docs.reportlab.com/reportlab/userguide/ch6_paragraphs/) with bundled Vera fonts; DOCX preserves Unicode. Unsupported PDF glyphs may need a different font. Image-based variants exercise OCR in both formats.

Owner-only /api/v1/cv-workspace APIs include /jobs, /jobs/{id}, /upload, /extract, /analyze, /batches, /batches/{batchId}/cancel, /batches/{batchId}/items/{itemId}/cancel, /files/{cvId}, /files/{cvId}/download, /synthetic and /synthetic/{setId}/download under the selected job path. Workspace/history support pagination and filename/status filters. Storage/count/body/archive protections remain: 10 MB/file, 50 files/100 MB upload, 1,000 CVs/job; 100 files/batch, 10 active batches/job, 50 globally. Parser limits: 200 pages, 50 OCR images, 12 megapixels/image, 1 million characters, 20 seconds/OCR image, Unix 1 GiB/120 CPU seconds. A longer requested wall-clock limit does not remove those caps. AI input: 80,000 JSON characters; output: 4,096 tokens/50,000 characters; each nullable category: 8,000 characters. Errors retain text and safe provider guidance; rate limits honor Retry-After or a 30-second wait within configured backoff limits. No malware scanner, replacement or distributed queue coordination.

Run python -m pytest tests/test_cvs.py tests/test_cv_profiles.py tests/test_cv_failures.py tests/test_cv_phases.py -q and frontend npm test/npm run build. tests/manual_cv_check.py requires the isolated PostgreSQL database niyogayna_feature25_check: mount tests at /checks, run seed, serve, then verify with PYTHONPATH=/app. It checks concurrency, fresh worker after logout, separate text/AI steps, real native/image PDF/DOCX extraction, generated datasets/ZIP, cancellation, candidate privacy, ORM comparison, 0600 files and cleanup. Model responses in that integration checker are synthetic. tests/manual_cv_cancel_check.py uses the same isolated database guard and verifies 20 concurrent worker-claim/batch-cancel races; it removes its own temporary job afterwards. tests/manual_cv_profile_check.py exercises local Ollama with fictional text and the current nullable summary schema. Live Gemini gemini-3.5-flash-lite verified this flat schema on 6,219 fictional characters in 1.6 seconds. CPU-only llama3.2:3b still timed out at 120 seconds; choose a faster model or increase the next AI batch deadline if needed. Historical live-provider fact-schema checks do not prove other models support this replacement.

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

The `postgres_data`, `company_documents`, `candidate_cvs` and `app_logs` named volumes persist across normal shutdown. API and worker share the document/CV volumes; the backend image prepares ownership for the non-root application user. Nginx permits 101 MB on CV workspace requests and 11 MB elsewhere for multipart overhead; API validation enforces file and aggregate limits. Back up the database and private documents/CVs together. Changing ports or environment settings requires restarting services; update `APPLICATION_BASE_URL` to the candidate-facing origin. Exposed deployments require HTTPS and secure session cookies.

Latest verification and remaining environment limits are recorded in [progress.md](progress.md).


## Semantic search and scoring

Compose builds PostgreSQL 17 Alpine with pgvector 0.8.7; migration 0015 enables the extension and preserves existing CV text/profiles. Local PostgreSQL installations must install pgvector before running this migration. Compose downloads the embedding model during startup; check its setup log and installed models:

~~~bash
docker compose up --build -d
docker compose logs ollama-models
docker compose exec ollama ollama list
~~~

CV_EMBEDDING_MODEL defaults to nomic-embed-text:latest; CV_EMBEDDING_TIMEOUT_SECONDS defaults to 120. Embeddings must have 768 dimensions. API and worker use OLLAMA_BASE_URL; model digest and CV content revision identify reusable vectors. Changing dimensions requires a separate schema migration.

Approve the job and save its weights, extract CV text, then use step 3 in Applied Jobs, or Semantic beside an individual CV. The approved job description supplies the query automatically; there are no semantic query/threshold inputs. Matching/close thresholds are 72%/60%; the unified CV overview retains requirement evidence. Latest per-CV results survive single/batch runs; unchanged completed CVs are excluded, failed CVs use explicit retries, and cancellation advances the queue. Analyze with AI is optional before matching; scoring generates missing summaries for selected candidates. Later uploads and changed summaries require an explicit new match.

Applied Jobs opens the first job directly and contains collection and Ranked candidates views. Start processing sends the sidebar model to POST /api/v1/cv-workflows/jobs/{job_id}; migration 0032 stores the current CV snapshot, source fingerprint, settings and stage state. The coordinator finishes all files in a phase through existing sub-batches of up to 100 before advancing successful IDs. AI summaries are required in this combined run; the existing standalone semantic API still supports extracted text directly. Only current matching/close CVs can score. Later uploads are excluded; saved valid work is reused and failed files can resume in a new run. GET on the job path returns active/recent runs, and POST /{run_id}/cancel stops its active child batches atomically. Explicit stage APIs reject dispatch during a workflow. Start requires approved content/weights, an available text model and no existing child batches. Runs snapshot admin limits and survive logout/restart.

Owner-only routes under /api/v1/cv-workspace/screening/jobs/{job_id} provide the workspace, POST /search (optional cv_ids and retry_failed; job query only), POST /search/{id}/cancel, POST /search/{id}/items/{item_id}/cancel, GET /shortlist, GET /files/{cv_id}/match, POST /score, GET /batches, POST /batches/{id}/cancel, GET /ranking, GET /ranking/export, GET /results/{item_id} and PATCH /files/{cv_id}/contact. Mutations require the existing authenticated session and X-Requested-With: NiyogAyna header. Candidate APIs never expose contacts, summaries, evidence or ranking data.

~~~bash
cd backend
python -m pytest tests/test_screening.py tests/test_cvs.py tests/test_cv_profiles.py tests/test_cv_failures.py tests/test_cv_phases.py tests/test_application_migration.py -q
cd ../frontend
npm test
npm run build
~~~

tests/manual_screening_check.py refuses any database except niyogayna_feature26_check. Mount tests at /checks with PYTHONPATH=/app; seed creates six fictional PDF/DOCX CVs with real native extraction. serve runs an isolated API/worker with real Ollama embeddings and a deterministic fictional scorer. exercise checks PostgreSQL queue concurrency, completion after logout, unmatched rejection, export and cascading deletion of its temporary job; verify checks saved vectors and ranked contacts. Live Gemini contact/scoring validation used fictional input only. Other providers/models and real-world scoring accuracy require further checks.

## Post-interview analysis

Analysis & reports combines app/modules/analysis_reports/analysis/, assessments/ and batches/interview_workflow.py. One action queues up to 100 eligible completed rounds or explicit interview_ids; all five steps run with saved sidebar model/admin limits. Current analysis/assessment snapshots are reused, failed steps continue to remaining steps, and assessment generation reports missing current CV matching/scoring or Q&A prerequisites. The first job is selected automatically; legacy /assessments and /interview-analysis routes resolve to /analysis-reports. Candidate comparison and printable/downloadable reports share the unified candidate summary. Existing individual APIs remain but reject active full-workflow reservations. No navigation starts work. Rebuild API, worker and frontend to apply migration 0032 and load the new coordinator loop.

Run python -m pytest tests/test_interview_analysis.py tests/test_interview_sessions.py tests/test_interview_transcripts.py tests/test_auth.py tests/test_diagrams.py -q for fictional API/workflow/privacy checks, then frontend npm test and the production build. tests/manual_interview_analysis_check.py requires the isolated PostgreSQL database niyogayna_module4_check and refuses other database names. It verifies populated upgrade 0020 to 0021, ORM equality, worker graph completion, cascade cleanup and empty downgrade/re-upgrade. It uses fictional records and model responses; run only on a fresh disposable database. Live model quality and browser visual interaction need separate validation.


Interviewer correction checks: include `tests/test_workspace_corrections.py` alongside post-interview/session/transcript/foundation tests, plus CV phases/screening and account/auth regressions. Migration 0022 introduced the explicit synthetic-interview flag; migration 0027 adds the current LLM generator queue. Dummy credentials are returned once by the synthetic CV generation API, never saved in plaintext or included in ZIP manifests. Current transcript generation accepts scored matching/close CVs and creates new fictional rounds without overwriting actual interviews.


Interviewer navigation: **Applied Jobs** replaces the CV Library label at `/cv-workspace`, with `/cv-library` bookmark aliases. Inside a job collection, **Generate dummy applications** opens its job-bound testing form; candidate accounts/passwords remain immediate-response-only and the CV count resets after submission. The separate Dummy Job Apply navigation entry is removed. **Interviews** exposes a job-bound **Generate synthetic interview transcripts** expander above scheduling. It fills selected existing scheduled sessions; Scoring & ranking has no generator. Candidate normal login opens `/candidate/jobs`; validated invitation return routes remain supported. Invitation meeting links default to `APPLICATION_BASE_URL` plus `/candidate/interviews`; legacy loopback links are normalized to that origin, while custom non-loopback meeting links remain editable. **Your sessions** defaults to Scheduled, includes active calls in that filter, switches to Completed and orders by creation newest first without a creation-date column.


### Combined Interviews workspace

Select a job in **Interviews**. With **Send invitation email** on, choose current scored matching/close CVs, review/edit their emails and provide one start time plus spacing for a batch. The appointment preview and queued email use the same per-candidate times. **Schedule & send invitations** calls the owner-scoped invitation API with `interval_minutes`; it commits both sessions and mail records before background delivery. Turn email off to select job candidate records and use atomic schedule-only bulk creation (including one candidate). Your sessions and linked Delivery history share the same job context. Scoring only links to this workspace.

Migration `0023_invitation_sessions` preserves previous invitations with a nullable room link; only new scheduling/sending creates sessions. Failed/uncertain mail does not remove sessions. Only failed mail with remaining attempts can retry; uncertain outcomes need mail-server review. Email cancellation leaves the scheduled room intact. Imported CV contact email cannot establish participant identity; an unlinked room stays inaccessible to candidate accounts until explicitly linked.

Use `tests/test_invitations.py`, `tests/test_interview_sessions.py`, `tests/test_workspace_corrections.py` and `tests/test_accounts.py` for isolated checks. `tests/manual_invitation_session_check.py` accepts only the disposable PostgreSQL database `niyogayna_invitation_check`; it verifies populated upgrade/downgrade preservation, ORM compatibility, per-session invitations, cascade cleanup and refusal to downgrade repeat invitations without email or LLM calls.


Repeat rounds use different appointment times for the same job/candidate; an exact duplicate appointment/email is rejected under the job lock. Migration `0024_repeat_interview_sessions` replaces invitation CV/version uniqueness with session uniqueness and cascades linked mail when a session is deleted. The session row Delete button requires confirmation; the owner-only DELETE route removes session-owned transcript/audio/reviews/analyses/mail, closes signaling and cleans the final candidate identity reference. It retains CVs, applications and accounts. Deleted-session 404 responses clear connected client captions and pending audio; offline caches clear when deletion is later detected. The top job picker scopes sessions, candidate-name search replaces the candidate dropdown, and session/candidate/JD readers scroll within 90vh.

## Assessment, comparison and reports

Open **Assessment & reports**, choose an owned job and a completed candidate round. The exact interview CV needs current semantic matching, saved current weighted CV scoring and completed current Q&A analysis. Optional claims, interview scoring and quality are included only when current; missing/outdated optional data is labelled. Consolidation is deterministic from saved evidence, does not make an extra LLM call and retains component scores separately. Strengths use >=75 ratings, verification gaps use <60/unassessed ratings, unexplored needs or non-supported CV claims. These rules describe review readiness, not hiring decisions.

Review the live preview, then use **Process** or **Process selected** in the job-based list. One snapshot per round persists under migration `0025_candidate_assessments`; fingerprints reject changed previews and mark saved snapshots stale. Updates replace that round's snapshot; assessment history is not implemented. Session deletion cascades assessments. Comparison supports every completed round with four current analyses and a current saved assessment. Select all includes repeated rounds for the same candidate rather than collapsing them. The listing exposes comparison_ready and assessment_source_hash; the comparison API enforces the same readiness rule. Mixed dummy/real rounds are labelled with a notice and differing models remain flagged as uncalibrated. One interview round per table row retains scores and full evidence, with date/time and session ID distinguishing repeated candidates. The UI uses POST `/analysis-reports/assessments/jobs/{id}/compare` with `{ "interview_ids": [...] }`; this authenticated read-only operation avoids query-URL limits and saves nothing. The legacy GET remains supported; the former assessment MCP tool has been replaced by the requirement advisor catalog below.

**Open printable report** provides standalone escaped HTML with print CSS, all findings and an evidence appendix. Use the browser Print/Save as PDF command, or **Download HTML**. This is the supported report format; no server PDF generator is used. Reports require a current saved assessment, are owner-only and no-store, and load no scripts/external assets. Live model interpretation and browser print QA remain unverified.

Run `python -m pytest tests/test_assessments.py -q` and frontend `npm test`/`npm run build`. `tests/manual_assessment_check.py` refuses every database except disposable PostgreSQL `niyogayna_module5_check`; it verifies populated 0024-to-0025 preservation, ORM equality, persistent assessments, comparison/report generation, per-round cascades and downgrade/re-upgrade without real files, model calls or emails.

## Read-only recruitment MCP

The single local stdio server now powers the Job Requirement Feasibility Advisor. Only the owned job's CVs with successfully extracted nonempty text are included, across all upload sources; no pool/source argument is accepted by the tools or request bodies. Its tools are `describe_applicant_pool`, `find_requirement_bottlenecks`, `simulate_requirement_changes` and `get_requirement_evidence`; the previous assessment/ranking tool set has been replaced. See [innovation.md](innovation.md) for evidence and simulation rules.

The web host uses an actual MCP client and LangGraph workflow to discover these tools and execute analysis; it has no direct calculation fallback. Each run forwards only the current interviewer's expiring session into its subprocess, not a shared CLI session or provider/database credentials. Every tool read rechecks ownership and the current snapshot through authenticated API endpoints. Independent clients use the same tools and calculator. Results remain read-only, bounded to ten criteria, 1,000 records, ten custom changes and ten evidence records per page; tool output is capped at 160,000 UTF-8 bytes and upstream reads at 3 MB/15 seconds. Custom changes retain at least one mandatory criterion and cannot change locked criteria; automatic suggestions remain single/pair changes. No SQL, arbitrary URLs or mutation operations are exposed.

CV citations are retained only when grounded in saved sources. Known identity names/contact patterns are redacted from external tool evidence; redaction is conservative rather than complete anonymisation. Counts describe the current saved pool and preserve unknowns and essential locks. An external host may send returned text to its model; use trusted clients and fictional data for demonstrations.
### Docker setup

Rebuild and start the application using `docker compose up --build -d --wait` after active interviews/queues have drained; this applies migrations through 0036. The backend image supplies the SDK, and `mcp_sessions` is a private named volume mounted only in the backend. No MCP TCP port or public endpoint is opened.

From the project directory, create a separate interviewer session interactively:

```bash
docker compose exec backend python -m app.integrations.recruitment_mcp --login
```

Enter the interviewer's email/password; no token is printed. The normal authentication API validates the account and stores only its token hash; the private file contains the bearer cookie with mode 0600 inside the Docker volume. The session uses `SESSION_HOURS` (default 8 hours). API ownership and expiry/revocation are checked on every tool read. Candidate/admin sessions cannot use the recruitment APIs. This is local stdio authentication, not a remotely exposed OAuth MCP service.

Launch from a stdio-capable client's configuration. Replace the compose path with your absolute path; escape Windows backslashes in JSON:

```json
{
  "mcpServers": {
    "niyogayna": {
      "command": "docker",
      "args": ["compose", "-f", "/absolute/path/NiyogAyna/compose.yaml", "exec", "-T", "backend", "python", "-m", "app.integrations.recruitment_mcp"]
    }
  }
}
```

Find a job ID in its Jobs detail URL. Use describe_applicant_pool with job_id, then pass its snapshot_hash to find_requirement_bottlenecks, simulate_requirement_changes or get_requirement_evidence. Docker must be running and accessible to the MCP client. `-T` keeps the connection free of terminal formatting. Do not put passwords or tokens in client JSON or source control. The default API origin is `http://127.0.0.1:8000` **inside the backend container**. To keep independent interviewer sessions, use different private files: pass `-e NIYOGAYNA_MCP_SESSION_FILE=/app/data/mcp_sessions/another.token` to both the login and client `docker compose exec` commands. Each process represents the interviewer authenticated by its chosen file, not whoever is signed into the browser.

An independent read-only host is also included. After login, run `docker compose exec -T backend python -m app.modules.jobs.feasibility.demo --job-id JOB_UUID`. It discovers the same catalog, invokes the same graph and prints structured counts plus the actual safe tool trace without saving a report. Optional repeated `--make-desirable CRITERION_ID` (at most two) and `--evidence CRITERION_ID` exercise simulation and paged source reads. See [the complete walkthrough](innovation.md#running-and-demonstrating-the-delivered-feature).

Re-run login after expiry. To revoke this MCP session and remove its private file:

```bash
docker compose exec backend python -m app.integrations.recruitment_mcp --logout
```

The login/logout commands mutate authentication sessions only; MCP tools remain GET-only. Browser logout revokes its own browser session, not this independently created MCP session. Account deletion or revocation of the MCP session prevents further reads. Files are secrets; restrict host/Docker access and protect backups.

For local Python development, install backend requirements and set `NIYOGAYNA_MCP_API_URL` to the trusted running application origin and `NIYOGAYNA_MCP_SESSION_FILE` to an absolute private path outside the repository. Run `python -m app.integrations.recruitment_mcp --login`, then configure the client to run the same module with the same environment and backend working directory. HTTP is for local/private testing; use HTTPS for remote application origins. The server does not run migrations or start an application itself.

Run `python -m pytest tests/test_recruitment_mcp.py tests/test_mcp_stdio.py tests/test_feasibility_evidence.py tests/test_feasibility_analysis.py -q` for protocol discovery/tool calls, owner/role/expiry guards, redaction, staleness and input/output limits with fictional records. SDK reference: [tools](https://py.sdk.modelcontextprotocol.io/servers/tools/), [stdio transport](https://py.sdk.modelcontextprotocol.io/run/) and [in-memory client testing](https://py.sdk.modelcontextprotocol.io/get-started/testing/).


## Office calendar and durable bulk reviews

Migration `0026_office_review_batches` adds `app/shared/scheduling` and `app/modules/analysis_reports/batches`. Run the normal Compose build/start command, or upgrade Alembic and restart backend/worker when using local Python. Admin `/admin/office-calendar` sets common office hours/lunch once, weekly holidays, weekday/date exceptions and dated holidays within a maintained range. Legacy `week` settings remain readable. Exceptions use `breaks: null` for fitting common breaks, `[]` for no breaks or an explicitly validated custom list. Closed days ignore unused breaks, avoiding inherited-lunch errors on weekly holidays. Rules default to disabled/anytime; supported timezones are Asia/Dhaka and UTC. Preview and scheduling APIs share allocation rules and optimistic versions. Rules affect new schedules only.

Interview analysis and Assessment & reports select a job, then show completed rounds with name search and status filters. Default Not analyzed; current results cannot requeue. Single/selected work uses persistent review batches capped at 100 rounds with 20 active batches globally; model dispatch respects existing analysis capacity. Failed/outdated rounds can retry after prerequisites are current. Cancelling a batch cancels only its corresponding active analysis run. Source changes while queued fail explicitly; saved assessment/report generation needs no extra model call.

Row messages and failed batch-item history are collapsed under Details/View issues. Interview analysis View opens a right-side drawer sized 70vw on desktop and 100vw at widths up to 800px, with independent scrolling, focus management, Escape/backdrop/Close controls and reduced-motion support. Closing clears the selected route and stops its detail polling. Your sessions supports DELETE `/interviews/sessions/bulk` with `{ "job_id": "...", "session_ids": [...] }`; the owner-scoped transaction validates the full selection before cascade deletion and closes each selected signaling room. Candidate accounts cannot use it. No new migration is needed for these UI/API changes.

Recognition failures now discard audio bytes automatically and retain a visible gap marker. Candidate browsers do not fetch/render transcripts and candidate transcript GETs return 403. Q&A accepts optional/null fields, retains strict supplied-evidence validation and saves an uncertain result for an empty transcript without calling a model. No-interview findings must cite representative saved text; recognition gaps are insufficient evidence.

Relevant isolated checks: `tests/test_office_reviews.py`, `tests/test_interview_transcripts.py`, `tests/test_interview_analysis.py`, `tests/test_interview_sessions.py`, `tests/test_invitations.py` and `tests/test_assessments.py`; frontend `npm test` and `npm run build`. Office slots reserve complete intervals within configured windows; existing cross-job appointment occupancy is not a resource calendar.

## LLM synthetic interview batches

Migration `0027_synthetic_transcripts` adds two tables for `app/modules/interviews/synthetic/service.py`, its router and worker. The serial worker runs alongside existing worker loops. Owner-only GET/POST `/api/v1/interviews/synthetic/jobs/{jobId}/transcripts` reads history or queues explicit `interview_ids`; POST `/{batchId}/cancel` cancels pending/running items without changing their scheduled sessions. GET `/interviews/synthetic/jobs/{jobId}/sessions` lists empty scheduled sessions linked to current scored matching/close CVs; the unused `dummy-scored` endpoint was removed. Existing nullable item.interview_id stores the selected target before generation, so no new migration is needed.

The Interviews expander (`frontend/src/features/interviews/schedule/SyntheticTranscripts.vue`) uses shared sidebar AI selection, admin-managed processing limits, questions (2-12), language and follow-ups. Select up to 50 sessions per batch; multiple scheduled rounds for one CV can be selected independently. At most 20 batches are active globally. Coverage, answer quality and CV consistency span 27 profiles. Wire schemas omit provider-incompatible array constraints; server validation enforces exchange counts and bounded output. Snapshots include JD/CV revisions and target session identity/time; appointment metadata is excluded from the model prompt. Source, ownership, empty-session and no-participant-activity guards run before inference and again under a session lock before save. Cancellation ignores late results and recovery respects remaining attempts.

Results add speaker-labelled text with estimated offsets to the selected existing session and mark it completed/synthetic, preserving its ID, candidate/account/CV links and scheduled time. Real join timestamps stay empty. Existing transcripts are never overwritten, and no new candidate or session is created. Pending/failed invitation delivery is cancelled; sent delivery history is retained. Sessions with participant activity, changed sources/times or deleted targets fail without replacement sessions. Old queued items without a target fail explicitly and can be cancelled/requeued using scheduled sessions. Synthetic records do not count as real attendance. Session deletion retains existing transcript/analysis cascades and clears generation history links; CV deletion removes items. Use fictional data: generated answers are not evidence of actual performance.

Admin Link records to accounts UI and its owner/account repair APIs were removed. Normal explicit application linking remains. Existing unlinked imports do not gain an account through inferred email matching. Run `tests/test_followup_corrections.py` with account/workspace/publishing/invitation/office checks; frontend tests exercise the visible generator, status list and common calendar editing.

## Admin processing limits

Migration `0030_processing_settings` adds a versioned singleton policy in `admin/models.py` and a timeout snapshot on `ai_jobs`. Admin-only GET/PUT `/api/v1/admin/processing-limits` validates integer seconds (5-600), attempts (1-5) and an optimistic concurrency version. The UI lives at `/admin/processing-limits`. `admin/service.py` supplies server-owned queue settings, falling back to AI_TIMEOUT_SECONDS/AI_MAX_ATTEMPTS until the first save. Interviewer schemas no longer accept those fields.

CV extraction/analysis, CV scoring, single/bulk interview analysis, synthetic transcript batches and AI/JD generation/retry snapshot limits at submission. Bulk review workers forward their saved policy to the analysis queue; old batches without limits use current defaults. AI/JD graphs pass the saved deadline into provider streaming. Existing requests keep their policy after an admin edit; explicit retries create a new processing request using the current policy. Existing AI rows receive a 120-second migration default. Embedding/STT/SMTP/publication and company-document infrastructure limits retain their separate configuration; these were not interviewer form inputs. Apply migrations with `alembic upgrade head` and rebuild/restart API, worker and frontend together.
