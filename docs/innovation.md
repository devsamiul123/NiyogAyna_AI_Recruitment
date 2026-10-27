# Job Requirement Feasibility Advisor

Status: implemented for Module 8 on 25 October 2026. This document records the agreed plan and delivered design; exact automated verification and remaining external acceptance are recorded in progress.md and verification.md.

## Purpose and boundaries

Help the owner of a job discover combinations of requirements that sharply narrow the evidence-supported applicant pool. Compare small, explicit changes while retaining essential requirements. Every count refers to that job's CVs with successfully extracted nonempty text, not the wider labour market or a prediction of future applications. The advisor never chooses candidates, changes hiring scores, edits a JD or publishes a post automatically.

### Innovation rationale

Recruitment software normally asks whether an applicant satisfies a job description. This advisor also asks whether the combination of requirements is creating a bottleneck in the employer's current applicant pool. A recruiter may see many individually suitable CVs but very few that document every requested skill together. An overall match score does not explain whether a narrow result comes from one scarce requirement, a combination of otherwise common requirements, or incomplete evidence.

The proposed feature makes that distinction visible. The recruiter confirms a small set of requirements from the saved job description, identifies which are mandatory and locks criteria that must remain unchanged. The system extracts requirement-specific evidence from saved CV text. Each assessment distinguishes supporting evidence, explicit evidence of a gap and insufficient information. Exact source excerpts remain available for review; a missing statement is not treated as proof that a person lacks a skill.

A deterministic analysis then reports the baseline, requirement coverage, and single or paired changes that would expand the evidence-supported pool. Experience requirements can be simulated at a lower explicit threshold only when the CV contains a directly stated number of years. The output shows both the gain and the requirements being changed, so the recruiter can judge the trade-off. Locked criteria are preserved. Every result records the job version, requirement revision, job applicants and evidence snapshot; changes make previous results visibly outdated.

MCP is the shared execution boundary for this analysis. The application uses a real MCP client to discover and invoke the same bounded tools available to an independent client. Those tools retrieve owner-authorized data, run the calculations and return structured evidence. The application records actual tool calls rather than maintaining a second calculator beside a demonstration-only server. This makes the feature independently testable and reusable without coupling external clients to database tables or UI components.

This feature was prioritised because it adds a recruiter-side decision aid to the existing CV collection and JD workflow. A general chatbot would duplicate existing evidence readers, while a timed assessment would introduce a separate candidate testing lifecycle. The advisor instead uses the platform's saved data to answer a new question with measurable outputs. Its limits remain explicit: CV statements are unverified, extraction can be wrong, small or incomplete pools are inconclusive, and essential job requirements need professional judgement. Recruiter review remains necessary before any change.

## Recruiter workflow and UI

1. Open Requirement advisor from job details or its CV workspace; retain the existing Back to job navigation and shared sidebar AI selection.
2. Click **Draft from JD** to send the saved JD to the selected sidebar text model, or add requirements manually. The AI is instructed to propose only CV-evidenced candidate skills, experience, education and certifications, excluding company information and employment conditions. Review up to ten suggestions with exact JD excerpts, kind and mandatory/desirable settings; essential locks remain a recruiter decision. Invalid excerpts, unsupported numeric thresholds and protected criteria are omitted with warnings. Drafting uses the admin timeout and does not save requirements or build CV evidence. Confirm the reviewed requirements explicitly. Experience criteria specify a minimum present in their excerpt; JD or requirement changes during drafting require a refresh.
3. Only CVs with successfully extracted nonempty text are included, regardless of upload source. Pending, failed or empty text extraction is excluded from readiness, evidence pages and calculations. Extract text in Applied Jobs to add those CVs to the advisor.
4. Build the evidence matrix using the selected text model and admin limits. This is explicit background work, survives navigation/restart, reuses current evidence and supports cancellation/retry. No model is invoked merely by visiting the page.
5. Analyze the pool through MCP. Show evidence-supported, explicit-gap and unresolved counts with full-width per-requirement coverage. The automatic Requirement bottlenecks section is removed from the workspace; use the custom simulation below to explore changes. The MCP calculation contract still supports automatic single/pair scenarios for compatible clients.
6. Explore a custom simulation across any unlocked mandatory requirements in the confirmed set (up to ten changes), retaining at least one mandatory requirement. Select each requirement and click **Mark as desirable**; for experience criteria, optionally choose **Lower experience instead** and enter a lower threshold. Added requirements leave the selection list until removed. Report counts and supporting source records, not a hiring recommendation or a probability. Automatic bottleneck suggestions still test single/pair changes.
7. Inspect source evidence in the existing drawer pattern. Incorrect/ambiguous evidence can be reviewed through a source-linked correction, with provenance retained. Never accept a positive assertion without a valid saved excerpt.
8. Review a suggested change in the existing JD editor. The advisor supplies a review note, not an automatic rewritten/published JD. Existing version, approval and scoring staleness rules continue to apply.

