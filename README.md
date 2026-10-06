# NiyogAyna

Agentic AI From Job Creation to Hiring Decision

## Project Overview

NiyogAyna is an AI-assisted recruitment system designed to support the hiring process from job description creation to candidate assessment. Its planned workflow uses retrieval-augmented generation (RAG) to create job descriptions from company information in PDF and DOCX files, then publish approved descriptions on an external job posting site. Candidates follow an application link to NiyogAyna, sign in or create an account, apply for the selected job, and upload their CV. The system is designed to compare candidates’ skills and experience with job requirements through semantic analysis, support interviews, and combine CV and interview findings to help recruiters make informed hiring decisions.

## Features

- Job requirement management
- CV upload and screening
- Candidate scoring and ranking
- Video interview
- Speech-to-text transcript
- Final hiring report

## Tech stack

- Python
- LangGraph
- FastAPI
- WebRTC
- Docker
- VueJS (Composition API)
- Nginx
- PostgreSQL
- SQLAlchemy
- Pydantic
- Alembic

Nginx serves the built Vue files, supports Vue Router page refreshes, and forwards `/api` requests to FastAPI. Both development and Docker use a same-origin API proxy, so no CORS configuration is needed.

## Setup Instructions

Install Docker Engine/Desktop with Docker Compose v2. Docker Desktop must be running. Python and Node.js are not required for the Docker setup. After extracting the archive, run the following commands in order.

### 1. Open the project directory

```bash
cd niyogayna
```

If you copied these files into your existing repository, open that repository root instead.

### 2. Create your local environment file

Linux/macOS/Git Bash:

