# NiyogAyna

An AI-assisted recruitment workspace for job creation, CV screening, interview invitations and live interviews.

Built with **Vue 3**, **FastAPI**, **LangGraph**, and **PostgreSQL with pgvector**. Docker Compose runs the web app, API, background worker, and database.

## Available today

- Role-based access for administrators, interviewers, and candidates.
- Account management and basic job, candidate, and interview records.
- Admin company document library: PDF/DOCX upload, background processing, source-linked search, and deletion.
- Jobs workspace: complete JD generation, missing/recommended information, manual title/body editing, repeatable regeneration, version history, separate score weights and publication approval.
- Blogger/Bluesky publishing with application links, candidate job browsing and private PDF/DOCX CV submissions.
- Job-linked Applied Jobs: bulk uploads, native text extraction, OCR, optional AI summaries, background progress, retries and cancellation.
- Synthetic PDF/DOCX CV generation with configurable content, image-based files and an optional shared demo email.
- Semantic matching against approved JDs, evidence-based weighted scoring, candidate rankings, reviewed contacts and CSV export.
- Interview invitation emails with individual recipient email editing, scheduling, HTTP/HTTPS interview links and delivery history.
- Private interview rooms with WebRTC video/audio, reconnect controls, consented English/Bangla transcription, and optional face-reference matching with an interviewer profile.
- Post-interview analysis with automatic participant labels, Q&A evaluation, CV claim follow-ups, interview scores and interview quality findings linked to transcript evidence.
- Admin previews and downloads of existing LangGraph workflow diagrams using Mermaid.

Consolidated candidate assessments, candidate comparison and hiring reports are planned. See [implementation progress](docs/progress.md) for exact scope.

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

If a build fails with `files.pythonhosted.org ... Read timed out`, retry the same build command. The backend uses pip 26.2.1, a 120-second read timeout, bounded connection/download-resume retries and persistent BuildKit caches for Python and Debian packages. Downloaded packages can be reused after a failed build; changing Python requirements does not reinstall Tesseract. The API and worker share the `niyogayna-backend` image; build `backend` to update both. Initial downloads can still take time on a slow connection. Avoid clearing the builder cache during retries. For readable progress, use `docker compose --progress plain build backend`, then `docker compose up -d --wait`. Startup without code changes does not need `--build`.

## Using the workspace

| Role | Workspace |
| --- | --- |
| Administrator | Manage staff/accounts and account links. Use **Company documents** for company files and **Workflow diagrams** to view and download Mermaid graphs. |
| Interviewer | Create/refine JDs, approve weights and publish jobs. Collect/process CVs in **Applied Jobs**, generate dummy test applications within a job collection, then use **Scoring & ranking** to review results or generate scored dummy interview transcripts. In **Interviews**, schedule sessions, review recipient emails, send invitations and track delivery; conduct calls with saved transcripts. |
| Candidate | Register/sign in, browse **Open jobs**, apply with a PDF/DOCX CV, follow **My applications**, join assigned **Interviews** and manage your profile. |

Company documents support files up to **10 MB**. Company-document processing does not include OCR for scanned PDFs. Search uses local keyword matching with page/paragraph references. Job generation sends the requirements and retrieved excerpts to the selected provider; ordinary document processing stays local.

For job generation, configure provider credentials in `.env`, or run Ollama locally with an installed model. Docker uses `http://host.docker.internal:11434`; local development uses `http://localhost:11434`.

CV uploads support PDF/DOCX files up to **10 MB** each, with up to **50 files / 100 MB** per bulk upload. CV text extraction includes Tesseract OCR; the Docker image supplies English and Bengali language data. Uploading stores files; **Extract text**, **Analyze with AI** and **Semantic** are explicit actions. Synthetic generation creates 1–50 CVs per request and can create candidate accounts with credentials returned once.

For semantic matching, install the embedding model on the Ollama host:

```bash
ollama pull nomic-embed-text
```

Keep `CV_EMBEDDING_MODEL=nomic-embed-text:latest` unless you configure another compatible 768-dimensional model. Approve the job and save its score weights, extract CV text, then run **Semantic** in Applied Jobs. Use **Scoring & ranking** to score current matching/close candidates with the selected AI provider and review the evidence. AI summaries before matching are optional. See [screening setup](docs/development.md#semantic-search-and-scoring).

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

In **Interviews**, choose a job, select current scored candidates, and use each CV's **Edit email** control when needed. Set the first interview time and batch spacing, review the HTTP/HTTPS link (default `http://localhost:8080/candidate/interviews`), then confirm and choose **Schedule & send invitations**. Open email edits must be saved or cancelled first. Sessions and invitation records are saved together; delivery runs in the background. Turn off **Send invitation email** to schedule other applicants without SMTP.

The worker sends one email per selected CV, including when synthetic CVs share a demo inbox. **Sent** means SMTP acceptance, not confirmed inbox delivery. Failed invitations support bounded manual retries; uncertain delivery requires mail-server review. Live SMTP authentication and inbox delivery remain unverified by project tests.

## Running a local interview

1. In **Interviews**, choose a job, select one or more candidates and set the start time (plus spacing for a batch). Use **Schedule & send invitations**, or turn off email to schedule only. The candidate's application CV is linked automatically. Previously linked imported CVs are reused; otherwise a single imported CV with the candidate's saved contact email is selected. Ambiguous or missing CVs stay unlinked. CV lookup never grants account access: a candidate needs an explicitly linked account to join; normal applications provide this link.
2. Open the room as the interviewer, then sign in as the linked candidate in another browser or a private window. Two ordinary tabs share one login cookie. New invitations link to their saved sessions. The default meeting link opens the candidate interview list; an individual room URL can also be supplied.
3. Both participants choose **Join call** and allow microphone/camera access. Audio-only joining is available. The interviewer starts after both participants join and the call connects, and ends the session when finished.
4. Each participant must consent to transcription. After the interview starts and both consent, the interviewer’s browser captures each call audio track separately into short, speaker-labelled chunks; only the interviewer uploads them. The background worker transcribes them and saves captions, which appear newest first. Failed transcription and interrupted uploads offer retries; failed/unsent audio can be discarded. Transcription runs on this server by default; the optional Groq setting sends consented audio to Groq.

Use `http://localhost:8080` on the host PC. On another device, use the host PC's LAN IP and port 8080. Normal browsers do not treat a LAN HTTP address as a secure context, so camera, microphone and AudioWorklet access on that device require the browser exception described below. Both devices must be able to reach the host. For media between different routers or networks, configure a STUN/TURN relay; `WEBRTC_ICE_SERVERS=[]` may work on the same reachable LAN. Signaling uses same-origin WebSockets and short-lived, single-use tickets because some browsers omit login cookies from WebSocket handshakes. Signaling supports one API process. Reloading or leaving stops devices; rejoin/reconnect controls recover the call.

In local mode, the worker uses CPU faster-whisper with the multilingual `small` model. Language detection is automatic so English and Bangla can appear in the same interview, in their original scripts. A leftover `INTERVIEW_TRANSCRIPTION_LANGUAGE` entry in an older `.env` is ignored. Short phrases or rapid language switching can still be misidentified. Prepare local model weights before an offline demonstration:

```bash
docker compose exec worker python -m app.modules.interviews.speech
```

Weights are cached in the `speech_models` Docker volume; initial download needs internet access. The worker warms the selected recognizer at startup. After both participants consent, the interviewer browser captures its microphone and remote call audio through separate capture processors, labelled **Interviewer** and **Candidate**. The candidate browser reads the same captions without uploading a second audio stream. Phrases flush after a pause, with a three-second maximum; silence is suppressed. Captions update every second and the newest appears first. `INTERVIEW_TRANSCRIPTION_THREADS=4` and `INTERVIEW_TRANSCRIPTION_CONCURRENCY=2` are configurable CPU defaults. CPU speed, accents, noise and chunk boundaries still affect latency and accuracy. Ending the interview stops capture; already captured audio finishes saving, shown as **Saving final captions**, then polling stops. Raw audio is removed after successful processing, including silence; failed and unsent audio retain their retry/discard controls.

The default transcriber is local `faster-whisper small`. To use Groq **for interview transcription only**, set these in the project root `.env`:

```env
GROQ_API_KEY=your_groq_api_key
INTERVIEW_TRANSCRIPTION_PROVIDER=groq
```

Then recreate the API and worker so they read the new setting:

```bash
docker compose up -d --no-deps --force-recreate backend worker
```

The interview worker sends consented audio chunks to Groq's `whisper-large-v3-turbo` transcription API. The Groq key is used by the server; do not put it in the browser. The general AI model selector is separate and excludes speech/transcription models, so Whisper is not offered for text generation. If Groq is also configured as an LLM provider, its text models can still appear in that selector. The room identifies Groq in the consent prompt; both participants must renew consent when the transcription provider changes. Each chunk retains its selected provider, so a queued local chunk is not silently sent to Groq. Local remains the default and there is no automatic cloud fallback. Cloud speed, quota and accuracy depend on your Groq account and network.

Optional identity matching requires the candidate’s explicit enrollment consent in the room. Face images remain in browser memory; only a 256-value descriptor is sent to the server and stored encrypted in the database. The separate `interview_identity` volume stores an automatically generated private encryption key. References expire after 30 days; the worker deletes expired references within its next retention pass (normally one minute). Expired references immediately stop matching. Withdrawal or candidate/account deletion removes the reference and clears access to matches. Existing private backups may retain older copies; operators must apply the same retention policy to backups and protect the key.

The local BlazeFace/MobileFace assets are served by this app; no face images go to cloud services. Join with the camera enabled, consent to face matching and choose **Save face reference**; the first check runs immediately. Failed GPU initialization or inference falls back to CPU. The interviewer’s candidate panel shows the linked CV summary, current score and areas to explore independently of optional face matching. Candidates never receive hiring scores. Missing or low-confidence faces display **Unknown**. The similarity threshold is a demo heuristic, not a calibrated probability; self-enrollment has no independent identity proof or spoof detection. Matching never grants account access or blocks an interview.

Automated protocol/controller tests and synthetic local model checks passed. Live browser camera/microphone quality and diverse face/speech accuracy still require verification.

## Compact interviewer workspaces

**Candidates** shows one row per explicitly linked account, with application, semantic eligibility, scheduled-session and joined-session counts across your jobs. Filter by a job to show its current CV score. Manual candidate creation has been removed; candidates enter through applications or the dummy generator.

**Interviews** supports one candidate or up to 50 selected candidates through one scheduling form, with a first interview time and stagger interval. Email mode saves sessions and queues invitations atomically, reuses matching scheduled appointments and allows further rounds at different times. Schedule-only mode sends no email. Your sessions and delivery history share the top job selection, with candidate-name search. Lists and the JD reader are bounded to 90vh. Retrying/cancelling email preserves the room; deleting a session removes its transcript, audio, analyses, reviews and linked mail after confirmation.

**Applied Jobs** groups processing limits/provider selection above Extract text, Analyze with AI and Semantic matching. Their progress appears in the shared Processing queue. **Scoring & ranking** shows rankings at full width, with candidate selection and scoring controls together below. Job publishing, weights and editing actions are inside the job description view.

**Generate dummy applications**, inside an **Applied Jobs** job collection, generates fictional PDF/DOCX CVs and optionally creates unique candidate accounts with submitted applications. Username/email and generated passwords appear once in the result; only password hashes are stored, and credentials are not in the CV ZIP. The CV count resets after submission to prevent repeated clicks; the job stays selected. After matching and scoring account-linked dummy CVs, open the job in **Scoring & ranking**, expand its **Test tools**, and select eligible CVs to create template-based completed test interviews with labelled transcripts. These are explicitly marked **Dummy interview**; generation does not capture media, call an LLM or send email, and repeated requests reuse the existing test interview.

## Post-interview analysis

Open **Interview analysis** in the interviewer navigation or **Analyze interview** on a completed session. Analysis requires a completed interview and saved captions. If transcription is still running, wait; retry or discard failed audio before continuing.

Choose the **job**, then the **candidate/completed interview**. New interviews automatically label the local and remote audio channels; no speaker editor is shown in Interview analysis. The saved interview room allows corrections beside transcript turns, including older mixed recordings. A mixed turn containing both voices cannot be reliably assigned to one person without splitting or replacing that recording; use a clearly marked dummy transcript for repeatable tests instead of guessing. Labels identify the audio channel, not different people sharing one microphone.

Choose a configured **text AI provider and model**, set the time limit and attempt count, then explicitly run one analysis tab:

- **Question and answer analysis** groups questions, answers and follow-ups, evaluates relevance/accuracy/completeness/clarity, and shows unexplored job requirements.
- **CV claim verification** compares the linked CV's extracted text with candidate statements. Supported, contradiction, unsupported and undiscussed are separate categories. Flags are neutral follow-up prompts; absent discussion is not a negative result.
- **Interview scoring** shows six evidence-backed dimensions. Missing evidence stays unscored. The overall score is the equal-weight mean and appears only when all dimensions are assessable.
- **Interview quality** reviews question value and competency coverage, shows transcript word share and timestamp estimates where available, and suggests improvements for the next interview. It does not infer consistency across candidates from a single conversation.

The background worker runs analysis while you navigate elsewhere or sign out. Progress, bounded retries and cancellation are saved. Cancellation stops the active provider stream, and old output cannot overwrite a new request. Loading the workspace never starts AI analysis automatically. Transcript text, the JD and, for claim verification, relevant CV excerpts are sent to the explicitly selected text provider; its API key stays on the server.

Evidence controls open the quoted excerpt and full reviewed source turn with its time range. Results retain their source snapshot. Changes to the JD, speaker review or linked CV mark affected results outdated; rerun them before use. AI judgments require human review and do not trigger hiring decisions. Input limits are 1,500 source turns, 100,000 transcript characters and 160,000 serialized source characters; oversized input is rejected rather than silently truncated. Live model judgment quality and browser visual interaction still need validation.

## Wi-Fi HTTP interview setup

The app serves HTTP on port 8080. On the host PC, open `http://localhost:8080`. On another device on the same reachable LAN, use the host PC's Wi-Fi IPv4 address, for example `http://192.168.1.20:8080`. `localhost` on the other device points to that device, not the host PC. Sign in separately on both devices.

Normal browsers treat a LAN HTTP address as an insecure context and block camera, microphone and AudioWorklet APIs. If you choose a browser flag that treats an insecure origin as secure, add the exact HTTP origin including its port on the **other device**, restart the browser and verify `window.isSecureContext` is `true` in that page. `localhost` on the host PC already works as a secure context. The room displays a setup message and disables joining if the browser still considers the page insecure. Keep `SESSION_COOKIE_SECURE=false` in `.env` for this HTTP setup.

Allow inbound TCP 8080 through the host firewall on your private network if required. Both devices must reach the host PC and must not be isolated by Wi-Fi client isolation. Browser signaling uses `ws://` on the same address. `WEBRTC_ICE_SERVERS=[]` may work on one LAN; configure a STUN/TURN relay if media cannot connect even when signaling succeeds. HTTP carries login cookies, call signaling and interview data without transport encryption; use this only on a private test network with synthetic data.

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
