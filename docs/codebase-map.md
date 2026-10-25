# Codebase map

Start with the page below, then follow its local composable to the backend router, service and worker. Backend page modules live in `backend/app/modules`; reusable application services live in `backend/app/shared`. Frontend page modules live in `frontend/src/features`; reusable UI, authentication, AI selection and HTTP code live in `frontend/src/shared`.

## Pages and source locations

Paths in the source columns are relative to those module/feature directories. API paths are relative to `/api/v1`.

| Page | Browser path | Frontend source | Backend source | API entry |
| --- | --- | --- | --- | --- |
| Overview | `/` | `overview/` | Jobs, candidates and interview session readers | `/jobs`, `/candidates`, `/interviews/sessions` |
| Jobs and descriptions | `/jobs` | `jobs/` | `jobs/`, `jobs/generation/` | `/jobs` |
| Job Requirement Feasibility Advisor | `/jobs/:jobId/feasibility` | `jobs/feasibility/` | `jobs/feasibility/`; MCP transport in `app/integrations/recruitment_mcp.py` | `/jobs/{job_id}/feasibility` and its requirements, evidence, analyze and inspect operations |
| Publishing and application links | `/jobs/:jobId/publish` | `jobs/publishing/` | `jobs/publishing/` | `/jobs/{job_id}/application-links`, `/postings`, `/intake` and `/publish` |
| CV Extract, semantic matching and ranking | `/cv-workspace/:jobId` | `cv_workspace/CVWorkspacePage.vue`, `collection/`, `screening/` | `cv_workspace/collection/`, `screening/`, `workflow/` | `/cv-workspace`, `/cv-workspace/screening`, `/cv-workspace/workflows` |
| Synthetic applications | `/cv-workspace/:jobId/synthetic-applications` | `cv_workspace/collection/SyntheticCVPage.vue` | `cv_workspace/collection/synthetic.py` | `/cv-workspace/jobs/{job_id}/synthetic` |
| Interviews Schedule | `/interviews` | `interviews/schedule/` | `interviews/schedule/`, `schedule/invitations/` | `/interviews/sessions`, `/interviews/invitations` |
| Synthetic interview transcripts | Interviews Schedule expander | `interviews/schedule/SyntheticTranscripts.vue` | `interviews/synthetic/` | `/interviews/synthetic/jobs/{job_id}/sessions`, `/transcripts` |
| Interview room and invitation entry | `/interviews/:sessionId`, `/candidate/interviews/:sessionId` | `interviews/room/` | `interviews/room/`; shared domain access in `interviews/service.py` | `/interviews/sessions/{session_id}` and its call, identity and transcript operations |
| Analysis & Reports | `/analysis-reports/:interviewId` | `analysis_reports/AnalysisReportsPage.vue`, `analysis/`, `assessments/` | `analysis_reports/analysis/`, `assessments/`, `batches/` | `/analysis-reports/interviews`, `/analysis-reports/assessments`, `/analysis-reports/jobs/{job_id}/reviews/{kind}` |
| Candidates | `/candidates` | `candidates/` | `candidates/` | `/candidates` |
| Candidate jobs, applications and account | `/candidate/*`, `/apply` | `candidate_portal/` | `candidate_portal/`; shared application/CV records and cleanup in `app/shared/applications/` | `/candidate`, `/application-links` |
| Admin accounts | `/admin` | `admin/accounts/` | `admin/accounts/` | `/admin/users` |
| Admin processing limits | `/admin/processing-limits` | `admin/processing_limits/` | `admin/processing_limits/`; policy in `app/shared/processing/` | `/admin/processing-limits` |
| Admin office calendar | `/admin/office-calendar` | `admin/office_calendar/` | `admin/office_calendar/`; allocation in `app/shared/scheduling/` | `/office-calendar` |
| Admin company documents | `/admin/documents` | `admin/company_documents/` | `admin/company_documents/` | `/admin/documents` |
| Admin public access | `/admin/public-access` | `admin/public_access/` | `admin/public_access/` | `/admin/public-access` |
| Admin workflow diagrams | `/admin/workflow-diagrams` | `admin/workflow_diagrams/` | `admin/workflow_diagrams/` | `/admin/workflow-diagrams` |

