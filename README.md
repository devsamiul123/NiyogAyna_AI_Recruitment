# NiyogAyna

An AI-assisted recruitment workspace, from job creation to hiring decisions.

Built with **Vue 3**, **FastAPI**, **LangGraph**, and **PostgreSQL**. Docker Compose runs the web app, API, background worker, and database.

## Available today

- Role-based access for administrators, interviewers, and candidates.
- Account management and basic job, candidate, and interview records.
- Admin company document library: PDF/DOCX upload, background processing, source-linked search, and deletion.
- Jobs workspace: complete JD generation, missing/recommended information, manual title/body editing, repeatable regeneration, version history, separate score weights and publication approval.
- Blogger/Bluesky publishing with application links, candidate job browsing and private PDF CV submissions.

Bulk CV imports, CV screening, video interviews, scoring and reports are planned. See [implementation progress](docs/progress.md) for exact scope.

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
| Interviewer | Create/refine JDs, approve weights and use **Publish & applications** to open intake, publish and access owned applications/CVs. Manage candidate/interview records. |
| Candidate | Register/sign in, browse **Open jobs**, apply with a PDF CV, follow **My applications** and manage your profile. |

Company documents support files up to **10 MB**. Scanned PDFs need OCR, which is not included. Search uses local keyword matching with page/paragraph references. Job generation sends the requirements and retrieved excerpts to the selected provider; ordinary document processing stays local.

For job generation, configure provider credentials in `.env`, or run Ollama locally with an installed model. Docker uses `http://host.docker.internal:11434`; local development uses `http://localhost:11434`.

For publishing, configure the canonical `APPLICATION_BASE_URL` and Bluesky app-password or Blogger OAuth settings in `.env`. Blogger posts the full JD; Bluesky posts its title and application link. See [platform setup](docs/development.md#platform-configuration). Live publication requires valid platform permissions; automated checks use synthetic responses.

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

[Design and limits](docs/foundation.md) · [Progress](docs/progress.md) · [Work breakdown](docs/wbs.json) · [Development](docs/development.md) · [Model discovery](docs/model-discovery.md)