```bash
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Set `POSTGRES_PASSWORD` in `.env` to your own local password. Keep `.env` out of Git.

### 3. Build and start all services

```bash
docker compose up --build -d --wait
```

This command builds the application images, starts PostgreSQL, applies migrations, starts FastAPI, and starts the AI worker and frontend after the API health check passes. No manual database creation is needed.

### 4. Check the services

```bash
docker compose ps
```

Open:

- Frontend: http://localhost:8080
- API documentation: http://localhost:8000/docs
- API readiness: http://localhost:8000/health/ready

### 5. Use the application

Create the first admin account from the running backend. The command prompts for a password (12–128 characters) and confirmation without echoing it:

```bash
docker compose exec backend python -m app.modules.auth.create_admin --email admin@example.com --name "Sample Admin"
```

Sign in at http://localhost:8080/login with the admin account. The **Admin panel** opens at `/admin`; choose **Interviewer** or **Admin**, enter the new account's name, email, and password, then create it. Only admins can open this panel or call its API. Creating another account keeps the current admin signed in. The panel lists all accounts and filters by role. **Delete user** opens a confirmation before permanently deleting that account and its linked database data. You cannot delete your current admin account.

Candidates register publicly at http://localhost:8080/register, also linked from the sign-in page. Registration always creates a candidate account; it cannot grant staff privileges. After registration, sign in with the new credentials. The terminal command creates admins only; the old `create_user` command has been removed.

Login accounts and job-linked candidate records are separate tables with explicit account links. New jobs belong to the interviewer who creates them. Existing records remain unassigned after migration. In the admin panel, use **Link records to accounts** to assign a job to its interviewer or a candidate record to its candidate account before relying on account deletion to remove those records. Linking a candidate record copies the account name/email; ownership is never inferred from matching email addresses. Sign out of the admin account and sign in with an interviewer account, then:

1. Open **Jobs** and save a job title and description. **Edit job** lets you change your own job's title and description; other interviewers cannot edit it.
2. Open **Candidates**, select that job, and add a synthetic candidate such as `Sample Candidate` with `sample@example.com`.
3. Open **Interviews**, select that job and candidate, and save a date/time. This creates a database record; a video call is not included yet.
4. Open **Overview** to see the saved record counts.
5. Refresh any page or restart the services to confirm records persist.

Interviewers can edit their name/email under **My profile**, but cannot delete their own account. Candidates open their account dashboard, where they can edit their name/email or delete their account after confirming their current password. Candidates cannot access hiring records through the UI or API. Interview participation is not implemented yet.

Deleting a candidate removes its linked candidate records, interviews, sessions, and any owned AI jobs/events. Deleting an interviewer through the admin panel removes its owned jobs and their candidate/interview records, its AI jobs/events, sessions, and account. Other candidate accounts and unrelated or unassigned records remain. Results from an AI call that finishes after its account was deleted are discarded. Requests already sent to a provider cannot be recalled. CV upload/file storage is not implemented yet, so uploaded-file cleanup remains future work.

### AI workspace

Sign in as an interviewer and open **AI workspace** at `/ai`. Choose a configured provider and a model, enter a synthetic/sample prompt, then select **Run request**. The API immediately queues a database job; the separate worker runs it while other pages remain usable. The page shows workflow stages, attempt counts, retry times, a timestamped event history, and the completed response. Progress percentages describe workflow stages, not generated token counts. Recent requests survive page refreshes. The worker records a heartbeat every five seconds; after 30 seconds without one, the page reports that processing is unavailable and continues checking for reconnection.

An earlier standalone-worker model-loading failure could leave requests queued at 0%. The API, worker, CLI, and migrations now register the same ORM models. Apply the latest migration and restart both API and worker; on Docker, run `docker compose up --build -d --wait`. Outside Docker, run `alembic upgrade head` from `backend`, then restart both processes with the same database configuration. Existing queued requests can then be claimed. While a model is generating, stage progress remains at 35% until a response or timeout occurs.

To use a local model, install [Ollama](https://ollama.com/) and download a model, for example [Gemma 3 1B](https://ollama.com/library/gemma3:1b):

```bash
ollama pull gemma3:1b
```

Keep Ollama running. Docker connects through `OLLAMA_BASE_URL=http://host.docker.internal:11434`; a backend outside Docker should use `http://localhost:11434`. If Docker cannot connect, configure Ollama's `OLLAMA_HOST` to an interface reachable from Docker and restart it, following the [Ollama environment instructions](https://docs.ollama.com/faq). For local-only operation, set `OLLAMA_NO_CLOUD=1` in Ollama's environment and restart it. The picker excludes cloud-tagged/remote Ollama models. Application calls go through the backend; browser CORS changes are not required.

