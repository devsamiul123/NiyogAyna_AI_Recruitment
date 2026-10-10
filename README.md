# NiyogAyna

An AI-assisted recruitment workspace for job creation, CV screening and interview invitations.

Built with **Vue 3**, **FastAPI**, **LangGraph**, and **PostgreSQL with pgvector**. Docker Compose runs the web app, API, background worker, and database.

## Available today

- Role-based access for administrators, interviewers, and candidates.
- Account management and basic job, candidate, and interview records.
- Admin company document library: PDF/DOCX upload, background processing, source-linked search, and deletion.
- Jobs workspace: complete JD generation, missing/recommended information, manual title/body editing, repeatable regeneration, version history, separate score weights and publication approval.
- Blogger/Bluesky publishing with application links, candidate job browsing and private PDF/DOCX CV submissions.
- Job-linked CV Library: bulk uploads, native text extraction, OCR, optional AI summaries, background progress, retries and cancellation.
- Synthetic PDF/DOCX CV generation with configurable content, image-based files and an optional shared demo email.
- Semantic matching against approved JDs, evidence-based weighted scoring, candidate rankings, reviewed contacts and CSV export.
- Interview invitation emails with individual recipient email editing, scheduling, HTTP/HTTPS interview links and delivery history.
- Admin previews and downloads of existing LangGraph workflow diagrams using Mermaid.

Video/audio interviews, transcription, interview decision scoring and hiring reports are planned. See [implementation progress](docs/progress.md) for exact scope.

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
| Administrator | Manage staff/accounts and account links. Use **Company documents** for company files and **Workflow diagrams** to view and download Mermaid graphs. |
| Interviewer | Create/refine JDs, approve weights and publish jobs. Collect/process CVs in **CV Library**, generate **Synthetic CVs**, then use **Scoring & ranking** to review results, edit recipient emails and send interview invitations. Manage candidate/interview records. |
| Candidate | Register/sign in, browse **Open jobs**, apply with a PDF/DOCX CV, follow **My applications** and manage your profile. |

Company documents support files up to **10 MB**. Company-document processing does not include OCR for scanned PDFs. Search uses local keyword matching with page/paragraph references. Job generation sends the requirements and retrieved excerpts to the selected provider; ordinary document processing stays local.

For job generation, configure provider credentials in `.env`, or run Ollama locally with an installed model. Docker uses `http://host.docker.internal:11434`; local development uses `http://localhost:11434`.

CV uploads support PDF/DOCX files up to **10 MB** each, with up to **50 files / 100 MB** per bulk upload. CV text extraction includes Tesseract OCR; the Docker image supplies English and Bengali language data. Uploading stores files; **Extract text**, **Analyze with AI** and **Semantic** are explicit actions. Synthetic generation creates 1–50 CVs per request and does not create candidate accounts.

For semantic matching, install the embedding model on the Ollama host:

```bash
ollama pull nomic-embed-text
```

Keep `CV_EMBEDDING_MODEL=nomic-embed-text:latest` unless you configure another compatible 768-dimensional model. Approve the job and save its score weights, extract CV text, then run **Semantic** in CV Library. Use **Scoring & ranking** to score current matching/close candidates with the selected AI provider and review the evidence. AI summaries before matching are optional. See [screening setup](docs/development.md#semantic-search-and-scoring).

For publishing, configure the canonical `APPLICATION_BASE_URL` and Bluesky app-password or Blogger OAuth settings in `.env`. Blogger posts the full JD; Bluesky posts its title and application link. See [platform setup](docs/development.md#platform-configuration). Live publication requires valid platform permissions; automated checks use synthetic responses.

## Interview invitation email setup

Set your mail provider's outgoing SMTP settings in `.env`:

| Variable | Value |
| --- | --- |
| `SMTP_HOST` | SMTP hostname, without `http://` or `https://`. |
| `SMTP_PORT` | Provider's SMTP port: commonly `587` for STARTTLS or `465` for SSL. |
| `SMTP_SECURITY` | `starttls` for port 587 or `ssl` for port 465, matching the provider's settings. |
| `SMTP_USERNAME` | SMTP login, often the full mailbox address; leave blank only if authentication is unnecessary. |
| `SMTP_PASSWORD` | Mailbox or app password required by the provider; set together with the username. |
| `SMTP_FROM_EMAIL` | Valid sender address permitted by the mail provider. |
| `SMTP_TIMEOUT_SECONDS` | Socket timeout in seconds; default `20`. |

After changing configuration, reload the API and worker:

```bash
docker compose up -d backend worker
```

In **Scoring & ranking**, select scored candidates, use each CV's **Edit email** control if needed, save the recipient address, set a future interview time and an HTTP or HTTPS interview link, then confirm the review before sending. Open email edits must be saved or cancelled first. For a demo on the same PC, the link can be `http://localhost:8080/candidate`. Email edits update saved contact details; they do not rewrite the original CV file.

The worker sends one email per selected CV, including when synthetic CVs share a demo inbox. **Sent** means SMTP acceptance, not confirmed inbox delivery. Failed invitations support bounded manual retries; uncertain delivery requires mail-server review. Live SMTP authentication and inbox delivery remain unverified by project tests.

## Development

Use Python 3.12 (the tested Docker runtime) and Node.js 24. Local PostgreSQL must have pgvector installed before migrations; Compose builds it into the database image. Install backend requirements in a virtual environment, then run these commands from their respective folders:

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

Keep secrets out of Git. Exposed deployments require HTTPS and `SESSION_COOKIE_SECURE=true`. Malware scanning, multi-company tenancy, login throttling, and account recovery are not implemented. Use synthetic data for demonstrations.

## Project documentation

[Design and limits](docs/foundation.md) · [Progress](docs/progress.md) · [Work breakdown](docs/wbs.json) · [Development](docs/development.md) · [Model discovery](docs/model-discovery.md)