Use compact panels, native controls, responsive two-column coverage/scenario layouts, collapsed execution history and explicit busy/error/empty/stale states. Technical MCP traces belong in expandable execution details, not the primary recruiter flow.

## Evidence and calculation contract

- Baseline criteria are recruiter-confirmed, job-related and anchored to the current JD. Protected-trait criteria are rejected. A locked criterion must be mandatory and cannot be changed in simulations.
- A cell is supported, not_supported or unknown. Supported/not_supported cells require a location and exact quote in the saved CV input; malformed, missing or unsupported references become unknown with warnings. Experience values must occur explicitly in the cited excerpt; no dates-to-years inference or guessing.
- An applicant is evidence-supported when every mandatory criterion is supported. Any explicit gap puts the record in the gap group; otherwise it is unresolved. Desirable criteria do not exclude records. These categories describe documents, not verified ability or final eligibility.
- Use deterministic set/count calculations for the baseline, leave-one-out gains, paired bottlenecks and simulations. Within the extracted-text pool, missing or stale AI evidence remains unknown; it does not exclude the CV. Use the same fixed pool denominator throughout a run. Newly extracted CVs change the snapshot and make previous results outdated; an unextracted upload alone does not.
- Default single/pair suggestions make only unlocked mandatory criteria desirable. Custom experience reductions reuse cited numeric evidence. Never suggest dropping every mandatory criterion.
- Snapshot job version/content, requirement revision, CV identities/revisions/text and current evidence. Every MCP call rechecks ownership and snapshot consistency. Stale or deleted sources stop a mixed-snapshot result.
- Cap requirements and explicit custom changes at 10, CVs at the existing 1,000/job limit, evidence dispatch at 100 CVs/request and evidence pages at 10 records. Custom changes cannot remove every mandatory requirement or change locked criteria. Bound model input/output, tool output, tool-call duration, concurrent analysis and persisted history.

## One purposeful MCP server

The four previous recruitment tools in app/integrations/recruitment_mcp.py have been replaced with this advisor tool set. There is one server entry point and the existing optional CLI login/logout mechanism.

| Tool | Responsibility |
| --- | --- |
| describe_applicant_pool | Establish a current snapshot with population/readiness counts, confirmed criteria and provenance. |
| find_requirement_bottlenecks | Calculate coverage, baseline and single/pair changes from that snapshot. |
| simulate_requirement_changes | Validate and calculate an explicit what-if change set against the same snapshot. |
| get_requirement_evidence | Return a small page of source-linked, identity-minimised evidence for a criterion. |

The backend workflow launches a stdio MCP client and calls these tools. Tools fetch a bounded evidence context through authenticated application endpoints and perform deterministic analysis inside the MCP server. The application consumes these structured outputs and saves their call trace and snapshot. There is no silent direct-service calculation fallback if MCP fails. The independent CLI/client uses the same tools and calculation engine.

