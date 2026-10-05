# NiyogAyna

Agentic AI Insights From CV To Hiring Decision

## Project Overview

NiyogAyna is an AI-assisted recruitment system that helps recruiters evaluate candidates throughout the hiring process. Unlike traditional applicant tracking systems that rely mainly on keyword matching, it uses semantic analysis to compare candidates’ skills and experience with job requirements. It also supports candidate interviews and combines the results to help recruiters identify the best-matched candidates.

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

This command builds both application images, starts PostgreSQL, applies the migration, starts FastAPI, and then starts the frontend after the API health check passes. No manual database creation is needed.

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

Sign in at http://localhost:8080/login with the admin account. The **Admin panel** opens at `/admin`; choose **Interviewer** or **Admin**, enter the new account's name, email, and password, then create it. Only admins can open this panel or call its API. Creating another account keeps the current admin signed in. Admin accounts manage staff accounts; interviewer accounts use the hiring workspace.

Candidates register publicly at http://localhost:8080/register, also linked from the sign-in page. Registration always creates a candidate account; it cannot grant staff privileges. After registration, sign in with the new credentials. The terminal command creates admins only; the old `create_user` command has been removed.

Login accounts are stored separately from job-linked candidate records. Sign out of the admin account and sign in with an interviewer account, then:

1. Open **Jobs** and save a job title and description.
2. Open **Candidates**, select that job, and add a synthetic candidate such as `Sample Candidate` with `sample@example.com`.
3. Open **Interviews**, select that job and candidate, and save a date/time. This creates a database record; a video call is not included yet.
4. Open **Overview** to see the saved record counts.
5. Refresh any page or restart the services to confirm records persist.

Use **Sign out** to end the current session. Candidate accounts open their own account page and cannot access hiring records through the UI or API. Interview participation is not implemented yet.

### 6. View logs when needed

```bash
docker compose logs -f backend frontend db
```

Press `Ctrl+C` to stop following logs. The containers continue running.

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

The first command deletes all local jobs, candidates, interviews, accounts, and sessions.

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
| `backend/app/modules/admin/` | Admin-only staff account listing and creation. |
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

Add future backend modules and frontend feature folders as their WBS tasks begin. Keep workflows/integrations separate when task 1.4 introduces them. Avoid empty feature implementations for now.

## API routes

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health/live` | Process health. |
| GET | `/health/ready` | Database connectivity. |
| POST | `/api/v1/auth/login` | Sign in with email and password. |
| POST | `/api/v1/auth/register` | Public candidate account registration; no role input accepted. |
| POST | `/api/v1/auth/logout` | Revoke the current session. |
| GET | `/api/v1/auth/me` | Read the signed-in account. |
| GET / POST | `/api/v1/admin/users` | Admin-only listing/creation of admin and interviewer accounts. |
| GET / POST | `/api/v1/jobs` | List/create basic job records. |
| GET | `/api/v1/jobs/{id}` | Read a job. |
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

To inspect the current migration on Docker:

```bash
docker compose exec backend alembic current
```

## Current limits

- Host ports bind to loopback. Local HTTP uses non-Secure cookies; exposed deployments require HTTPS and `SESSION_COOKIE_SECURE=true`. Use synthetic/sample records for demonstrations.
- Accounts have admin, interviewer, or candidate roles. Admins manage staff; candidates register publicly and get an account page. Interview participation, email verification, account recovery, and login throttling are not implemented.
- No AI keys or external candidate-data services are needed in task 1.2.
- Data is stored in the PostgreSQL named volume. The reset command deletes that volume.
- Dependency versions are pinned; commit `frontend/package-lock.json` with the source.
- If a port is already in use, change its value in `.env`, rerun the startup command, and use the new port.
- The clean-machine Docker run remains a delivery check for a machine with Docker installed.

## Verification for this delivery

- Backend API access, registration, admin, and regression checks passed using temporary SQLite databases and all Alembic migrations; upgrade checks preserved existing accounts and sessions.
- Alembic found no differences between the migrations and ORM models.
- Frontend tests cover role redirects, registration payloads, return paths, session restoration, logout failures, and expired-session handling.
- The frontend production build passed and `npm audit` reported zero vulnerabilities.
- Verification used Python 3.14 and Node.js 24. Docker's Python 3.12 runtime remains unverified.
- Docker/PostgreSQL startup and browser interaction were not executed. Docker is unavailable in the implementation workspace; verify locally with the startup and usage steps above.

## Reference documentation

- [Vue `<script setup>`](https://vuejs.org/api/sfc-script-setup.html)
- [Docker Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/)
- [Alembic migrations](https://alembic.sqlalchemy.org/en/latest/tutorial.html)
