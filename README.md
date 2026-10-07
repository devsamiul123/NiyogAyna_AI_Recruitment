# NiyogAyna

An AI-assisted recruitment workspace, from job creation to hiring decisions.

Built with **Vue 3**, **FastAPI**, **LangGraph**, and **PostgreSQL**. Docker Compose runs the web app, API, background worker, and database.

## Available today

- Role-based access for administrators, interviewers, and candidates.
- Account management and basic job, candidate, and interview records.
- Admin company document library: PDF/DOCX upload, background processing, source-linked search, and deletion.
- Interviewer AI workspace with model selection, progress, and retries.

Structured job generation, CV screening, video interviews, scoring, and reports are planned. See [implementation progress](docs/progress.md) for exact scope.

## Quick start

Install Docker Desktop or Docker Engine with Compose v2, then open the project directory.

1. Copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell, or `cp .env.example .env` on Linux/macOS). Set your own `POSTGRES_PASSWORD`.
2. Build and start the services:

   ```bash
   docker compose up --build -d --wait
   ```

3. Create the first administrator; the command prompts for a password:

   ```bash
   docker compose exec backend python -m app.modules.auth.create_admin --email admin@example.com --name "Administrator"
   ```

Open the [application](http://localhost:8080) or [API documentation](http://localhost:8000/docs). Migrations run automatically at startup.

## Using the workspace

| Role | Workspace |
| --- | --- |
| Administrator | Manage staff/accounts and account links. Open **Company documents** to upload, search, retry, or delete company files. |
| Interviewer | Manage job/candidate/interview records, edit owned jobs, and use the AI workspace. |
| Candidate | Register publicly and manage your own profile. Job applications and interview participation are planned. |

Company documents support files up to **10 MB**. Scanned PDFs need OCR, which is not included. Search uses local keyword matching with page/paragraph references; document text is not automatically sent to an AI provider.

For AI requests, configure provider credentials in `.env`, or run Ollama locally with an installed model. Docker uses `http://host.docker.internal:11434`; local development uses `http://localhost:11434`.

## Development

Use Python 3.12+ and Node.js 24. Install backend requirements in a virtual environment, then run these commands from their respective folders:

```bash
# backend
python -m pip install -r requirements-dev.txt
python -m pytest -q

# frontend
npm ci
npm test
npm run build
```

See [development and testing](docs/development.md) for local servers, configuration, and focused checks.

## Security and storage

Access is enforced by the API. Sessions use HttpOnly cookies; uploads have bounded size, format checks, private storage, and isolated parsing. Files, database records, and logs persist in separate Docker volumes. Company documents belong to the company workspace and remain when their uploading admin is deleted.

Keep secrets out of Git. Exposed deployments require HTTPS and `SESSION_COOKIE_SECURE=true`. Malware scanning, OCR, multi-company tenancy, login throttling, and account recovery are not implemented. Use synthetic data for demonstrations.

## Project documentation

[Design and limits](docs/foundation.md) · [Progress](docs/progress.md) · [Work breakdown](docs/wbs.json) · [Development](docs/development.md)