An in-app run passes only the current interviewer's expiring session to its own subprocess; it never borrows a shared administrator or another interviewer's session file. Recheck role and job ownership on every tool request. Keep credentials out of protocol results, UI, prompts and logs. The MCP process receives no provider keys. CLI sessions remain private files. MCP exposes no arbitrary SQL, URLs, shell operations, candidate actions, JD mutation or publication tools.

MCP is replaceable technology, as any protocol is. Its concrete value here is a single discoverable, typed, permission-checked analysis capability usable by the web host and independent AI clients, with parity tests proving that both execute the same tools.

## Implementation layout and persistence

- Backend: modules/jobs/feasibility/{models,schemas,service,evidence,analysis,worker,workflow,router}.py. Services manage owner-scoped definitions, evidence, snapshots and report history; analysis.py is the pure tool-side calculator. client.py owns MCP orchestration; demo.py is an independent read-only host. The evidence loop runs in app/worker.py and explicit models load through db/models.py.
- Frontend: features/jobs/feasibility/{RequirementAdvisorPage.vue,useRequirementAdvisor.js,...}. /jobs/:jobId/feasibility is a protected named route with entry links from existing job/CV pages. Shared API, AI selection, progress and drawer components are reused.
- Persistence: one versioned configuration per job, source-fingerprinted evidence per CV/configuration and bounded advisor run history. Foreign keys cascade with jobs/CVs. Migration 0035 preserves all existing records. No replacement of original CVs, scores or assessments.
- Reuse mcp==2.3.0, the current LangGraph/SQLAlchemy stack and NIYOGAYNA_MCP_API_URL. API and worker must be rebuilt together. No additional cloud service, MCP listener, external posting or database credentials in the browser.

## Delivery tasks and acceptance

Follow the six tasks under WBS 8.2, committing each completed task on the current branch with the exact feature title and task-specific details. Do not mark later work complete in earlier commits.

Acceptance covers exact counts for interacting requirements, unknown versus explicit gaps, locks and numeric changes, stale sources, all-source applicant coverage, permissions, bounded inputs/outputs, source grounding, cancellation/recovery, migration/ORM equality and deletion. A real stdio SDK client must discover/call the tools; application runs must also traverse MCP and record calls. UI checks cover the connected workflow, evidence drawer, changing jobs, busy/stale/error states and existing navigation. Use fictional fixtures and clearly separate automated checks from browser/live-model/deployed checks.

The demonstration uses a small fictional pool where individually common requirements rarely occur together. Show a baseline, a pair bottleneck, a custom scenario, source evidence, an unchanged locked requirement, a stale snapshot after a source edit, and the same MCP result from an independent client. No real applicant analysis is required for verification.

## Running and demonstrating the delivered feature

1. Rebuild API, worker and frontend together after existing work has drained: `docker compose up --build -d --wait`. Migration 0035 adds the three advisor tables; migration 0036 removes the obsolete report pool column while preserving report data. Previous separate-pool analyses remain in history as outdated; re-analyze the full job cohort. Existing jobs/CVs/scores are preserved; rollback below migration 0035 removes advisor data only.
2. Open a saved job, choose **Requirement feasibility**, draft or add individual JD criteria and confirm their excerpts, mandatory flags and essential locks. Drafting is a local starting aid, not semantic requirement extraction; split compound requirements yourself.
3. Collect fictional CVs through the existing synthetic application generator for that job, extract their text in Applied Jobs, then open the advisor, which includes only CVs with extracted nonempty text. Select an available text model and click **Build evidence**. Current evidence is reused; cancelled/failed records can be explicitly retried. Large pools dispatch in batches of at most 100; repeat Build evidence until the desired records are current.
4. Click **Analyze pool**, review coverage, unknowns and interacting changes, then open **Evidence**. Check the original source CV before accepting or correcting an extraction. Explore a custom lower experience threshold or desirable requirement while retaining locks.
5. Choose **Review JD change**. The existing manual editor opens with a review note and the unchanged saved JD. Only your explicit edit/save changes it; existing approval/scoring staleness rules then apply. Return to the advisor to see the previous result marked outdated.
6. Open **Calculation details** to inspect actual tool discovery/calls. Independently authenticate the CLI and run the same MCP workflow, replacing the job UUID:

