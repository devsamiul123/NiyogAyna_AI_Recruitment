# As-built architecture

```mermaid
flowchart LR
    I[Interviewer browser] --> N[Nginx / Vue application]
    C[Candidate browser] --> N
    A[Administrator browser] --> N
    N -->|same-origin HTTP and WebSocket| API[FastAPI API]
    I <-->|WebRTC media| C
    API --> PG[(PostgreSQL + pgvector)]
    API --> FILES[(Private CV and document volumes)]
    W[Single background worker] --> PG
    W --> FILES
    W --> TEXT[Configured text model providers]
    W --> EMB[Ollama embeddings]
    W --> STT[Local Whisper or Groq transcription]
    W --> EXT[SMTP / publishing / Google Drive]
    CLIENT[Compatible MCP client] -->|stdio| MCP[Requirement advisor MCP server]
    API -->|stdio tools with current interviewer session| MCP
    MCP -->|authenticated existing APIs| API
```

See the [page-to-source map](codebase-map.md) for current folders, named browser routes, API prefixes and compatibility paths.

## Code ownership

| Area | Entry points and responsibilities |
| --- | --- |
| API and access | `backend/app/main.py`, `api/router.py`, `shared/auth/`: same-origin sessions, role checks, safe errors and job ownership. Session tokens are opaque; only their hashes and expiry are stored. |
| Persistence | `db/session.py`, `db/base.py`, `db/models.py`; feature-owned `models.py` and Alembic `migrations/versions/`. The API applies migrations before serving. |
| Worker | `app/worker.py` starts feature-owned loops. Queues, source snapshots, attempts and results live in PostgreSQL. One worker/API process is supported. |
| Jobs and RAG | `modules/jobs/` owns generation routes, JD graph, evidence/output helpers, editing and approval. `modules/admin/company_documents/` owns company upload, parsing, chunks and lexical source retrieval. |
| Requirement advisor | `modules/jobs/feasibility/` owns confirmed criteria, source-checked evidence, report history and the MCP client/workflow. Its worker extracts grounded cells; calculations execute inside the single MCP server. The web host and independent demo/client consume the same four tools. |
| CV intake and processing | `shared/applications/` owns application links/private-file cleanup. `modules/cv_workspace/collection/` owns upload, Drive import, text/OCR, nullable summaries, synthetic data and the durable four-stage coordinator. |
| Semantic matching/scoring | `modules/cv_workspace/screening/`: 768-dimensional Ollama embeddings, pgvector documents/chunks, job-scoped matching and evidence-backed weighted scores. Each CV is compared with the approved JD and fixed thresholds, independently of cohort size. Only matching/close CVs pass to scoring. |
| Scheduling and mail | `shared/scheduling/` validates the office calendar and finds slots. `modules/interviews/schedule/router.py` creates repeated rounds. `modules/interviews/schedule/invitations/` queues delivery and session links; `integrations/mail.py` sends SMTP messages. |
| Calls/transcripts | `frontend/src/features/interviews/room/useInterviewCall.js` uses browser WebRTC. `interviews/room/signaling.py` relays SDP/ICE over WebSockets, not media. The host captures separate participant tracks; `transcript_worker.py` saves labelled text and clears raw audio. |
| Analysis and reports | `modules/analysis_reports/analysis/` owns four evidence-validated analyses. `modules/analysis_reports/batches/` coordinates those analyses and the deterministic assessment step. `modules/analysis_reports/assessments/` owns saved results, comparisons and report export. |
| Integration boundary | `app/integrations/` holds provider, SMTP, platform and Drive transports. `recruitment_mcp.py` provides bounded read-only tools using existing owner-scoped APIs. It cannot write records, mail candidates or execute SQL. |
| Frontend | `src/features/` owns page/feature components, feature-local composables own request/state behavior and `src/shared/` owns reusable authentication, AI selection, UI and HTTP helpers. The sidebar AI selection is shared; each new queue submission snapshots it. Speech and embeddings have independent configuration. |

## Durable processing

Applied Jobs snapshots the current CV set, job version, selected text model and admin processing limits. The coordinator completes extraction for every eligible file, then summaries, semantic matching and finally scoring. It dispatches existing queues in sub-batches of up to 100 and saves their IDs transactionally. Successful work is reused. Failed files do not pass forward; later uploads wait for another explicit run. Source/ownership changes stop affected work, and cancellation prevents late output from overwriting saved results.

Analysis & reports processes completed rounds through Q&A, CV claims, interview scores, interview quality and assessment/report saving. Missing evidence and failures remain visible. Current saved steps are reused; source fingerprints make outdated results explicit. The assessment step combines saved evidence without another LLM call. Human review remains necessary.

LangGraph graphs live in `shared/ai/workflow.py`, `modules/jobs/generation/workflow.py`, `modules/jobs/feasibility/workflow.py` and `modules/analysis_reports/analysis/workflow.py`. The advisor graph establishes a snapshot, finds bottlenecks, optionally simulates changes and validates report consistency using MCP outputs. MCP calls read only dedicated owner-scoped context/evidence endpoints; these endpoints do not start another graph. Persisted database coordinators manage bulk progression outside those graphs. Queue recovery is feature-specific; interrupted text generation may require retry, while CV/review coordinators resume from saved state. This is not distributed LangGraph checkpoint recovery.

## Storage and deletion

PostgreSQL stores business records, vectors, queues and transcript text. Named volumes keep original CVs, company documents, local speech models, the identity encryption key, MCP session files and logs. CVs are private UUID-based PDF/DOCX files outside the web root. Recreating containers reuses volumes; deleting volumes destroys that deployment's stored data.

Candidate erasure locks owned records and removes linked applications/CVs/rounds and derived results. Private-file cleanup is queued in the same transaction. Minimal Drive import IDs can remain as deduplication tombstones; the importer never deletes external Drive files. Raw audio and OCR scratch retention depend on running cleanup processes. See [privacy limits](privacy.md) and [verified results](verification.md).

## Deployment limits

Compose exposes the frontend on port 8080 by default and binds the backend and PostgreSQL host ports to loopback. LAN HTTP needs browser secure-origin exceptions for testing; an exposed deployment needs HTTPS, secure cookies and suitable ICE/TURN configuration. WebSocket room state is in one API process. There is no built-in multi-instance signaling, automatic hiring decision or guarantee of model fairness. The latest delivery's PostgreSQL concurrency, real media call and cold-machine installation checks remain open.

## Interview design and verification boundaries

Interview sessions link explicit candidate accounts and owned jobs; participation, join/start/end state and transcript access remain server-authorized. Microphone/camera capture requires participant consent, channels retain speaker attribution, and optional identity references require separate consent and scoped disclosure. Automated signaling/capture tests do not establish real camera, microphone or multi-device media quality; record those checks separately. The former module3-plan implementation checklist has been retired; current design and completion are recorded in foundation.md and progress.md.
