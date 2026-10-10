# NiyogAyna

An AI-assisted recruitment workspace for job creation, CV screening, interview invitations and live interviews.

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
- Private interview rooms with video/audio, reconnect controls, consented local transcription and optional face-reference matching with an interviewer profile.
- Admin previews and downloads of existing LangGraph workflow diagrams using Mermaid.

Interview decision scoring and hiring reports are planned. See [implementation progress](docs/progress.md) for exact scope.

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
| Interviewer | Create/refine JDs, approve weights and publish jobs. Collect/process CVs in **CV Library**, generate **Synthetic CVs**, then use **Scoring & ranking** to review results, edit recipient emails and send interview invitations. Schedule sessions in **Interviews** and conduct calls with saved transcripts. |
| Candidate | Register/sign in, browse **Open jobs**, apply with a PDF/DOCX CV, follow **My applications**, join assigned **Interviews** and manage your profile. |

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

## Running a local interview

1. Schedule a session in **Interviews** for a job and candidate. The candidate record must have an explicitly linked candidate account; normal job applications create this link. Imported or synthetic CVs do not create accounts. An optional CV selection supplies the profile; only select an imported CV you have confirmed belongs to that candidate.
2. Open the room as the interviewer, then sign in as the linked candidate in another browser or a private window. Two ordinary tabs share one login cookie. Invitation emails and scheduled session records are separate; use the saved room URL as the invitation link.
3. Both participants choose **Join call** and allow microphone/camera access. Audio-only joining is available. The interviewer starts after both participants join and the call connects, and ends the session when finished.
4. Each participant can consent to transcription. Capture starts only after both consent and the interview starts. Saved, speaker-labeled turns reopen in the room. Failed transcription and interrupted uploads offer retries; failed/unsent audio can be discarded.

Use `http://localhost:8080` on the same PC. Device capture requires localhost or HTTPS; a plain HTTP LAN hostname/IP will not permit it in normal browsers. `WEBRTC_ICE_SERVERS=[]` works for the same-PC demo; other networks may need your own STUN/TURN configuration. Signaling supports one API process. Reloading or leaving stops devices; rejoin/reconnect controls recover the call.

The worker performs speech recognition locally with faster-whisper on CPU. `INTERVIEW_TRANSCRIPTION_MODEL` selects `tiny`, `base` (default) or `small`. Prepare weights before an offline demonstration:

```bash
docker compose exec worker python -m app.modules.interviews.speech
```

Weights are cached in the `speech_models` Docker volume; initial download needs internet access. Faster hardware helps live transcription keep up. Accents, overlap and short chunk boundaries can reduce accuracy; review the transcript. Raw audio is removed after successful processing, including silence; failed audio remains until retry succeeds, explicit deletion or linked record deletion. Unsent browser audio remains in IndexedDB until uploaded or discarded.

Optional identity matching requires the candidate’s explicit enrollment consent in the room. Face images remain in browser memory; only a 256-value descriptor is sent to the server and stored encrypted in the database. The separate `interview_identity` volume stores an automatically generated private encryption key. References expire after 30 days; the worker deletes expired references within its next retention pass (normally one minute). Expired references immediately stop matching. Withdrawal or candidate/account deletion removes the reference and clears access to matches. Existing private backups may retain older copies; operators must apply the same retention policy to backups and protect the key.

The local BlazeFace/MobileFace assets are served by this app; no face images go to cloud services. A fresh match shows analyzed experience, skills, the current pre-interview score and lower-scoring areas only to the interviewer. Missing or low-confidence faces display **Unknown**. The similarity threshold is a demo heuristic, not a calibrated probability; self-enrollment has no independent identity proof or spoof detection. Matching never grants account access or blocks an interview.

Automated protocol/controller tests and synthetic local model checks passed. Live browser camera/microphone quality and diverse face/speech accuracy still require verification.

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
