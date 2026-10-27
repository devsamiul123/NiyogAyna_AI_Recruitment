# Parent and child prompts for NiyogAyna development

These refined templates condense the project requests and corrections from the development conversation into reusable instructions. They describe the final intended scope rather than reproducing historical messages verbatim. They are development prompts, not a record that these exact words were originally submitted or that the application runs a parent/child agent architecture.

A parent prompt defines the complete objective and standing constraints. A child prompt narrows one feature or correction, supplies its dependencies and states how completion will be checked. Runtime application prompts are separate Python code; their locations are listed at the end.

## Parent prompt

```text
Build NiyogAyna, an AI-assisted recruitment workspace for administrators,
interviewers and candidates. Support the journey from company information and
job-description creation through CV collection, screening, interview scheduling,
video calls, transcript analysis, candidate comparison and printable reporting.
Include a Job Requirement Feasibility Advisor that explains how confirmed JD
requirements affect the evidence-supported applicant pool.

Use Vue 3 Composition API, FastAPI, SQLAlchemy, PostgreSQL/pgvector and LangGraph
where explicit AI workflow stages are useful. Run slow work in durable background
queues, separate from HTTP request handling. Package the application, database,
worker, Ollama models and tunnel dependencies with Docker Compose.

Before changing an area, inspect its implementation, docs/foundation.md and the
relevant WBS tasks. Reuse working behavior and preserve stored records. Organize
code by workspace, place reusable business rules in shared services and external
transports in integrations. Add migrations for database changes.

Enforce roles, job ownership, source/version consistency, private file storage,
explicit consent and bounded processing. Treat uploaded documents and retrieved
text as untrusted evidence. Require explicit approval for publication and preserve
human responsibility for recruitment decisions. Keep credentials out of source,
browser payloads, prompts and logs.

Make the interface compact and understandable: shared controls, horizontal stage
progress, one central action where practical, unified queues/history and drawers
for details. Support empty, running, failed, cancelled, stale and completed states.

Implement each requested feature fully. Run relevant isolated checks, state what
passed and what remains unverified, and update project records. Use fictional test
data. Commit feature-sized work only when requested, using the required WBS title
or a descriptive Update/Refactor tag with a detailed body.
```

## Child prompt pattern

```text
Objective: Implement or correct [feature] within [workspace].
Context: Read [relevant WBS IDs and source files]; preserve [existing behavior].
Behavior: Specify inputs, eligibility, processing order, outputs and failure states.
Boundaries: State access, privacy, source/version and external-service constraints.
Acceptance: List observable outcomes and the checks needed to verify them.
Delivery: Update essential project records and report verified results and limits.
Commit: Commit only when requested, using the exact specified title and a body.
```

## Feature child prompts

### 1. Foundation and account access

```text
Create the API, Vue application, PostgreSQL schema and separate worker deployment.
Support candidate registration, staff creation by administrators and role-specific
navigation. Use revocable server-side sessions in HttpOnly cookies and enforce
job ownership on every protected path. Matching an email must not establish access.
Provide migrations, readiness checks, safe errors and a documented first-admin CLI.
Verify anonymous, wrong-role, expired-session and other-owner requests with
isolated records. Do not introduce default administrator credentials.
```

### 2. Company documents and JD generation

```text
Allow administrators to upload private PDF/DOCX company documents. Validate files,
extract located text, persist processing state and retrieve relevant company
excerpts for an owned job. Generate one complete Markdown JD with source/model
provenance, then request short missing-information suggestions separately.
Treat retrieved text as data, not instructions; omit unsupported factual claims.
Preserve the current JD when generation fails or its sources/version change.
Verify source scoping, retry behavior, stale saves and output limits.
```

### 3. Unified JD workspace and MCP actions

```text
Combine the saved JD, one compact instruction input, score weights, application
links, publishing and history in the JD workspace. Show five visible stages:
generate/save, approve, open applications, start live link and publish.
Route explicit commands through authenticated job-workspace MCP tools. Support
bounded dependent actions and one, two or three requested score percentages;
rebalance only unspecified categories so the total is 100. Validate external
application/Google Form links without requiring a tunnel. Recheck ownership,
version and prerequisites for each action; stop a sequence on failure.
Publication must be explicitly requested and must use approved saved content.
```

### 4. CV collection and extraction