```powershell
docker compose exec backend python -m app.integrations.recruitment_mcp --login
docker compose exec -T backend python -m app.modules.jobs.feasibility.demo --job-id JOB_UUID
```

The JSON result includes the same snapshot, baseline, findings and safe tool trace as the web workspace, without saving another analysis run. Requirement IDs are in `result.pool.criteria`. To demonstrate all four tools, use two unlocked IDs and one evidence ID from that result:

```powershell
docker compose exec -T backend python -m app.modules.jobs.feasibility.demo --job-id JOB_UUID --make-desirable AWS_ID --make-desirable EXPERIENCE_ID --evidence PYTHON_ID
docker compose exec backend python -m app.integrations.recruitment_mcp --logout
```

The deterministic six-record calculation fixture has three criteria: Python (locked), AWS, and five explicit backend years. Baseline is 1 supported / 3 explicit gaps / 2 unresolved; making AWS and experience desirable yields 4 supported, a gain of 3 and 2 beyond the better single change. A custom three-year threshold alone supports 2. These exact figures are verified fixture results, not promises for generated or real CVs.

No new API keys are required. Keep `NIYOGAYNA_MCP_API_URL=http://127.0.0.1:8000` for the standard Compose backend and the existing private `NIYOGAYNA_MCP_SESSION_FILE`. In-app runs authenticate with their current browser session; only independent clients require CLI login. Evidence extraction uses the already configured text provider. See [developer setup](development.md#read-only-recruitment-mcp) for compatible client JSON and local Python setup.

The application limits analysis to ten confirmed criteria, 1,000 CVs, ten custom changes, ten evidence records per page, three concurrent analysis/source requests and a 90-second analysis deadline. At least one mandatory criterion must remain; locked criteria cannot change. It keeps the latest 30 completed reports per job and returns ten in history. Interrupted runs become failed rather than polling indefinitely. Quotes establish traceability, not semantic correctness or factual truth: recruiters must review ambiguous relevance, compound criteria and model errors. Browser visual layout, actual provider quality and deployment-specific concurrency require separate acceptance.

## Documentation audit

| Document | Decision and current role |
| --- | --- |
| document.md | Keep: authoritative assignment requirements; do not merge or rewrite the source specification. |
| wbs.json / wbs-actuals.md | Keep separately: machine-readable planned hierarchy versus actual verification/effort limits. Update Module 8 and remove the outdated blanket deferral. |
| foundation.md / progress.md | Keep separately: implemented design/limits versus dated verification history. Avoid copying the innovation plan into either. |
| architecture.md / codebase-map.md | Keep: runtime/data boundaries versus page-to-source navigation. Update their MCP description after implementation. |
| development.md | Keep: detailed developer/setup/reference commands; replace old MCP instructions when the server changes. |
| model-discovery.md | Keep: focused provider/model discovery behaviour that would otherwise obscure the main setup guide. |
| public-interviews.md | Keep: optional public media/tunnel setup with distinct deployment requirements. |
| privacy.md | Keep: concise data handling/deletion limits for operators and candidates. |
| verification.md / delivery.md | Keep separately: repeatable verification evidence versus a presentation/runbook. Date old results explicitly and update the deferred-innovation demonstration step. |
| module3-plan.md | Removed after merging its lasting participant/consent/verification guidance into architecture.md. It was an old implementation checklist, not a needed module-specific design document. Current design and completion already live in foundation/progress. |
| innovation.md | Keep: this feature's scope, rationale, architecture, implementation plan, acceptance and demo. |

Most files are logical audience-specific documents; combining them into the already long development/foundation/progress files would make navigation harder. Redmine output, the assignment PDF/fixtures and presentation artifacts retain their separate purposes and are not regenerated by this work.