For cloud providers, add your account credentials to `.env`, then rebuild/restart the services. Gemini, Mistral, Groq, OpenRouter, and Cloudflare Workers AI are supported. Cloudflare needs both a token and account ID. Keys remain on the server; missing credentials disable a provider in the picker. Model lists are fetched from provider APIs and refreshed on demand. OpenRouter lists only models reporting zero prompt/completion/request pricing. Other catalogs do not establish whether a particular model is free for your account; use a free-tier account and check its model access, limits, and billing settings. Free access is subject to quotas and provider changes; see [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing), [Mistral free-mode setup](https://docs.mistral.ai/getting-started/quickstarts/studio/activate-and-generate-api-key), [Groq limits](https://console.groq.com/docs/rate-limits), [OpenRouter model pricing](https://openrouter.ai/docs/api/api-reference/models/get-models), and [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/).

The graph prepares the prompt, generates text, validates the response, and either completes or takes a retry/failure branch. Timeouts, connection failures, selected server errors, rate limits, and empty responses retry automatically with exponential backoff and jitter, up to `AI_MAX_ATTEMPTS`. `Retry-After` is honored; waits beyond `AI_RETRY_MAX_SECONDS` require a later manual retry. Rejected credentials and invalid/unavailable models fail immediately. A failed request exposes **Retry request**, which resets its attempt budget. Starting one worker service is supported; on worker restart, interrupted jobs become failed and can be retried. Queued jobs remain queued and completed results remain saved.

This is a general text workflow foundation; it does not implement CV scoring, interview analysis, or candidate reports.

### AI data handling

The selected cloud provider receives the prompt and model request settings. Local-only Ollama receives the prompt on the configured local server. No CVs or interview media are sent automatically. Prompts and generated responses are stored in the application database and protected by interviewer role and job ownership. Use synthetic data for demonstrations. Provider retention/training policies depend on the provider and account plan. LangSmith tracing is explicitly disabled for workflow runs.

### 6. View logs when needed

```bash
docker compose logs -f backend worker frontend db
```

Press `Ctrl+C` to stop following logs. The containers continue running.

Structured operation logs are stored as JSON Lines in `/app/logs/api.jsonl`, `/app/logs/worker.jsonl`, and `/app/logs/admin_cli.jsonl` on the `app_logs` volume. Each line has a UTC timestamp, level, tag, and event; relevant lines add a request/job ID, route template, status, attempt, error code, or duration. Tags include `HTTP`, `AUTH`, `ACCOUNT`, `AI_MODEL`, `WORKFLOW`, and `SYSTEM`. Files rotate at 5 MB with three backups. Logs omit prompts, responses, credentials, emails, raw model input, query strings, and raw provider errors. Request IDs are also returned in `X-Request-ID`.

To inspect the structured worker log:

```bash
docker compose exec worker tail -n 50 /app/logs/worker.jsonl
```

Outside Docker, logs default to `backend/logs` when running from `backend`. Log paths are excluded from Git and the Docker build context.

### 7. Stop the application and keep data

```bash
docker compose down
```

### 8. Start again with existing data

```bash
docker compose up -d --wait
```

### 9. Rebuild after changing code

```bash
docker compose up --build -d --wait
```

### 10. Reset the local database when needed

The first command deletes all local jobs, candidates, interviews, accounts, sessions, AI requests/results, and application logs.

```bash
docker compose down -v
docker compose up --build -d --wait
```

## Environment variables

| Variable | Default/example | Purpose |
| --- | --- | --- |
| `POSTGRES_DB` | `niyogayna` | Database name. |
| `POSTGRES_USER` | `niyogayna` | Local database user. |
| `POSTGRES_PASSWORD` | Set in `.env` | Required database password. |
| `FRONTEND_PORT` | `8080` | Frontend port on the host. |
| `BACKEND_PORT` | `8000` | API/docs port on the host. |
| `SESSION_HOURS` | `8` | Session lifetime in hours (1–168). |
| `SESSION_COOKIE_SECURE` | `false` | Local HTTP exception; set `true` when serving through HTTPS. |
| `OLLAMA_BASE_URL` | `http://host.docker.internal:11434` | Host Ollama URL for Docker; use localhost outside Docker. |
| `GEMINI_API_KEY`, `MISTRAL_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY` | Empty | Optional server-only cloud credentials. |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | Empty | Optional Workers AI credentials. |
| `AI_TIMEOUT_SECONDS` | `120` | Total generation attempt deadline (5–600 seconds), including discovery. |
| `AI_MAX_ATTEMPTS` | `3` | Automatic attempt budget (1–5), including the first call. |
| `AI_RETRY_BASE_SECONDS`, `AI_RETRY_MAX_SECONDS` | `2`, `120` | Initial backoff and maximum automatic wait. |
| `AI_WORKER_CONCURRENCY` | `2` | Concurrent requests in the single worker service (1–8). |
| `AI_MAX_PENDING_JOBS` | `50` | Queue admission threshold for active requests. |
| `LOG_DIR` | `logs` outside Docker | Structured log directory; Compose uses `/app/logs`. |

Compose sets the backend database host to `db`. Credentials are assembled into a database URL without manual URL escaping. For a backend running outside Docker, `DATABASE_URL` can override the connection, for example `postgresql+psycopg://user:password@localhost:5432/niyogayna`. URL-encode reserved characters when writing `DATABASE_URL` manually. Never commit real credentials.

The database volume retains its initial credentials. Changing `.env` does not change an existing PostgreSQL user's password. Use the original credentials, change the database password explicitly, or reset the volume if you want to delete the local data.

## Project structure

| Path | Responsibility |
| --- | --- |
| `backend/app/main.py` | FastAPI app, health checks, and safe validation/database errors. |
| `backend/app/api/` | API router registration under `/api/v1`. |
| `backend/app/core/` | Environment configuration. |
| `backend/app/db/` | ORM base and database sessions. |
| `backend/app/modules/jobs/` | Job model, request/response schemas, and routes. |
| `backend/app/modules/candidates/` | Candidate model, schemas, and routes. |
| `backend/app/modules/interviews/` | Interview model, schemas, and routes. |
| `backend/app/modules/auth/` | Account provisioning, password hashing, session cookies, and role checks. |
| `backend/app/modules/admin/` | Admin-only account listing, staff creation, deletion, and record assignment. |
| `backend/app/modules/ai/` | Persistent AI jobs, events, ownership checks, and queue API. |
| `backend/app/workflows/` | LangGraph shared state, graph nodes/branches, and async worker. |
| `backend/app/integrations/` | Async provider HTTP adapters and model discovery. |
| `backend/migrations/` | Versioned database changes. |
| `backend/tests/` | API, access, registration, and migration checks. |
| `frontend/src/features/` | Page components grouped by feature. |
| `frontend/src/components/` | Shared UI components. |
| `frontend/src/composables/` | Reusable Composition API logic. |
| `frontend/src/services/` | API requests. |
| `frontend/src/router/` | Frontend routing. |
| `frontend/src/styles.css` | Shared responsive styling. |
| `docs/` | Project documentation. |
| `AGENTS.md` | Project coding preferences, including mandatory `<script setup>`. |

Workflows and integrations are separate from API modules. Add future feature folders as their tasks begin.

## API routes

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health/live` | Process health. |
| GET | `/health/ready` | Database connectivity. |
| POST | `/api/v1/auth/login` | Sign in with email and password. |
| POST | `/api/v1/auth/register` | Public candidate account registration; no role input accepted. |
| POST | `/api/v1/auth/logout` | Revoke the current session. |
| GET | `/api/v1/auth/me` | Read the signed-in account. |
| PATCH | `/api/v1/auth/me` | Edit the signed-in account's name/email. |
| DELETE | `/api/v1/auth/me` | Candidate-only self-deletion with current password. |
| GET / POST | `/api/v1/admin/users` | List all accounts; create admin/interviewer accounts. |
| DELETE | `/api/v1/admin/users/{id}` | Delete another account and its linked database records. |
| GET | `/api/v1/admin/jobs` | List jobs for account assignment. |
| PATCH | `/api/v1/admin/jobs/{id}/owner` | Assign/unassign an interviewer owner. |
| GET | `/api/v1/admin/candidates` | List candidate records for account assignment. |
| PATCH | `/api/v1/admin/candidates/{id}/account` | Link/unlink a candidate account. |
| GET | `/api/v1/ai/providers` | Provider configuration status; interviewer only. |
| GET | `/api/v1/ai/worker-status` | Read the worker heartbeat and availability. |
| GET | `/api/v1/ai/models?provider=ollama` | Discover models; `refresh=true` refreshes discovery. |
| GET / POST | `/api/v1/ai/jobs` | List owned requests or enqueue a request (202). |
| GET | `/api/v1/ai/jobs/{id}` | Read an owned request's progress/result. |
| GET | `/api/v1/ai/jobs/{id}/events` | Read its timestamped progress history. |
| POST | `/api/v1/ai/jobs/{id}/retry` | Requeue an owned failed request (202). |
| GET / POST | `/api/v1/jobs` | List/create basic job records. |
| GET | `/api/v1/jobs/{id}` | Read a job. |
| PATCH | `/api/v1/jobs/{id}` | Update a job's title/description; owner only. |
| GET / POST | `/api/v1/candidates` | List/create basic candidate records. |
| GET | `/api/v1/candidates/{id}` | Read a candidate. |
| GET / POST | `/api/v1/interviews` | List/create basic interview records. |
| GET | `/api/v1/interviews/{id}` | Read an interview. |

Lists accept `offset` and `limit` (default 50, maximum 100). Candidates and interviews support a `job_id` filter. Interview input must include a timezone, such as `2026-10-10T10:00:00+06:00`; the browser converts its local datetime to UTC. An interview's candidate must belong to its selected job. In this foundation, a candidate record belongs to one job.

Hiring routes require an interviewer session. Authentication uses an HttpOnly, SameSite=Strict cookie scoped to `/api`; mutation requests require `X-Requested-With: NiyogAyna`, which the frontend sends automatically. Cross-origin CORS access is disabled. Passwords use salted scrypt hashes, and only hashes of session tokens are stored. Logout revokes the server session; login rotates the current browser session. All API responses use `Cache-Control: no-store`.

Future scoring, ranking, assessment, and report routes must be registered on the protected router in `backend/app/api/router.py`. Candidate participation routes will need separate authorization when implemented.

## Development and checks

For the backend API tests, use Python 3.12 from the project root:

```bash
cd backend
python -m venv .venv
```

Activate the environment on Linux/macOS:

```bash
source .venv/bin/activate
```

Or on Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Then run:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

These are reusable automated tests for anyone working on the project, including you. Run them after code changes to catch regressions. A nonzero exit code or `FAILED` means a check needs attention; `passed` means the assertions succeeded. Docker and a running API are not needed for either test suite.

Backend tests create temporary SQLite databases, run real Alembic migrations, and call FastAPI in-process. Their fixture in `backend/tests/conftest.py` uses sample accounts and overrides the database connection, so tests do not create users in your application database. `test_foundation.py` checks record workflows; `test_auth.py` checks login, sessions, access boundaries, and the admin terminal command; `test_registration.py` checks public registration, admin permissions, staff creation, and upgrade preservation. SQLite checks do not replace a PostgreSQL/Docker run.

`test_ai.py` uses simulated provider HTTP responses to check all six adapters, free-model filtering, safe errors, queue persistence, progress, retries, ownership, API responsiveness during a model wait, and log privacy. `test_graph.py` runs the real compiled LangGraph and checks shared state, `Retry-After`, and total deadlines. These tests do not require cloud API keys or a running Ollama server.

`test_accounts.py` checks profile editing, role restrictions, explicit legacy-record assignment, deletion of linked records while preserving unrelated data, deletion during AI generation, heartbeat expiry, and a worker started in a fresh process without importing the API.

To check a real local Ollama call from `backend`, keep Ollama running and use a model already installed on your machine:

```bash
python tests/manual_ollama_check.py --model qwen2.5:0.5b
```

Replace the model name with your installed model; `--url http://localhost:11434` is optional. This reusable check runs migrations, the queue API, a separate worker process, the real LangGraph, and Ollama against a temporary database with synthetic data. It prints the final status, progress, stages, and response, then removes its temporary database/logs. It does not modify application accounts or requests. A nonzero exit means the live check failed.

To run only registration/admin tests from `backend`:

```bash
python -m pytest tests/test_registration.py -q
```

On Windows PowerShell, activation is optional. If script execution is disabled, run the environment directly from `backend`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

For a backend outside Docker, run `alembic upgrade head`, then `python -m app.modules.auth.create_admin --email admin@example.com --name "Sample Admin"`. Credentials are entered at the prompt; no default accounts are created. Existing installations should rebuild using `docker compose up --build -d --wait`; startup applies the new migration and preserves existing accounts and sessions.

To run the AI worker outside Docker, open a separate terminal in `backend`, activate the same environment, set the same database/provider variables, and run `python -m app.workflows.worker`. The worker and API must use the same database. Use one worker process.

For frontend development, start the Docker services first, then open a second terminal at the project root with Node.js 24 installed:

```bash
cd frontend
npm ci
npm run dev
```

Open the Vite URL shown in the terminal (normally http://localhost:5173). Vite forwards `/api` to `http://127.0.0.1:8000`. If you changed `BACKEND_PORT`, set `API_PROXY_TARGET` to that API URL before running Vite. Changes to Vue files reload automatically.

To run frontend tests and check the build from `frontend` (run `npm ci` first if dependencies are missing):

```bash
npm test
npm run build
```

`frontend/tests/auth.test.js` checks role redirects and session handling. `frontend/tests/registration.test.js` checks registration payloads, password confirmation, role restrictions, and account-creation errors. These use Node's built-in test runner with mocked network requests; they do not open a browser or modify real accounts. On PowerShell with script execution disabled, use `npm.cmd ci`, `npm.cmd test`, and `npm.cmd run build`. To run one frontend test file:

```bash
node --test tests/registration.test.js
```

`frontend/tests/ai.test.js` checks automatic status polling, worker availability, reconnection after an outage, retry actions, stale model responses, and stopping polling on unmount. `frontend/tests/profile.test.js` checks profile updates, password-confirmed deletion, preservation of the session after failed deletion, and handling of expired sessions during updates.

To inspect the current migration on Docker:

```bash
docker compose exec backend alembic current
```

## Current limits

- Host ports bind to loopback. Local HTTP uses non-Secure cookies; exposed deployments require HTTPS and `SESSION_COOKIE_SECURE=true`. Use synthetic/sample records for demonstrations.
- Accounts have admin, interviewer, or candidate roles. Admins manage all accounts and explicit record links; candidates register publicly. Interview participation, email verification, account recovery, and login throttling are not implemented.
- Ollama needs a running host server and a downloaded model. A real local Ollama call passed; live cloud-provider calls remain unverified and need account credentials/quota.
- The worker uses one process with bounded concurrent jobs. Graph state is persisted as job status/results/events, without a LangGraph checkpoint or distributed worker coordination. Interrupted calls require manual retry after worker restart.
- AI outputs are plain text with a 1,024-token request limit. This foundation has no token streaming, CV analysis, scoring, or reports.
- Data is stored in the PostgreSQL named volume; structured logs use a separate named volume. The reset command deletes both.
- Dependency versions are pinned; commit `frontend/package-lock.json` with the source.
- If a port is already in use, change its value in `.env`, rerun the startup command, and use the new port.
- The clean-machine Docker run remains a delivery check for a machine with Docker installed.

## Verification for this delivery

- The full backend suite passed 76 tests using temporary SQLite databases, real Alembic migrations, the compiled LangGraph, and simulated provider responses. An additional regression test passed for deleting an account during AI generation and discarding its response.
- Alembic found no differences between the migrations and ORM models.
- 17 frontend tests passed, covering access, registration, profile editing/deletion, sessions, worker availability, AI polling, reconnection, model-selection races, and retry actions.
- A real local Ollama `qwen2.5:0.5b` request passed through the API queue, a separate worker process, and LangGraph, reaching 100% in one attempt and returning a response.
- The frontend production build and backend dependency compatibility check passed.
- Verification used Python 3.14 and Node.js 24. Docker's Python 3.12 runtime remains unverified.
- Docker/PostgreSQL startup and browser interaction were not executed. Docker is unavailable in the implementation workspace; verify locally with the startup and usage steps above.

## Reference documentation

- [Vue `<script setup>`](https://vuejs.org/api/sfc-script-setup.html)
- [Docker Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/)
- [Alembic migrations](https://alembic.sqlalchemy.org/en/latest/tutorial.html)