```text
Collect candidate uploads and interviewer bulk uploads under their job. Accept
validated PDF/DOCX files, keep originals private and extract text in the worker.
Use OCR for supported images/scans and preserve source locations. Save text before
AI summarization so a slow model does not delay text availability.
Provide per-file/batch progress, single/batch retries and cancellation. Later
uploads must wait for another explicit run; leaving or signing out must not stop
submitted processing. Summarize into eight nullable plain-text CV categories,
without invented facts or a deeply nested profile schema.
```

### 5. Semantic matching and ranking

```text
Use the selected job description as the semantic query; do not add a separate
search page or query input. Embed job requirements and CV text/summaries through
Ollama and store job-scoped vectors in pgvector. Use stable per-CV thresholds,
independent of the number of other CVs in a batch.
Score only current matching/close CVs. Extract source-backed contact information,
evaluate technical skills, experience and qualifications, and calculate the
weighted total in backend code. Ground standout claims in CV evidence.
Combine collected CVs and rankings into one list, queue, history and result drawer.
```

### 6. Scheduling, invitations and office calendar

```text
Schedule current scored applicants through Candidates, Date & time and optional
Email preview stages. Administrators define common office hours/lunch, weekly
closures, dated holidays, exceptions and a maintained date range. Allocate whole
slots within available windows; disabled rules allow any future appointment.
Allow repeated rounds for a candidate/job and prevent duplicate appointments.
Preview editable plain-text invitation templates with validated placeholders;
create/reuse sessions and queue confirmed emails atomically. Offer Resend only for
retryable failed delivery. Support selected session deletion with related-data
cleanup while preserving other rounds and the candidate account.
```

### 7. Interview calls, public links and transcription

```text
Support authorized interviewer/candidate audio/video calls, device controls and
reconnection. Use browser WebRTC locally and optional LiveKit Cloud for external
media. Manage Cloudflare application exposure and capture its current public URL.
Issue single-use invitation grants for one room rather than a full account login.
Capture separate interviewer/candidate tracks after both participants consent.
Use AssemblyAI Universal streaming selected through environment settings; save
final labelled turns and show newest captions only to the interviewer.
Bound queues/provider sessions, discard failed raw audio with a visible gap and
revoke access on expiry, completion, replacement or deletion as applicable.
```

### 8. Unified interview analysis and reports

```text
Provide one job-scoped workflow for Q&A, CV claims, interview scoring, interview
quality and consolidated assessment/reporting. Complete each stage for all selected
rounds before advancing. Reuse current successes and resume incomplete work.
Allow nullable findings, distinguish no-interview/uncertain conversations and
validate retained quotations and speaker references. Greeting-only evidence must
produce a completed low-evidence quality result rather than block the stepper.
Show compact results in one right-side drawer. Compare every eligible complete
round, including repeated candidates and labelled synthetic/real rounds; exclude
stale or partial results. Keep component scores and missing evidence explicit.
```

### 9. Synthetic demonstration data

```text
Generate configurable fictional PDF/DOCX CVs and optional candidate applications
under a chosen job. Show newly generated account credentials once and store only
password hashes. Reset the form after submission to prevent accidental duplicates.
In Interviews, generate varied fictional Q&A from the saved CV and JD for selected
existing empty scheduled sessions. Save into those sessions and label them Dummy.
Exclude sessions with participant activity or existing transcripts; recheck before
saving and cancel pending invitations after successful generation. Synthetic
results must not be presented as real attendance or candidate performance.
```

### 10. Requirement feasibility innovation

```text
Build a recruiter-reviewed Job Requirement Feasibility Advisor for an owned job.
Use an explicit selected-model Draft from JD call to propose qualifications, not
company background, salary or employment conditions. Validate exact JD excerpts
and explicit experience thresholds, then require manual confirmation of up to ten
criteria with mandatory/desirable status and optional essential locks.
Include only CVs with successfully extracted nonempty text across upload sources.
Build source-linked supported/gap/unknown evidence; missing evidence stays unknown.
Calculate counts and custom changes through authenticated read-only MCP tools.
Allow changes across unlocked criteria while retaining at least one mandatory
criterion. Show coverage and custom simulations without a bottleneck UI panel.
Review JD change passes a note to the editor; it must not alter saved JD/scores.
```

### 11. Durable orchestration and compact UI corrections

```text
Review an existing workspace before adding a second view or queue. Use shared
provider/model selection in a collapsible sidebar item, admin-managed processing
limits and a single central start action for dependent stages. Finish a stage
across the saved cohort before moving forward; display processed and passed counts.
Use compact searchable rows, fixed-height scrolling lists, consistent stage
components, expandable history and consolidated result drawers. Preserve access,
eligibility and cancellation rules while removing redundant UI and unused code.
Verify behavior, late responses and navigation cleanup, not appearance alone.
```

