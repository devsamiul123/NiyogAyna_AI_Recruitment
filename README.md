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

1. Open **Jobs** and save a job title and description.
2. Open **Candidates**, select that job, and add a synthetic candidate such as `Sample Candidate` with `sample@example.com`.
3. Open **Interviews**, select that job and candidate, and save a date/time. This creates a database record; a video call is not included yet.
4. Open **Overview** to see the saved record counts.
5. Refresh any page or restart the services to confirm records persist.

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

The first command deletes all local jobs, candidates, and interviews.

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
| `backend/migrations/` | Versioned database changes. |
| `backend/tests/` | Foundation API and persistence checks. |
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
| GET / POST | `/api/v1/jobs` | List/create basic job records. |
| GET | `/api/v1/jobs/{id}` | Read a job. |
| GET / POST | `/api/v1/candidates` | List/create basic candidate records. |
| GET | `/api/v1/candidates/{id}` | Read a candidate. |
| GET / POST | `/api/v1/interviews` | List/create basic interview records. |
| GET | `/api/v1/interviews/{id}` | Read an interview. |

Lists accept `offset` and `limit` (default 50, maximum 100). Candidates and interviews support a `job_id` filter. Interview input must include a timezone, such as `2026-10-10T10:00:00+06:00`; the browser converts its local datetime to UTC. An interview's candidate must belong to its selected job. In this foundation, a candidate record belongs to one job.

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

Tests create temporary SQLite databases through the real Alembic migration. Production/Docker always uses PostgreSQL. SQLite checks do not replace a clean-machine Docker run.

For frontend development, start the Docker services first, then open a second terminal at the project root with Node.js 24 installed:

```bash
cd frontend
npm ci
npm run dev
```

Open the Vite URL shown in the terminal (normally http://localhost:5173). Vite forwards `/api` to `http://127.0.0.1:8000`. If you changed `BACKEND_PORT`, set `API_PROXY_TARGET` to that API URL before running Vite. Changes to Vue files reload automatically.

To check the frontend build:

```bash
npm run build
```

To inspect the current migration on Docker:

```bash
docker compose exec backend alembic current
```

## Current limits

- This local foundation has no authentication yet. Host ports bind to loopback; use only synthetic/sample records until access control is implemented in task 1.3.
- No AI keys or external candidate-data services are needed in task 1.2.
- Data is stored in the PostgreSQL named volume. The reset command deletes that volume.
- Dependency versions are pinned; commit `frontend/package-lock.json` with the source.
- If a port is already in use, change its value in `.env`, rerun the startup command, and use the new port.
- The clean-machine Docker run remains a delivery check for a machine with Docker installed.

## Verification for this delivery

- Eight backend API checks passed using temporary SQLite databases and the initial migration.
- Alembic found no differences between the migration and ORM models; PostgreSQL migration SQL generated successfully.
- The frontend production build passed and `npm audit` reported zero vulnerabilities.
- Compose YAML structure, Docker build file paths, and `<script setup>` usage were checked.
- Container startup was not executed because Docker is unavailable in the implementation workspace. The browser interaction check was blocked by an unavailable browser download. Verify both locally with the startup and usage steps above.

## Reference documentation

- [Vue `<script setup>`](https://vuejs.org/api/sfc-script-setup.html)
- [Docker Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/)
- [Alembic migrations](https://alembic.sqlalchemy.org/en/latest/tutorial.html)
