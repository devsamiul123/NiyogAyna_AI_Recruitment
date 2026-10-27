# NiyogAyna

An AI-assisted recruitment system that brings job creation, CV screening, interview scheduling, video calls, evidence analysis and reporting into one workspace.

Built with **Vue 3, FastAPI, LangGraph and PostgreSQL/pgvector**. Docker Compose runs the application, API, background worker, database and Ollama. Submitted background jobs continue processing when you navigate away or sign out.

[Overview](#project-overview) | [Installation](#install-from-a-blank-computer) | [Workflow](#use-the-recruitment-workflow) | [Requirement advisor](#innovation-feature-job-requirement-feasibility-advisor) | [Public interviews](#public-interviews-across-networks) | [Token consumption and cost](#llm-token-consumption-and-cost) | [Storage and updates](#start-stop-and-update) | [Verification](#verify-an-installation) | [Troubleshooting](#troubleshooting) | [Documentation](#documentation)

## Project overview

NiyogAyna reduces the manual work of turning a job description into a reviewed candidate shortlist and a documented interview assessment. It keeps original documents, processing states and supporting evidence together so an interviewer can inspect how a result was produced. AI findings support recruiter judgment; the system does not automatically hire or reject people.

| Role | Responsibilities |
| --- | --- |
| Administrator | Create staff accounts, manage company documents, configure processing limits and office calendars, inspect workflows and manage public access |
| Interviewer | Create owned jobs, process CVs, review rankings, schedule/invite candidates, conduct interviews, analyze evidence and export reports |
| Candidate | Register, browse open jobs, apply with a CV and join authorized interviews |
| Invited guest | Exchange a private invitation token for access to one assigned interview room |

The delivered system includes the unified JD workspace, four-stage CV pipeline, five-stage interview review, public interview links and the **Job Requirement Feasibility Advisor**. Installation, operating instructions, test records and verification limits are documented below. Project tracking remains in `docs/`.

### Technology stack

| Area | Technologies and purpose |
| --- | --- |
| Web application | Vue 3 Composition API, Vue Router, Vite and Nginx |
| API and persistence | Python 3.12, FastAPI, Pydantic, SQLAlchemy and Alembic |
| Database | PostgreSQL 17 with pgvector for relational records and CV embeddings |
| AI orchestration | LangGraph workflows, persisted queues and a separate Python worker |
| Text generation | Server-side adapters for Ollama, Gemini, Mistral, Groq, OpenRouter and Cloudflare Workers AI |
| Semantic matching | Ollama embeddings, 768-dimensional vectors and job-scoped similarity calculations |
| Document processing | pypdf, pypdfium2, Pillow, DOCX XML parsing and Tesseract OCR |
| Interview media | Browser WebRTC and WebSocket signaling; optional LiveKit Cloud |
| Speech recognition | AssemblyAI Universal streaming with provider-specific consent |
| External integrations | SMTP, Blogger, Bluesky, Google Drive/Forms and Cloudflare Tunnel |
| Tool interfaces | Authenticated stdio MCP services for JD actions and requirement-advisor calculations |
| Delivery and checks | Docker Compose, optional NVIDIA overlay, pytest and Node's test runner |

### System architecture

```mermaid
flowchart LR
    Browser[Admin / interviewer / candidate] --> Web[Vue application / Nginx]
    Web --> API[FastAPI API]
    API --> DB[(PostgreSQL / pgvector)]
    API --> Files[(Private document volumes)]
    Worker[Background worker] --> DB
    Worker --> Files
    Worker --> AI[Text providers / Ollama embeddings]
    Worker --> Services[AssemblyAI / SMTP / Google / publishing]
    API --> MCP[Authenticated stdio MCP tools]
    MCP --> API
    Tunnel[Optional Cloudflare HTTPS tunnel] --> Web
    Browser <-->|Interview media| Media[WebRTC peer / LiveKit Cloud]
```

The API accepts authorized requests and persists work. The worker processes long operations separately, so leaving a page or signing out does not cancel submitted jobs. A worker container uses the same backend image with a different startup command. Original CVs are files; extracted text, summaries, vectors, queues, transcripts and results are database records. Cloudflare carries application traffic; it does not replace the media transport. See [architecture and design](docs/architecture.md) and the [updated diagrams](docs/diagram/updated-2026-10-27/README.md).

## Install from a blank computer

Follow these steps in order. Docker supplies Python, Node.js, PostgreSQL, pgvector, Tesseract OCR, Ollama and cloudflared; you do not need to install them separately for this setup.

### 1. Install the prerequisites

- Install [Git](https://git-scm.com/install/).
- Install and start [Docker Desktop](https://docs.docker.com/desktop/). On Windows, follow the [Windows installation guide](https://docs.docker.com/desktop/setup/install/windows-install/) and use Linux containers with the WSL 2 backend. Complete any required reboot before continuing. Linux users can instead install [Docker Engine](https://docs.docker.com/engine/install/) with the Compose plugin.
- Use a current Chrome or Edge browser for interview calls.
- Keep an internet connection available for the initial images, packages and model downloads. Local Ollama models need additional memory and disk space; requirements depend on the models you choose.

Open a new PowerShell window on Windows, or a terminal on Linux/macOS, and check:

```bash
git --version
docker version
docker compose version
```

`docker version` must show both Client and Server. If the Server is unavailable, start Docker and wait for it to finish loading. This project requires Compose v2.

### 2. Download the project

```bash
git clone https://github.com/samiul30230/NiyogAyna.git
cd NiyogAyna
```

Run all following Docker commands from this directory, where `compose.yaml` is located.

### 3. Create your configuration

PowerShell:

```powershell
Copy-Item .env.example .env
notepad .env
```

Linux/macOS:

```bash
cp .env.example .env
```

Edit `.env` with your text editor. Set a private `POSTGRES_PASSWORD` instead of the example value. Keep these defaults for a first same-PC setup:

```env
FRONTEND_PORT=8080
BACKEND_PORT=8000
APPLICATION_BASE_URL=http://localhost:8080
SESSION_COOKIE_SECURE=false
```

Provider and SMTP keys can stay blank while you start the app and create accounts. AI generation/scoring/analysis requires a text provider; semantic matching requires the Ollama embedding model. Configure those in step 6. Keep `.env` private and out of Git.

### 4. Build and start

```bash
docker compose up --build -d --wait
docker compose ps
```

The first build downloads dependencies and four Ollama models and may take several minutes. Follow the model download with `docker compose logs -f ollama-models`. The API starts after model setup succeeds and applies database migrations automatically. Expect `ollama`, `db`, `backend` and `frontend` to be healthy, `worker` to be running and `ollama-models` to have exited with code 0; that setup container is a one-time task.

Open:

- **Application:** [http://localhost:8080](http://localhost:8080)
- **API documentation:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **API readiness:** [http://localhost:8000/health/ready](http://localhost:8000/health/ready)

No separate host PostgreSQL installation is needed. Compose also exposes the database to this computer only at `127.0.0.1:5433` for tools such as DBeaver; other containers use `db:5432`. The API is host-only on port 8000, while the frontend exposes port 8080 and proxies API/signaling requests.

### 5. Create accounts

Create the first administrator:

```bash
docker compose exec backend python -m app.shared.auth.create_admin --email admin@example.com --name "Administrator"
```

Replace the example email/name with your own. The command asks for a password twice; input is hidden. Passwords must contain 12-128 characters. There is no default admin password.

1. Sign in at the application as this administrator.
2. In **Manage accounts**, use **Create a staff account** to create an **Interviewer**.
3. Sign out and sign in as the interviewer to create jobs.
4. Candidates use public registration, then sign in to **Open jobs** at `/candidate/jobs` and apply. To test both roles simultaneously, use separate browser profiles or a private window; ordinary tabs share a login cookie.

### 6. Enable AI and semantic matching

Configure the services required by the work you plan to run:

| Capability | What it needs |
| --- | --- |
| Start the UI, create accounts and collect CVs | Docker; no AI keys required |
| Generate/refine job descriptions or analyze interview text | One configured text AI provider and an available model |
| Run the full CV Extract pipeline | Approved JD, saved score weights, a text AI model and the Ollama embedding model below |
| Transcribe calls | AssemblyAI API key and internet access; see step 7 |
| Send interview emails | SMTP configuration; scheduling without email does not require it |
| Import Google Drive CVs | Optional server-side Google OAuth credentials |

**Text AI:** configure a provider in `.env`, then expand **AI Provider** in the interviewer sidebar navigation to choose a provider and model. The compact controls are collapsed by default to leave more room for navigation. It defaults to Gemini and `gemini-3.5-flash-lite`, remembers each interviewer's choice on this browser, and applies to new job generation/revisions, CV analysis/scoring, interview analysis, advisor evidence extraction and synthetic interviews. An unconfigured provider or unavailable model must be resolved in the selector before starting AI work; existing queued requests keep their saved model. Supported settings are:

| Provider | Required configuration |
| --- | --- |
| Gemini | `GEMINI_API_KEY` |
| Mistral | `MISTRAL_API_KEY` |
| Groq | `GROQ_API_KEY` |
| OpenRouter | `OPENROUTER_API_KEY` |
| Cloudflare Workers AI | `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` |
| Local Ollama | Compose Ollama service and an installed text model |

Provider access, quotas and model availability depend on your account. API keys stay on the server. Selecting a cloud text model sends the relevant job/CV/transcript content to that provider.

**Ollama models:** Compose automatically installs `nomic-embed-text:latest`, `llama3.2:3b`, `qwen2.5:3b` and `qwen2.5:0.5b`. The first model is for semantic embeddings; the other three appear in the text-model selector. A different configured CV embedding model is also installed. No host Ollama installation is needed. Models persist in the `ollama_models` volume. Verify installed models:

```bash
docker compose exec ollama ollama list
```

Keep these values in the project's `.env`:

```env
CV_EMBEDDING_MODEL=nomic-embed-text:latest
OLLAMA_PULL_MODELS=true
OLLAMA_TEXT_MODEL=
```

API and worker connect to `http://ollama:11434` through Docker DNS. Port 11434 is not exposed on the PC or public tunnel. `OLLAMA_BASE_URL` in `.env.example` is for native Python development only; Compose supplies its own internal URL. The embedding model must return 768-dimensional vectors. A cloud text API key does not replace this embedding setup.

Select Ollama in the sidebar and refresh the model list after setup finishes. To automatically install one additional text model, set `OLLAMA_TEXT_MODEL=MODEL_NAME` in `.env` and run `docker compose up -d --wait`. CPU-only analysis can exceed the configured timeout; model availability does not guarantee output quality. Existing host-installed models are not copied automatically. Setup downloads missing models into Docker and skips already-installed models rather than silently updating their weights.

Verify that the API container can reach Ollama:

```bash
docker compose exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://ollama:11434/api/tags', timeout=10).status)"
```

Expect `200`. If model setup fails, inspect `docker compose logs ollama ollama-models`, correct the model name/network/disk problem, then run `docker compose up -d --wait` again. A partial download remains in the model volume. `OLLAMA_PULL_MODELS=false` skips automatic downloads for a cloud-only installation or a startup check; semantic matching still needs its model installed before use.

CPU works by default. For a supported NVIDIA GPU, use the optional overlay for startup and subsequent deployment commands:

```bash
docker compose -f compose.yaml -f compose.gpu.yaml up -d --build --wait
```

The host needs a compatible NVIDIA driver and Docker GPU support; Linux also needs the NVIDIA Container Toolkit. Without a supported GPU, omit the overlay. See [Ollama Docker setup](https://docs.ollama.com/docker). Do not change the model, embedding dimensions or project volumes just to enable GPU acceleration.

After changing project `.env` settings, recreate the API and worker:

```bash
docker compose up -d --no-deps --force-recreate backend worker
```

### 7. Configure AssemblyAI speech recognition

Interview transcription uses AssemblyAI's Universal cloud Streaming API. Set `ASSEMBLYAI_SPEECH_MODEL` in `.env`; the default is `universal-3-6-pro`. Supported choices are `universal-3-6-pro`, `universal-3-5-pro`, `universal-streaming-english` and `universal-streaming-multilingual`. Universal streaming does not currently support Bengali/Bangla; selecting Multilingual does not add unsupported languages. See the [current model/language contract](https://www.assemblyai.com/docs/streaming/api-spec/streaming-websocket). Groq remains available separately for text generation.

1. Sign in or create an account at [AssemblyAI](https://www.assemblyai.com/dashboard).
2. Select your project, open **API Keys**, and create/copy a key. See [AssemblyAI's account guide](https://www.assemblyai.com/docs/faq/how-to-get-your-api-key). Only this API key is required; no OAuth client ID, secret, refresh token or LiveKit key is used for speech recognition.
3. Add it to the root `.env`:

   ```env
   ASSEMBLYAI_API_KEY=your_assemblyai_api_key
   ASSEMBLYAI_SPEECH_MODEL=universal-3-6-pro
   ASSEMBLYAI_LANGUAGE=en
   ASSEMBLYAI_TIMEOUT_SECONDS=30
   INTERVIEW_TRANSCRIPTION_CONCURRENCY=2
   ```

4. Rebuild API/worker/frontend together: `docker compose up -d --build --wait backend worker frontend`. Migration 0037 changes the default for new audio records without rewriting saved transcripts or past provider consent.
5. Both participants must enable the new **AssemblyAI (cloud)** consent before capture resumes. Old local/Groq consents do not authorize the new provider, and queued audio from retired providers is discarded with a visible gap rather than transferred.

Set `ASSEMBLYAI_LANGUAGE=en` to steer Universal-3.6 Pro or Universal-3.5 Pro toward English using the provider's `language_codes=["en"]` option. This biases recognition toward English; it is not a strict rejection filter for other languages. Set `ASSEMBLYAI_LANGUAGE=auto` (the backend default) to omit language steering. The English-only model needs no steering; the legacy Multilingual model requires `auto` because it does not support this option.

Keep the key server-side; the browser sees configuration status only. Check account streaming access, credits and concurrency limits in the AssemblyAI dashboard. No model download is needed. Old `INTERVIEW_TRANSCRIPTION_PROVIDER`, `INTERVIEW_TRANSCRIPTION_MODEL`, `INTERVIEW_TRANSCRIPTION_THREADS` and `INTERVIEW_MODEL_CACHE` entries can be removed from your existing `.env`; they no longer select a speech backend. Keep `GROQ_API_KEY` if using Groq text models.

The existing host capture and persisted short-chunk queue remain. Each non-silent chunk is sent to a bounded AssemblyAI WebSocket session; final turns are saved with the existing speaker/timestamp labels. This is not a continuous browser-to-provider stream, and capture, queue, connection and inference time still add latency. AssemblyAI streaming charges depend on connection duration, so sessions are explicitly terminated. See [language support](https://www.assemblyai.com/docs/universal-streaming/multilingual-transcription) and [session lifecycle](https://www.assemblyai.com/docs/streaming/message-sequence). Live recognition accuracy and latency need verification with your account/devices. To change the speech model after this code is built, edit ASSEMBLYAI_SPEECH_MODEL and run `docker compose up -d --no-deps --force-recreate backend worker`; no code edit or rebuild is needed for later model-only changes.

## Use the recruitment workflow

| Workspace | What to do |
| --- | --- |
| **Jobs** | Create a JD, then use one workspace to review its steps/history, give AI instructions, adjust and approve score weights, open applications and publish. The manual editor remains available from the JD. |
| **CV Extract** | Opens the first job directly. Collect CVs, then use **Start processing** for extraction, AI summaries, semantic matching and scoring. One candidate list, result drawer and processing queue show saved findings. |
| **Candidates** | Browse compact account-linked rows and application, eligibility and interview counts. Choose a job to show its current CV score. Candidates enter through applications or dummy generation. |
| **Interviews Schedule** | Filter current scored applicants and schedule up to 500 sessions per request, subject to mail capacity. Preview/edit invitation emails, generate synthetic transcripts and manage repeated rounds, sessions and History. |
| **Analysis & Reports** | Opens the first job directly. One action runs Q&A, CV claims, interview scoring, quality and assessment/report generation. Review one combined summary per round and compare saved candidates. |
| **Admin** | Manage accounts, processing limits and the office calendar; upload company documents, inspect workflow diagrams and control optional public access. |

CV uploads accept PDF/DOCX up to **10 MB each**, or **50 files / 100 MB** per bulk upload. Extraction includes native text and Tesseract English/Bengali OCR for image-based CVs. Company documents also accept PDF/DOCX up to 10 MB, but their extraction does not include OCR; retrieval uses local keyword matching with source references.

**Admin > Processing limits** controls seconds per attempt (5-600) and total attempts (1-5) for CV extraction/AI analysis/scoring, interview analysis, synthetic transcripts and job/text generation. Interviewers do not configure these fields. New requests snapshot the saved limits; queued/running work keeps its existing limits. Before the first admin save, AI_TIMEOUT_SECONDS and AI_MAX_ATTEMPTS provide the defaults (120 seconds and 3 attempts).

Uploading does not automatically start CV text/AI/semantic processing. Later uploads wait for a new explicit request. Queues persist across navigation/logout; failed items can retry singly or in batches, and unfinished items/batches can be cancelled. Saved results remain available. Semantic matching requires extracted text and an approved JD; scoring also requires saved job weights. See [screening setup](docs/development.md#semantic-search-and-scoring) for details.

### Process and rank CVs

CV Extract (previously Applied Jobs) opens the first available job directly; use the top dropdown to switch. Save score weights and approve the current job description, then choose **Start processing**:

1. **Extract text:** read all selected-run PDF/DOCX files, using OCR for image text.
2. **Analyze with AI:** summarize the CVs whose text extraction succeeded.
3. **Semantic matching:** compare successfully analyzed CVs with the approved job description.
4. **Scoring & ranking:** score only current matching/close CVs and save their contact details and evidence.

The run snapshots the current CVs, sidebar model and admin limits. Each stage finishes across the entire snapshot before successful files move forward. Later uploads wait for the next run. The compact horizontal stepper shows processed/pass-forward counts. All four stages share one processing queue; collapsed history sits below it.

Current saved steps are reused. If an item exhausts its attempts, other successful files continue. Correct the cause and start another run to retry remaining work. Admins can adjust deadlines and attempts for future submissions; existing runs keep their saved settings. The central workflow handles stage submission; current successful results are not submitted again.

One list combines collected CVs and ranked candidates. Open its result drawer for extracted text, AI summaries, match evidence, reviewed contact details and compact scores. Semantic labels use fixed per-CV thresholds (Matching at 72% or higher; Close match from 60% to below 72%); adding other CVs does not itself change an unchanged CV's label, though rank positions can change. The weighted AI score is a separate evaluation. Neither result makes hiring decisions.

### Schedule and send invitations

SMTP is optional for schedule-only use. For email, fill the provider's settings in `.env`:

```env
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_SECURITY=starttls
SMTP_USERNAME=your_mailbox_login
SMTP_PASSWORD=your_mailbox_or_app_password
SMTP_FROM_EMAIL=sender@example.com
SMTP_TIMEOUT_SECONDS=20
```

Use `ssl` with port `465` if required by your mail provider. The hostname must not contain `http://` or `https://`. Replace all example values, then recreate `backend worker`.

In **Interviews Schedule**, choose a job. The roster shows current scored applicants, with **Minimum score 70** and **Matching** selected by default; adjust the filters to see other eligible rows. Select applicants and click **Next**. Choose the date/time and spacing; the **Send invitation email** checkbox is below the calendar. With email off, **Schedule** saves sessions. With email on, **Schedule** opens a personalized preview; **Edit email** changes the placeholder-based body and **Send invitation** saves sessions and queues delivery atomically. Each emailed applicant needs a current score and saved email. The body supports `{{candidate_name}}`, `{{job_title}}`, `{{interview_time}}` and `{{meeting_url}}`; keep the name and link placeholders.

New invitation emails use the current managed Quick Tunnel origin, or `APPLICATION_BASE_URL`, plus `/interviews/SESSION_ID` and a single-use private token. Candidates exchange it for access to that room without signing in; ordinary links still require an assigned account. For other devices, configure a reachable host origin before sending invitations; the LAN instructions below explain how. **Sent** means SMTP acceptance, not inbox delivery. **History**, below the synthetic generator, shows **Resend** only for failed deliveries with attempts remaining (three total). Uncertain delivery needs mail-server review. Retrying preserves the existing session. **Your sessions** spans the full width, follows the selected job and defaults to Scheduled (including active rounds). Search by candidate name or switch to Completed; newest-created rounds appear first. Confirmed **Delete** or **Delete selected** removes session-owned transcript/audio, reviews, analyses and linked invitations while retaining the candidate, CV, application and other rounds.

### Publish jobs to Blogger or Bluesky

Open **Job details > Publishing**, review the approved JD and saved application links, then explicitly publish. Set a candidate-reachable application origin first; previous posts retain their saved links.

- **Blogger:** set `BLOGGER_BLOG_ID`, `BLOGGER_CLIENT_ID`, `BLOGGER_CLIENT_SECRET` and `BLOGGER_REFRESH_TOKEN`. Enable Blogger API v3 and authorize an account allowed to post to the blog with `https://www.googleapis.com/auth/blogger`. Use the same OAuth client for the ID, secret and refresh token. The OAuth Playground flow below also applies when using this Blogger scope instead of the Drive scope.
- **Bluesky:** set `BLUESKY_IDENTIFIER` to your handle without `@` (or sign-in email) and `BLUESKY_APP_PASSWORD` to an app password. Keep the configured PDS origin in `BLUESKY_SERVICE_URL`.

After editing credentials, recreate `backend worker`; an environment-only change does not need an image rebuild. A revoked/expired Blogger refresh token may need renewed authorization rather than a new client ID/secret. External Google OAuth apps in Testing normally issue seven-day refresh tokens for these scopes; see [Google's expiration rules](https://developers.google.com/identity/protocols/oauth2#expiration).

**Platform rejected the post; check configuration and approved content** is generic: it can come from a rejected token-refresh request as well as a bad blog ID or post request. It does not prove that credentials expired. Check the matched client/token, blog ID and posting account before retrying. Review uncertain publication on the platform first to avoid duplicates. See [platform configuration](docs/development.md#platform-configuration).

### Google Drive CV import

Add these entries to `.env`:

```env
GOOGLE_DRIVE_CLIENT_ID=your_oauth_client_id
GOOGLE_DRIVE_CLIENT_SECRET=your_oauth_client_secret
GOOGLE_DRIVE_REFRESH_TOKEN=your_oauth_refresh_token
```

Private Drive folders require OAuth authorization; a plain Google API key is insufficient. This integration uses the Google account authorized by the refresh token. That account must have permission to list the folder and download its files. Credentials stay on the server; the browser receives only configuration status.

1. Create/select a project in [Google Cloud Console](https://console.cloud.google.com/) and enable **Google Drive API** under **APIs & Services → Library**.
2. Configure **Google Auth Platform**: supply the app name/contact in **Branding**, choose the appropriate **Audience**, and add your Google account as a test user when using External/Testing. In **Data Access**, add `https://www.googleapis.com/auth/drive.readonly`. This scope permits reading files accessible to the authorized account; the importer queries only the selected folder. See [Google’s credential setup](https://developers.google.com/workspace/guides/create-credentials).
3. Under **Clients**, create an OAuth client of type **Web application**. Add `https://developers.google.com/oauthplayground` as an authorized redirect URI. Copy the client ID and client secret into the first two `.env` entries.
4. Open [OAuth 2.0 Playground](https://developers.google.com/oauthplayground/). In its gear/settings panel, enable **Use your own OAuth credentials** and enter that same client ID and secret. Keep **Access type: Offline**. Using your own client avoids the Playground’s default 24-hour refresh-token revocation.
5. In Step 1, enter `https://www.googleapis.com/auth/drive.readonly`, click **Authorize APIs**, and sign in with the account that can access the CV folder. In Step 2, click **Exchange authorization code for tokens**. Copy **Refresh token** into `GOOGLE_DRIVE_REFRESH_TOKEN`; the application obtains short-lived access tokens automatically. Keep the tokens private.
6. External apps in **Testing** normally receive refresh tokens that expire after seven days for this scope. Renew the token for testing, or configure an appropriate Internal/Production app and complete any Google verification requirements for your intended use. Tokens may also be revoked; see [Google’s refresh-token expiration rules](https://developers.google.com/identity/protocols/oauth2#expiration).
7. Rebuild and recreate the application services to load the code, database migration and credentials:

   ```bash
   docker compose up -d --build --wait backend worker frontend
   ```

8. Open **CV Extract → select a job**. Beside **Collect CVs**, paste a Drive folder link or ID into **Import from Google Drive**, then click **Check and import new CVs**. The folder is saved for that job. Imports continue in the background after navigation/logout. Results show imported, duplicate and rejected files. Imports only collect CVs: approve the job and choose **Start processing** to run the four-stage CV workflow. Files imported during an active run wait for the next run.

For Google Forms, add a **File upload** question accepting PDF/DOCX and enable **Google Forms API** in the same Cloud project. In **Job details → Publishing**, paste the form’s **edit link** (`https://docs.google.com/forms/d/<form-id>/edit`) into the Google Form field. Upload questions are detected automatically; choose the CV question if there is more than one, then **Save application links**. The server verifies folder access, stores the CV folder privately and saves the candidate-facing responder link for the post. **CV Extract → Import from Google Drive** then uses that connection without showing or requiring the folder path. The existing OAuth credentials and `drive.readonly` scope can read form structure as documented by [Google’s forms.get API](https://developers.google.com/workspace/forms/api/reference/rest/v1/forms/get); no additional secret or Forms API key is needed.

Short `forms.gle` links and published `/d/e/.../viewform` links can still be included in posts, but automatic folder detection requires the edit link and access to the form from the authorized Google account. Forms without upload questions, inaccessible/uninitialized upload folders and forms not accepting responses show errors. You can still configure a Drive folder manually for jobs without a connected form. The importer reads files directly inside the selected folder, without recursing into subfolders or reading form answers. Imported files do not create candidate accounts or grant interview access.

Each check attempts up to 50 new files / 100 MB, with 10 MB per file and the existing 1,000-CV job limit. Check again when more files remain. Drive file IDs are remembered per job; matching content already in the collection is linked without adding another CV. Files rejected by local validation are also remembered so they cannot block later imports; upload a corrected copy as a new Drive file to retry. Download/access failures can retry on the next check. Existing checked file IDs are not refreshed when their Drive contents change. There is no scheduled polling; each check is started explicitly. Nothing is written to or deleted from Drive.

### Google Form and application addresses in job posts

In **Job details → Publishing → Application links**, enter an optional Google Form responder link or use an edit link for automatic CV-folder detection as described above. The message preview updates immediately as the form link or application address changes. **Save application links** persists the links and any detected CV collection before publishing. Copy uses the current preview; publishing requires saved links. Bluesky still enforces its 300-character limit; use a short form link when necessary. Existing queued/published posts retain their saved links. Changing/removing a connected form link clears its saved upload connection, and active imports must finish before their source can change.

Use **Detect current address** to fill the application address from your browser, or enter a reachable origin manually, such as `http://192.168.1.20:8080`. Open the app through the host’s LAN address before detecting if candidates use other devices: detection from `localhost` produces a same-PC address. Save after detecting/editing and repeat when moving PCs or changing networks. A blank address uses `APPLICATION_BASE_URL` from `.env`. This override applies to this job’s publishing links; interview invitation links use the current managed Quick Tunnel address when active, otherwise `APPLICATION_BASE_URL`. Public application origins require HTTPS; private LAN IPv4 can use HTTP.

### Configure office scheduling

Admins can open **Office calendar**, enable rules, set the timezone and maintained date range, and enter common office hours and lunch once. Choose weekly holidays, then add different hours/lunch for specific weekdays or dates and dated holidays. Common lunch applies to an exception only when it fits; choose custom lunch or no lunch when needed. Scheduling previews move complete interview slots around unavailable periods and stop at the maintained range end. Extend that range as holidays become known. Disabled rules allow any future time; existing appointments stay unchanged. Calendar-version conflicts require a refreshed preview. The allocator checks complete slots against office windows; it is not a cross-job staff-availability calendar.

### Public interviews across networks

Cloudflare Tunnel exposes the application over HTTPS; LiveKit Cloud carries audio/video across networks. The host PC, Docker and worker must remain running. Keep credentials server-side and use fictional data for the first two-network test.

1. Create a LiveKit Cloud project and put its `LIVEKIT_URL` (`wss://...`), `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` in `.env`. Set `INTERVIEW_MEDIA_PROVIDER=livekit`.
2. For a temporary address without a domain, set `QUICK_TUNNEL_ENABLED=true` and rebuild with `docker compose up -d --build --wait`. No `CLOUDFLARE_TUNNEL_TOKEN` is required for this mode.
3. Sign in as admin locally, open **Public access > Start public link** and wait for the HTTPS address. Open that address on both devices and sign in there. Use `SESSION_COOKIE_SECURE=true` for staff sessions over public HTTPS; recreate backend/worker after changing it.
4. Schedule and send invitations from the public application. Emails use the current managed address and an exact private room link. The candidate needs no account login, but the token grants access only to that room; it does not expose transcripts or recruitment results.
5. Keep the tunnel running. Its address changes on restart, and old delivered URLs cannot be rewritten. Managed mail waits when no live origin is available. Failed-only **Resend** retries delivery; it is not a general replacement button for already-sent links.

Quick Tunnels are temporary and lack SSE support, which limits the JD-streaming interface. For a stable domain and the complete application, use the named tunnel overlay in [Cloudflare Tunnel + LiveKit](docs/public-interviews.md). That connector token differs from the Cloudflare text-AI API token. Website reachability alone does not verify media: test the candidate on mobile data or another router. Local P2P remains the default until LiveKit is configured.

### Conduct an interview on one PC or a LAN

1. Use an assigned candidate account, or send an invitation containing a private room-access link. Imported contact email alone does not grant access.
2. Open the assigned room as interviewer and candidate in separate browser sessions. Both choose **Join call** and allow microphone/camera access; audio-only joining is supported.
3. The interviewer starts the connected session. After both participants consent to transcription, the host browser captures interviewer and candidate audio tracks separately and uploads short labelled chunks.
4. The worker saves transcripts; only the interviewer sees newest captions first; candidate transcript access is blocked. Speaker labels identify the audio channel, not different people sharing one microphone. Pause-based capture has a three-second maximum chunk length; upload, queues and recognition still add latency.
5. End the session and wait for **Saving final captions** to finish. Recognition failures automatically discard audio and leave visible transcript gaps. Saved transcript turns allow speaker corrections.

On the host PC, use `http://localhost:8080`. For another device:

- Connect both devices to a reachable private LAN without client isolation. Find the host IPv4 address using `ipconfig` on Windows.
- Open `http://HOST_IP:8080` on the other device. Its `localhost` refers to itself. Allow inbound TCP 8080 on the host's private-network firewall if needed.
- In Chrome on the other device, open `chrome://flags/#unsafely-treat-insecure-origin-as-secure`, add the exact origin such as `http://192.168.1.20:8080`, enable it and relaunch. Verify `window.isSecureContext` is `true` in that page's developer console and grant camera/microphone permission. Keep `SESSION_COOKIE_SECURE=false` for this HTTP test setup.
- On the Windows host, run `powershell -ExecutionPolicy Bypass -File infra/set-lan-url.ps1` to set `APPLICATION_BASE_URL` to its active Wi-Fi IPv4 and frontend port. If multiple wireless adapters are active, pass `-AdapterName "WiFi"` with your adapter's actual name. Then run `docker compose up -d --no-deps --force-recreate backend worker`. Repeat when the host IP changes. New Blogger/Bluesky application links and default interview email links use this origin; previously published posts or sent emails stay unchanged. If using a different `FRONTEND_PORT`, update the browser exception too.

Signaling uses same-origin WebSockets through port 8080; the API port remains host-only. `WEBRTC_ICE_SERVERS=[]` may work on one LAN. Different routers/networks may need configured STUN/TURN servers even when the page and signaling are reachable. One API process and one worker process are supported.

LAN HTTP is for private testing with synthetic data: it has no transport encryption. Exposed deployments need HTTPS and `SESSION_COOKIE_SECURE=true`. No Caddy setup is included.

Optional face enrollment needs candidate consent. Local browser models send only an encrypted stored descriptor, not face images; references expire after 30 days. Similarity/Unknown states assist review and never grant access or block an interview. Real face and live-media accuracy require separate validation.

### Review completed interviews

**Analysis & Reports** requires a completed session, saved captions and available speaker labels. New captures label both tracks automatically; older mixed turns need correction in the saved room. Analysis offers:

- **Question and answer analysis:** grouped exchanges/follow-ups, relevance, accuracy, completeness, clarity and unexplored JD requirements.
- **CV claim verification:** linked CV evidence with supported, contradiction, unsupported and undiscussed findings; missing discussion is not negative evidence.
- **Interview scoring:** six nullable evidence-backed dimensions; the equal-weight overall score appears only when all dimensions are assessable.
- **Interview quality:** question value, coverage, approximate word share/time estimates and grounded next-interview improvements.
- **Assessment & report:** combines current CV scores and interview findings into a saved assessment with printable/downloadable reporting. This deterministic step makes no additional LLM call.

The first job is selected automatically; use the job dropdown to switch. Choose a text model in the sidebar and use **Analyze ready interviews** for the next 100 eligible completed rounds, or tick specific rounds. One durable run completes each stage across all selected rounds before advancing: Q&A, CV claims, scoring, quality, then assessment/report generation. Current saved steps are reused. Statistics, five step counters and collapsed history update automatically; search and status filters organize the list. Failed or blocked analyses do not stop other steps, and reports are saved only when their current CV and Q&A prerequisites exist. Fix missing evidence and resume unfinished steps; current fully processed rounds are excluded.

**View summary** presents all five outcomes together, with compact scores and counts plus expandable findings/evidence. Q&A accepts missing fields and reports uncertain or no-interview conversations without inventing scores. Runs continue while you leave or sign out. Citations open saved source turns; source changes mark affected results outdated. Strict citation/speaker validation rejects ungrounded output, and cancelled output cannot overwrite a newer run. These results require human review and do not make hiring decisions. Live AI judgment quality and browser visual interaction remain unverified.

A greeting-only transcript does not block Interview quality. When no interviewer speech was captured, the worker saves a completed low-evidence process review without a model call. No questions or candidate scores are invented. Resume an affected interview to fill that missing step and refresh its saved report; current successful steps are reused.

Failure messages stay collapsed under **Details** or **View issues**. **View summary** opens findings in a right-side drawer (70% desktop width, full width on small screens); close it with Close, Escape or the backdrop. In **Your sessions**, choose a job and tick sessions or select all in the current status/search view, then **Delete selected**. Confirmation permanently removes their transcripts, analysis, assessments and linked invitations while retaining candidates, CVs and the job.

### Compare candidates and export reports

In **Analysis & Reports**, the fifth step saves a per-round assessment and printable report. Assessments require current CV semantic matching/scoring and Q&A analysis; current optional claim checks, interview scores and quality are included. Compare all saved candidates or selected candidates below the shared workflow. Component scores stay separate, missing evidence remains explicit and changed sources mark reports outdated. Open the candidate summary for report preview, HTML download and browser Print/Save as PDF.

**Compare all completed interviews** includes every round for the job with all four current analyses and a current saved assessment. Alternatively, expand **Choose rounds** and use **Select all completed interviews** or select individual rows. Repeated rounds for the same candidate are included and labelled by date/time and session ID. Incomplete or outdated results are excluded by both the UI and API. Dummy and real rounds can be combined and remain clearly marked; no automatic winner is selected.

**View summary** and **Inspect assessment** open assessment/report details in the same right-side drawer as interview analysis. Saved findings and printable report/download controls appear inside it; Close, Escape or the backdrop returns to the list.

### Innovation feature: Job Requirement Feasibility Advisor

Open a saved job or its CV Extract collection and choose **Requirement feasibility**. Confirm JD requirements and essential locks, build evidence using the sidebar model, then analyze requirement coverage and explore your own changes. Only CVs with successfully extracted nonempty text are included, across all upload sources. Extract text in Applied Jobs to include remaining uploads; new extractions make previous advisor results outdated. Source evidence opens in a review drawer; **Review JD change** passes a note to the existing manual editor for your decision. The advisor examines combinations of JD requirements that narrow the evidence-supported saved applicant pool; it does not forecast new applications or choose candidates. See the [complete design, rationale, limits and demonstration](docs/innovation.md).

Use **Draft from JD** to request candidate qualifications from the selected text model, then review and save explicitly. The draft excludes company background, salary, location and employment conditions; exact JD excerpts and experience thresholds are validated. The Requirement field is the readable criterion label, while Exact JD excerpt must quote the saved JD and establishes its source. Failed or empty drafts preserve editor content.

Confirm at most ten JD-anchored criteria, retaining at least one mandatory requirement. Evidence extraction includes CVs with successfully extracted nonempty text independently of semantic/scoring eligibility; missing or outdated AI evidence remains unresolved. Fewer than five evidence-ready CVs triggers an exploratory warning. Custom simulations can relax unlocked mandatory criteria across the full confirmed set, while retaining at least one mandatory criterion and every essential lock. Select a requirement and click **Mark as desirable**; experience reductions are optional and require directly quoted years. The page shows requirement coverage and custom simulations; the separate automatic bottleneck panel has been removed. Single/pair calculations remain available through MCP. Source changes mark earlier reports outdated, and **Review JD change** supplies a note without rewriting or publishing the JD.

One **read-only local MCP server** powers the Job Requirement Feasibility Advisor and exposes the same snapshot, bottleneck, simulation and evidence tools to compatible clients. The in-app workflow uses the current interviewer session; independent clients use a separately authenticated, expiring session in a private Docker volume. Tools cannot change requirements, publish jobs or run SQL. See [MCP setup and client configuration](docs/development.md#read-only-recruitment-mcp). Do not store session tokens in client JSON or Git.

Once the backend is running, authenticate a separate interviewer session from the project directory:

~~~bash
docker compose exec backend python -m app.integrations.recruitment_mcp --login
~~~

The four tools are `describe_applicant_pool`, `find_requirement_bottlenecks`, `simulate_requirement_changes` and `get_requirement_evidence`. The web workflow uses the same real stdio client/tool path; there is no direct-calculator fallback if MCP fails.

Then configure a compatible stdio MCP client using the example in the linked guide. This session is separate from browser login; renew it after expiry. Use `describe_applicant_pool`, then its `snapshot_hash` with `find_requirement_bottlenecks` or `simulate_requirement_changes`.

For an independent read-only demonstration without configuring another host:

```powershell
docker compose exec -T backend python -m app.modules.jobs.feasibility.demo --job-id JOB_UUID
```

This prints the same structured analysis and actual MCP call trace as the workspace. No additional API keys are needed: keep the existing `NIYOGAYNA_MCP_API_URL` at the backend's reachable application origin. In-app runs use the browser session and need no separate CLI login. Rebuild backend, worker and frontend together to apply the current migration head (0038 at this documentation revision). Older separate-pool reports remain outdated history; analyze again for the extracted-text pool. End the independent session with `docker compose exec backend python -m app.integrations.recruitment_mcp --logout`.

### Generate test data

Inside a job's **CV Extract** collection, choose **Generate dummy applications**. Generate fictional PDF/DOCX files and optional candidate accounts/applications; credentials appear once, and only password hashes are stored. The form resets its count after submission.

In **Interviews Schedule**, choose a job and expand **Generate synthetic interview transcripts**. Schedule sessions first, then select up to 50 empty scheduled sessions linked to current scored matching/close CVs. Choose the text provider/model in the sidebar and set questions, language and follow-ups in the generator. Time and retry limits come from Admin > Processing limits. The LLM creates fictional interviewer questions and candidate answers from the saved JD/CV, varying coverage, answer quality and CV consistency across up to 27 scenarios. Each successful result fills the selected existing session and marks it completed **Dummy**, retaining its session link and scheduled time. Sessions with participant activity or existing transcripts are excluded; changes during generation block saving. Pending invitation delivery is cancelled when a session is filled. The durable queue supports progress, cancellation and analysis links and continues after logout. Synthetic sessions contain no recorded audio or real join timestamps and do not count as real attendance. Use fictional CVs; generated claims are not evidence of actual candidate performance.

### Delete candidate data and limit temporary media

In **Candidates**, filter by job and choose **Delete data** beside a candidate. Read the confirmation: deletion removes that candidate's applications, linked CV records, interview rounds, transcripts, scores and reports for the selected job. With **All jobs**, it removes their records across your own jobs. Other interviewers' records and the login account remain. A CV shared with another candidate must be unlinked first. Administrators retain separate account-deletion controls.

Private CV files are removed by a durable cleanup queue after the database transaction succeeds. Keep the worker running so cleanup can finish. Server audio is cleared after transcription success/failure; unprocessed audio expires after `INTERVIEW_AUDIO_RETENTION_MINUTES=30` by default. Change this setting in `.env` and recreate backend/worker containers to apply it. Saved transcript text remains until its session or candidate is deleted. Interrupted OCR images expire after one hour. Browser upload queues prune audio older than 30 minutes when read. Stopped workers and closed browsers cannot perform cleanup.

Scoring keeps contact details separate and filters explicit protected-trait lines from CV and job evidence. This cannot remove every indirect identifier or guarantee fair model judgments. Re-run matching/scoring explicitly to apply updated filtering to saved work; human review remains necessary.

Use fictional data for demonstrations. External providers, sent email, exported reports and backups need separate retention/deletion handling. Read [data handling and privacy limits](docs/privacy.md) before using real applicant data.

### Prompt safety and authorization

CV text, OCR output, company excerpts and JD content are external evidence. CV summarization, contact extraction, scoring, requirement drafting and JD generation/review prompts instruct models to treat this content as data and ignore embedded instructions. Inputs are separated from task instructions, and JSON/schema, size, citation and source/version checks apply where supported by the workflow. CV categories allow missing information; absent evidence must not be replaced by invented facts.

Document-processing calls have no application tools to execute. JD workspace commands use a separate authenticated MCP path with role, ownership, version and prerequisite checks; approval/publication require explicit user intent. Model text is not executed as Python, SQL or shell commands. These boundaries reduce prompt-injection risk but do not prove that generated prose or model judgments are correct. Review the saved JD and supporting evidence before approval, publication or a recruitment decision.

## LLM token consumption and cost

### What the project records

The backend records provider/model, operation status, retries and timing, but **does not persist per-request input/output token usage or a billing ledger**. Output character counts and `max_tokens` are not actual token consumption. Consequently, the recorded 20-CV benchmark establishes processing behavior and runtime with simulated AI responses, not an observed cloud-token bill. No paid inference or real applicant transfer was performed to prepare this documentation.

### 20-CV processing budget

The following is a planning estimate, not a measured result. It covers one job, 20 readable CVs, one successful attempt per stage, existing company documents and no synthetic-data generation. Fifteen CVs pass semantic eligibility and five are excluded; this uses the pass counts from the controlled benchmark as a workload example. Per-call token allowances below are explicit planning inputs. Actual consumption varies with source length, model tokenizer, schema overhead, reasoning, caching and retries.

| Step | Text-model calls | Input tokens per call | Output tokens per call | Batch input tokens | Batch output tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Generate and save JD | 1 | 2,500 | 1,500 | 2,500 | 1,500 |
| Review missing JD information | 1 | 2,200 | 150 | 2,200 | 150 |
| Upload and extract 20 PDF/DOCX files, including local OCR | 0 | 0 | 0 | 0 | 0 |
| Summarize extracted CVs into eight nullable categories | 20 | 2,800 | 450 | 56,000 | 9,000 |
| Semantic matching using local embeddings | 0 generative calls | — | — | Excluded | Excluded |
| Extract contact details for 15 eligible CVs | 15 | 2,000 | 120 | 30,000 | 1,800 |
| Score 15 eligible CVs | 15 | 3,600 | 600 | 54,000 | 9,000 |
| Calculate weighted totals and display rankings | 0 | 0 | 0 | 0 | 0 |
| **Total text generation** | **52** | — | — | **144,700** | **21,450** |

That budget is **166,150 input-plus-output tokens**. If all 20 CVs pass, the five additional contact/scoring pairs bring the budget to **62 calls, 172,700 input tokens and 25,050 output tokens**. Embedding tokens and local compute are separate: JD requirement vectors and CV chunks/summaries are embedded and cached by content/model revision. A 768-dimensional vector is a representation size, not a token count. Local OCR does not send images to a text-model API.

The contact-extraction call is separate from scoring even when a summary exists. Scoring may additionally create a missing CV summary when invoked through a separate eligible path. See [CV profile extraction](backend/app/modules/cv_workspace/collection/profile.py), [contact/scoring prompts](backend/app/modules/cv_workspace/screening/analysis.py), [scoring worker](backend/app/modules/cv_workspace/screening/worker.py) and [JD workflow](backend/app/modules/jobs/generation/workflow.py).

### Corrections, retries and optional work

These incremental allowances use the same planning model and are not measured billing records. Add only operations actually executed; completed current results are reused.

| Action | Additional text-model work | Input-token allowance | Output-token allowance | Effect on later work |
| --- | --- | ---: | ---: | --- |
| Revise one JD with AI | Full JD revision plus missing-information review | 8,600 | 1,950 | New JD version needs review/approval; affected matches and scores may need regeneration |
| Submit a natural-language JD command | One instruction-routing call, before any requested generation | 500 | 100 | Tool/API actions themselves do not generate tokens; revision adds the row above |
| Manually edit a JD | No generation call | 0 | 0 | Version changes still invalidate affected downstream results |
| Change saved score weights | No generation for direct API action; chat may use routing | 0, excluding router | 0, excluding router | Reapproval and explicit rescoring may be needed |
| Repeat one failed CV-summary attempt | One CV summary | 2,800 | 450 | Saved text can be reused |
| Repeat one complete scoring attempt | Contact extraction plus scoring | 5,600 | 720 | A partially failed attempt may consume less or more depending on where it stops |
| Process five additional CVs, all eligible | Five summaries, five contact calls and five scores | 42,000 | 5,850 | Extraction and embeddings also run; completed earlier CVs are reused |
| Rematch unchanged CVs | Embeddings/cache lookup and vector comparisons | 0 generative | 0 generative | Reuse depends on saved source/model revisions |
| Resume a fully current completed workflow | No duplicate text generation | 0 | 0 | Only unfinished, failed or outdated work is eligible |
| Run interview analysis, advisor evidence or synthetic generation | Additional feature-specific calls | Separate budget | Separate budget | Not included in the JD-to-scoring total |

For example, one AI JD revision through chat adds **9,100 input and 2,050 output tokens** before any necessary downstream reprocessing. Retrying an operation can repeat its full prompt; a timeout or cancellation does not establish that the provider charged nothing. Attempt limits bound retries, not the total account bill.

### Convert token usage into provider cost

For rates quoted per million tokens, use the selected model's applicable currency and rates:

```text
Generation cost = (input tokens / 1,000,000 × input rate)
                + (output tokens / 1,000,000 × output rate)
```

For the 15-eligible-CV budget: **cost = 0.1447 × input rate + 0.02145 × output rate**. For 20 eligible CVs: **cost = 0.1727 × input rate + 0.02505 × output rate**. Sum individual request costs when using different models. Apply the provider's separate cached-input, reasoning/tool-token, free-tier, tax and billing rules where relevant; no fixed monetary price is claimed here.

Local Ollama inference uses your hardware rather than a cloud text-generation bill, but still consumes memory, compute and electricity. AssemblyAI streaming, LiveKit, mail and other integrations have separate account terms and are not included in these token totals.

For an observed run, record provider/model, job and stage, attempt/status, provider request ID, actual input/output/cache/reasoning counts, and the applicable rate date. Use provider-reported usage and the account billing report; do not substitute text length or output caps. The current adapter would need additional usage persistence to produce this report automatically. Token-count references: [Gemini](https://ai.google.dev/gemini-api/docs/tokens), [Ollama response counts](https://docs.ollama.com/api/generate), and [OpenRouter usage accounting](https://openrouter.ai/docs/cookbook/administration/usage-accounting).

## Start, stop and update

| Action | Command from the project directory |
| --- | --- |
| Start existing images | `docker compose up -d --wait` |
| Rebuild after code or migration updates | `docker compose up -d --build --wait backend worker frontend` |
| Rebuild only frontend/CSS changes | `docker compose up -d --build --wait frontend` |
| Reload backend/worker environment | `docker compose up -d --no-deps --force-recreate backend worker` |
| Check services | `docker compose ps` |
| Inspect recent logs | `docker compose logs --tail=100 backend worker` |
| Check migration revision | `docker compose exec backend alembic current` |
| Stop without deleting data | `docker compose down` |

For an existing checkout, finish active calls and processing, keep your existing `.env`, and back up the persistent data before updating. Review new settings in `.env.example`; do not overwrite your private `.env` with the example. Rebuild after pulling code so the API can apply pending Alembic migrations and the worker/frontend load matching versions. `--force-recreate` uses existing images; it does not rebuild changed code. The API and worker share `niyogayna-backend`, so no separate worker image is expected.

Persistent data is stored in Docker named volumes:

| Volume | Contents |
| --- | --- |
| `postgres_data` | Accounts, jobs, CV text/profiles, vectors, queues, transcripts and saved assessments |
| `candidate_cvs` | Original uploaded/generated CV files |
| `company_documents` | Original company documents |
| `interview_identity` | Face-reference encryption key and related private storage |
| `mcp_sessions` | Private independently authenticated MCP session files |
| `public_links` | Short-lived managed Quick Tunnel URL registry shared by API and worker |
| `ollama_models` | Downloaded embedding and optional text models |
| `app_logs` | Application/worker logs |

Compose prefixes these names with the project name, normally `niyogayna_`. Keep the same project name and volume configuration when recreating containers. Rebuilding or recreating containers reuses the existing volumes; it does not copy the database into an image.

Original CVs are private files; extracted text, profiles, vectors and analysis results are database records. Back up the database, private files and identity key together before moving an installation. **Do not use `docker compose down -v` unless you intend to delete the stored data.** Changing `.env`'s database password alone does not change a password already initialized in a PostgreSQL volume.

### Run on another computer

Install Git and Docker, clone this repository, privately copy your `.env` (or create a new one), then run `docker compose up -d --build --wait`. No host Python, Node, PostgreSQL, Ollama or cloudflared installation is required. Fresh volumes create an empty installation; moving existing records requires restoring the database and private-file volumes together. Models can be downloaded again or restored with `ollama_models`.

LiveKit Cloud, AssemblyAI, text providers, SMTP and Google/platform integrations remain external services configured with credentials. LiveKit Cloud needs no local server. For temporary public access, enable `QUICK_TUNNEL_ENABLED=true` and start the link from **Public access** or the JD workspace; cloudflared runs inside the backend container. For a stable hostname, use `compose.tunnel.yaml` as described in [Public interviews](docs/public-interviews.md). When combining NVIDIA and a named tunnel, include both overlays: `docker compose -f compose.yaml -f compose.gpu.yaml -f compose.tunnel.yaml up -d --build --wait`. Keep the selected computer and Docker online. A new Quick Tunnel produces a new URL; previously sent links do not move automatically.

### Connect DBeaver to PostgreSQL

Use **PostgreSQL** as the driver and these local settings:

| Setting | Value |
| --- | --- |
| Host | `127.0.0.1` |
| Port | `5433` |
| Database | Your `POSTGRES_DB` (default `niyogayna`) |
| Username | Your `POSTGRES_USER` (default `niyogayna`) |
| Password | Your existing database password from `.env` |
| JDBC URL | `jdbc:postgresql://127.0.0.1:5433/niyogayna` for the default database |

Enter username/password in DBeaver's authentication fields, choose **Test Connection**, then **Finish**. Expand **Database Navigator > connection > Databases > niyogayna > Schemas > public > Tables**; some navigator layouts omit the Databases level. The localhost binding does not expose PostgreSQL to other devices.

## Verify an installation

Check the running services and database migration from the project directory:

```bash
docker compose ps
docker compose exec backend alembic current
```

Open the frontend and sign in with the appropriate role. Use fictional applications to check upload, extraction, matching and scoring before using real applicant data. Keep the worker running when checking queues and private-file removal. An unexpected API error returns a request ID in the `X-Request-ID` response header; use it to correlate safe operational logs without sharing CV text or credentials.

For an isolated startup and restart-persistence check on Windows with Docker and Compose 2.24.4 or later:

```powershell
powershell -ExecutionPolicy Bypass -File infra/verify-clean-start.ps1 -NoCache
```

This helper creates a separate random project, fresh volumes, unique image names and random loopback ports. It checks health, migrations and fictional database/file markers after restarts, then removes only its generated containers and volumes. Add `-Keep` to retain that test installation. It does not use your normal `.env` or existing application volumes. Its private configuration is stored in ignored `.qa`; images and build cache remain. `-NoCache` may still reuse BuildKit download caches, so it does not establish a blank-machine installation.

The helper has passed syntax checks but has not been executed for the latest delivery because Docker was unavailable on the verification machine. The controlled 20-CV test completed in **32.779 seconds** with real native PDF/DOCX parsing, SQLite and deterministic AI responses. This is not a live-provider performance result. Advisor verification recorded on 25 October includes 36 scoped backend checks and all 178 frontend checks, production-image builds and disposable PostgreSQL migration/ORM/evidence lifecycle checks; the preceding broader revision recorded 606 backend cases. These are recorded results, not new runs performed while updating this README. Browser visual review, live providers/integrations, two-network media, deployed concurrency/restarts and a true blank-machine installation remain separate acceptance checks. See [verification results and repeat commands](docs/verification.md).

For demonstrations, use the [demo guide](docs/delivery.md), [reviewed presentation](docs/slide/NiyogAyna_Presentation_Guide.pptx) and [slide guide](docs/slide/README.md). The 29-slide presentation covers the eleven required sections and preserves the supplied screenshots and architecture diagrams. The local `v0.6.0-rc.1` tag identifies a delivery candidate; it does not indicate that the pending acceptance checks or presentation have occurred.

### Run automated checks

For local development, install Python 3.12 and Node.js 24. From the repository root, create the test environment; activation is optional when invoking its Python executable directly.

PowerShell:

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pip check
cd ..\frontend
npm.cmd ci
npm.cmd test
npm.cmd run build
cd ..
```

On Linux/macOS, use `python3.12 -m venv .venv`, `.venv/bin/python` and `npm` in the corresponding directories. Parsing tests also need the native dependencies described in [development](docs/development.md). Normal automated tests use temporary databases, fictional records and simulated external services; cloud API keys are not required. PostgreSQL/manual provider checks are separate and must target the documented disposable environment. Do not point destructive manual database helpers at application data.

## Troubleshooting

| Problem | Check |
| --- | --- |
| Docker cannot connect | Start Docker Desktop, use Linux containers and recheck `docker version`. |
| First build is slow or a download times out | For a Docker Hub TLS handshake timeout, retry the affected pull (for example `docker pull node:24-alpine`), check internet/VPN/proxy connectivity, then rebuild. Otherwise retry the same build. BuildKit caches and bounded download retries reuse dependencies. Use `docker compose --progress plain build backend` for readable output; avoid clearing caches during retries. |
| Port 8080/8000 is occupied | Change `FRONTEND_PORT`/`BACKEND_PORT` in `.env`, recreate affected services and update URLs. |
| API is unhealthy / a page returns 500 | Inspect backend logs and `/health/ready`; check migration revision and database health. Do not delete volumes to troubleshoot. |
| Jobs remain queued | Check the worker is running and inspect its logs. CV stages wait for all files in the current stage; later uploads wait for the next run. Navigation/logout does not stop processing. |
| Start processing is disabled | Check for new/failed CVs, an available sidebar model, approved JD/weights and unfinished existing batches. Completed work is reused rather than submitted again. |
| Assessment/report needs attention | Complete current CV matching/scoring and Q&A prerequisites, then resume the shared analysis run. Missing evidence is not invented. |
| No text models / Ollama unreachable | Configure a provider key or install a local text model; run the container-to-Ollama check in step 6, then recreate the API/worker after config changes. |
| Semantic matching fails | Confirm Ollama is reachable, `nomic-embed-text` is installed, CV text is extracted and the current JD is approved. |
| Analysis times out or rejects evidence | Review saved speaker labels and provider/model settings; choose a compatible/faster text model or ask an admin to adjust Processing limits. Long CPU inference and provider quotas can still delay completion. |
| Another device cannot join | Check reachable host IP/port, same LAN, firewall, browser secure-context exception and candidate account link. Media-only failures may need STUN/TURN. |
| Captions are delayed | Check ASSEMBLYAI_API_KEY, streaming access/credits, worker backlog and network load; both participants must renew AssemblyAI consent. The short-chunk pipeline still adds latency. |
| Invitation is not delivered | Verify SMTP/security/sender permissions and History. Resend appears only for retryable failed delivery; SMTP acceptance does not guarantee inbox arrival. Managed public mail also needs a running tunnel. |
| Blogger rejects publication | Check the token/client pairing, correct blog ID and posting permissions; renew expired authorization and recreate backend/worker. The generic error also covers OAuth refresh failures. |
| Advisor cannot build/analyze | Confirm current JD-anchored criteria, extracted CV text, an available sidebar model and a running worker. Analyze needs at least one current evidence record; refresh after source changes. Check MCP connectivity/authentication if tools fail. |
| Public website works but the call fails | Check LiveKit project settings, browser permissions and outbound connectivity. Cloudflare HTTP tunneling does not relay P2P media; a restarted Quick Tunnel also changes the public URL. |

## Development and project layout

Product requirements: [Markdown SRS](docs/srs/srs.md), [Word SRS](docs/srs/NiyogAyna_SRS.docx) and [PDF SRS](docs/srs/NiyogAyna_SRS.pdf), with requirement/acceptance traceability. Revision 1.3 documents the current implementation; Word/PDF pagination can differ between rendering applications.

Delivery references: [architecture](docs/architecture.md), [verification results and repeat commands](docs/verification.md), [demo guide](docs/delivery.md), and [planned versus actual WBS](docs/wbs-actuals.md). The recorded 20-CV benchmark uses real native file parsing with controlled AI responses; real-provider performance, a live two-device call and a blank-machine Docker installation remain acceptance checks.

Docker is the recommended installation path. For local development, use Python 3.12, Node.js 24, PostgreSQL with pgvector, and Tesseract English/Bengali data for OCR. See [development and testing](docs/development.md) and the [page-to-source map](docs/codebase-map.md) for virtual environments, local API/worker/frontend commands and isolated checks.

| Folder | Purpose |
| --- | --- |
| `backend/app/modules/` | Page/workspace modules for admin, jobs, CV workspace, interviews, Analysis & Reports, candidates and the candidate portal. |
| `backend/app/modules/jobs/feasibility/` | Advisor definitions, evidence queue, calculations, MCP client/workflow and independent demo. |
| `backend/app/modules/jobs/generation/` | JD prompts, generation workflow, output preparation and source-aware saving. |
| `backend/app/modules/jobs/workspace/` | Unified JD commands, authenticated MCP server/client, score-weight actions and combined history. |
| `backend/app/modules/cv_workspace/workflow/` | Durable job-wide CV stage coordinator and its API, guards and worker. |
| `backend/app/modules/analysis_reports/batches/interview_workflow.py` | Orchestrates the five interview analysis/report steps. |
| `backend/app/modules/analysis_reports/assessments/` | Saved assessments, comparison and HTML reports. |
| `backend/app/integrations/` | AI, mail, publishing, Google Drive and the shared requirement advisor MCP server. |
| `backend/app/worker.py` | Starts the background processing loops. |
| `backend/app/shared/` | Reusable authentication, AI queue, applications/CVs, processing policy and office scheduling. |
| `backend/migrations/` | Alembic database schema upgrades. |
| `frontend/src/features/` | Page/workspace components and their local composables, mirroring backend module boundaries. |
| `frontend/src/shared/` | Reusable UI, session/authentication, AI selection and API helpers. |
| `frontend/src/router/` | Named page routes, compatibility aliases and access guards. |
| `infra/postgres/` | PostgreSQL image build with pgvector; application logic stays in backend/frontend. |
| `docs/` | Design, innovation rationale/demo, setup details, verification records, WBS and Redmine text. |
| `docs/srs/` | Full-project SRS in Markdown, Word and PDF, with the supplied template. |
| `docs/prompt/parent_child.md` | Refined project-development parent/child prompt templates and a map to runtime prompts. |

API access is role/owner-scoped with HttpOnly session cookies. Uploads have size/format checks, private storage and isolated parsing. Malware scanning, multi-company tenancy, login throttling and account recovery are not implemented. Detailed verified behavior and remaining limits are in [foundation](docs/foundation.md) and [progress](docs/progress.md); blank-PC installation has not been rerun on every OS.

[Development](docs/development.md) | [Design and limits](docs/foundation.md) | [Progress](docs/progress.md) | [Work breakdown](docs/wbs.json) | [Model discovery](docs/model-discovery.md)

## Documentation

| Document | Contents |
| --- | --- |
| [SRS](docs/srs/srs.md) | Functional/non-functional requirements, constraints and acceptance conditions |
| [Architecture](docs/architecture.md) and [diagrams](docs/diagram/updated-2026-10-27/README.md) | System boundaries and high-/low-level views |
| [Codebase map](docs/codebase-map.md) | Page, API, service, worker and persistence locations |
| [Development guide](docs/development.md) | Native setup, integration configuration, MCP clients and test commands |
| [Public interviews](docs/public-interviews.md) | Cloudflare and LiveKit setup, private invitation access and network limits |
| [Innovation guide](docs/innovation.md) | Requirement advisor rationale, evidence semantics, tools and demonstration |
| [Privacy](docs/privacy.md) | Consent, storage, retention, erasure and external-copy limits |
| [Verification](docs/verification.md) | Dated measured results, repeat commands and open live acceptance |
| [Delivery guide](docs/delivery.md) and [presentation](docs/slide/NiyogAyna_Presentation_Guide.pptx) | Demonstration flow and illustrated slides; [PDF slides](docs/slide/NiyogAyna_Presentation_Guide.pdf) are also provided |
| [Development prompts](docs/prompt/parent_child.md) | Reusable parent objective and bounded child-task templates |
| [WBS](docs/wbs.json), [actuals](docs/wbs-actuals.md) and [progress](docs/progress.md) | Planned scope and recorded implementation/verification |

Implemented scope and verification evidence are distinct. The delivered application includes its optional features, while target-machine installation, actual provider quality/billing, sustained cross-network calls and external delivery remain subject to the checks recorded in the project documents.