## Shared services and entry points

- `backend/app/shared/auth/`: accounts, cookie sessions, role/ownership dependencies, password handling, deletion and the `create_admin` CLI.
- `backend/app/shared/ai/`: provider dependencies, persistent text/JD queue, events, heartbeat and retry graph. `TextGenerationWorker` dispatches general text requests or job description generation.
- `backend/app/shared/applications/`: application/CV records, private CV reads and cleanup used by intake, CV processing and interviews.
- `backend/app/shared/processing/`: server-owned deadlines and attempt limits used by multiple workers.
- `backend/app/shared/scheduling/`: office calendar settings, slot allocation and scheduling limits shared by scheduling, invitations and admin configuration.
- `backend/app/core/`, `db/` and `integrations/`: configuration/security/storage primitives, database registry/session and external service transports. Model registration is explicit in `db/models.py`.
- `frontend/src/shared/`: `auth/`, `ai/`, `components/` and `services/api.js`. Feature-specific composables sit beside the page or component that owns them.
- `frontend/src/router/routes.js`: named page routes, page permissions and bookmark aliases. `router/index.js` restores sessions and enforces navigation guards.
- `backend/app/api/router.py`: canonical workspace mounts, hidden compatibility mounts and interviewer guards. `api/body_limit.py` and `frontend/nginx.conf` protect both canonical and compatibility upload/call paths.
- `backend/app/worker.py`: starts all persistent background loops. `app/main.py` starts the API. `backend/migrations/versions/` retains the existing schema history.

## Following queued work

| Workflow | Follow these files |
| --- | --- |
| Job description generation/refinement | `jobs/generation/router.py` → `shared/ai/worker.py` → `jobs/generation/worker.py`, `workflow.py`, `service.py`, `document_output.py` |
| CV processing pipeline | `cv_workspace/workflow/router.py` → `worker.py` → `service.py`; it coordinates collection extraction/profile batches and screening match/scoring batches |
| Interview analysis/report pipeline | `analysis_reports/batches/router.py` → `worker.py` → `interview_workflow.py`; analysis uses `analysis/workflow.py` and assessment/report saving uses `assessments/service.py` |
| Synthetic interview transcripts | `interviews/synthetic/router.py` → `service.py` → `worker.py` |
| Google Drive CV imports | `cv_workspace/collection/router.py` → `drive_service.py` → `drive_worker.py` → `integrations/google_drive.py` |

`router.py` defines HTTP operations; `schemas.py` validates payloads; `service.py` owns reusable business rules; `models.py` defines tables; `worker.py` handles background work. `workflow.py` is used for actual LangGraph graphs. Persistent coordinators have their own workflow package rather than pretending to be LangGraph graphs.

## Compatibility and change boundaries

The client uses canonical workspace URLs. Older `/cvs`, `/screening`, `/cv-workflows`, `/post-interview`, `/assessments`, `/reviews`, `/invitations`, `/interview-sessions`, `/scheduling` and `/admin/diagrams` API paths remain callable through the same endpoint definitions and access dependencies; they are hidden from OpenAPI. Older synthetic-transcript paths remain compatible too. Browser aliases preserve `/cv-library`, `/interview-analysis` and `/admin/diagrams`; old scoring routes retain the selected job and ranking view.

Application URLs and mailed interview entry URLs retain their public paths. Guest-cookie recognition accepts both session API prefixes and retains the same room/operation restrictions. Database table names, migration IDs, persisted workflow keys, storage paths and environment variable names are unchanged. Rebuild API, worker and frontend together to load the new Python/JavaScript paths. No data migration or environment changes are required for this reorganization.

The diagram catalog separates reusable text retries, job description generation/refinement, interview evidence retries, CV processing order, complete interview/report order and requirement feasibility through MCP. Coordinator diagrams derive their stage order from the coordinator constants. Diagram preview height is limited to the viewport; downloaded SVGs retain their full content. The advisor uses migrations 0035-0036; rebuild API, worker and frontend together when adding it.