### 12. Privacy and backend guardrails

```text
Audit existing protection before adding duplicate safeguards. Keep original CVs
private, validate upload formats/limits, bound parsing/OCR/model work and treat
document text as untrusted evidence in prompts. Do not execute generated commands.
Validate structured output and exact evidence where the workflow requires it.
Protect mutations through roles, ownership and source/version checks.
Implement confirmed candidate erasure with transactional linked-record removal
and durable file cleanup. Enforce temporary audio/OCR retention while workers run.
Document external-provider, email, backup and export deletion limits. Test with
fictional records and do not claim prompt rules guarantee model correctness.
```

### 13. Portable Docker delivery

```text
Remove host-only runtime dependencies from the standard installation. Run frontend,
API, worker, PostgreSQL/pgvector and Ollama through Compose with named volumes.
Automatically install nomic-embed-text:latest, llama3.2:3b, qwen2.5:3b and
qwen2.5:0.5b on first setup; reuse existing models and expose a download-disable
option. Fail dependent startup when model setup fails. Keep Ollama internal.
Bundle managed cloudflared with the backend, provide named-tunnel and optional
NVIDIA overlays, and retain external LiveKit/AI/mail credentials server-side.
Document fresh installation, upgrades, restart persistence and data restoration.
```

### 14. Final documentation and submission

```text
Synchronize the README, current SRS, architecture, demonstration slides and project
records with implemented behavior. Explain installation from a blank computer,
configuration, first accounts, workflows, source layout, data storage and limits.
Follow the supplied SRS template and visually verify document pagination.
Prepare Redmine creation/submission text only when requested, using exact WBS names
and actual verification. Refine development prompts into reusable parent/child
templates without claiming they are verbatim historical messages. Separate measured
runtime/token results from workload budgets and never invent observed outcomes.
```

## From prompts to implementation

| Development concern | Main implementation area |
| --- | --- |
| Access and sessions | `backend/app/shared/auth/` |
| Company evidence | `backend/app/modules/admin/company_documents/` |
| JD generation | `backend/app/modules/jobs/generation/` |
| JD tools and natural-language commands | `backend/app/modules/jobs/workspace/` |
| CV parsing and profiles | `backend/app/modules/cv_workspace/collection/` |
| Matching, contact extraction and scoring | `backend/app/modules/cv_workspace/screening/` |
| Complete CV stage coordinator | `backend/app/modules/cv_workspace/workflow/` |
| Scheduling and invitations | `backend/app/modules/interviews/`, `backend/app/shared/scheduling/` |
| Analysis and reports | `backend/app/modules/analysis_reports/` |
| Requirement advisor | `backend/app/modules/jobs/feasibility/` |
| External transports | `backend/app/integrations/` |

## Runtime LLM prompt locations

The application composes task instructions and source data at runtime. These are
the actual source locations to inspect when changing an AI response contract.
Some tasks use plain Markdown/text and others use JSON; there is no single universal
parent prompt sent to every model call.

| Task | Prompt source |
| --- | --- |
| Full JD and missing-information review | [`document_output.py`](../../backend/app/modules/jobs/generation/document_output.py): `compose_document_prompt`, `compose_information_prompt` |
| JD action routing | [`workspace/router.py`](../../backend/app/modules/jobs/workspace/router.py): `chat` |
| Eight-category CV summary | [`collection/profile.py`](../../backend/app/modules/cv_workspace/collection/profile.py): `extract_profile` |
| Candidate contact and scores | [`screening/analysis.py`](../../backend/app/modules/cv_workspace/screening/analysis.py): `extract_contact`, `score_cv` |
| Q&A, claims, scoring and quality | [`analysis/analysis.py`](../../backend/app/modules/analysis_reports/analysis/analysis.py) |
| JD requirement draft | [`feasibility/drafting.py`](../../backend/app/modules/jobs/feasibility/drafting.py) |
| Requirement evidence | [`feasibility/evidence.py`](../../backend/app/modules/jobs/feasibility/evidence.py) |

The advisor's counts/simulations, weighted CV total, consolidated assessment and
report rendering use backend logic rather than asking an LLM to invent totals.
The prompts guide generation; server authorization, validation, persistence and
source checks enforce the application boundaries independently.
