# Current architecture diagrams

Reviewed against the implementation on **27 October 2026**. The original SVG/PNG files in the parent folder are preserved.

| Diagram | Editable vector | PNG export |
| --- | --- | --- |
| Recruitment journey and feasibility advisor | [High-level SVG](High_Level_Diagram.svg) | [High-level PNG](High_Level_Diagram.png) — 3150 × 1995 |
| Runtime, processing, integrations and persistence | [Low-level SVG](Low_Level_Diagram.svg) | [Low-level PNG](Low_Level_Diagram.png) — 3540 × 2940 |

The revised design follows the original two-part high-level layout and the low-level diagram's varied rectangular/square groupings. Large line icons and the original technology logos replace lengthy descriptions; related features share compact nodes. SVG text remains editable and selectable. Both formats are self-contained, with no remote assets. Prefer SVG for PDF export when supported, or use PNG. The detailed diagram is best viewed at full size or on a separate landscape page.

## What needed updating

| Earlier diagram | Current implementation shown |
| --- | --- |
| LinkedIn / X publishing | Blogger / Bluesky, approved/open job prerequisites and saved publication state. |
| Candidate uploads only | Candidate and interviewer uploads, synthetic applications, and explicit Google Drive / connected Google Form imports. |
| A generic JD creation step | Company-document lexical RAG, JD generation/review, approval, score weights, application links and the unified job workspace. |
| One generic screening graph | Durable extraction/OCR → AI summary → semantic matching → scoring progression. Each CV is matched against its JD using fixed thresholds; only matched/close CVs proceed to scoring. |
| Separate PostgreSQL and VectorDB services; CVs described as database files | PostgreSQL with the pgvector extension holds records, vectors, queues and results. Original CVs and company documents use private named volumes. |
| Generic STT and diarization | Interviewer-browser capture of separate participant tracks, PCM upload, a transcript worker and AssemblyAI. Speaker labels follow the tracks; temporary audio is cleaned up. |
| WebRTC without public-access detail | Optional Cloudflare application tunnel and P2P or LiveKit media. Application traffic and media transport have distinct routes. |
| A simple invitation step | Office calendar, repeated interview rounds, SMTP delivery and room-scoped guest access. |
| Generic post-interview scoring | Q&A, CV claims, interview scoring and interview quality, followed by deterministic saved assessment, same-job comparison and printable reports. |
| No MCP / innovation path | Authenticated job-workspace action tools plus the separate read-only Job Requirement Feasibility Advisor: evidence, coverage, bottlenecks, bounded scenarios and recruiter-reviewed JD changes. |
| Generic background jobs | Separate API and worker containers sharing the backend image, database-backed queues, persisted batch stages and feature-specific recovery. |

## Source references

- [Compose services and volumes](../../../compose.yaml), [API routing](../../../backend/app/api/router.py), [worker loops](../../../backend/app/worker.py).
- [JD generation](../../../backend/app/modules/jobs/generation/), [job workspace MCP](../../../backend/app/modules/jobs/workspace/mcp.py), [publishing](../../../backend/app/modules/jobs/publishing/).
- [CV workflow](../../../backend/app/modules/cv_workspace/workflow/), [screening and embeddings](../../../backend/app/modules/cv_workspace/screening/), [company-document retrieval](../../../backend/app/modules/admin/company_documents/).
- [Interview capture](../../../frontend/src/features/interviews/room/useInterviewTranscript.js), [call transport](../../../frontend/src/features/interviews/room/useInterviewCall.js), [transcript worker](../../../backend/app/modules/interviews/room/transcript_worker.py), [AssemblyAI adapter](../../../backend/app/integrations/assemblyai.py).
- [Analysis and report coordinators](../../../backend/app/modules/analysis_reports/), [feasibility workflow](../../../backend/app/modules/jobs/feasibility/workflow.py), [advisor MCP](../../../backend/app/integrations/recruitment_mcp.py).
- [Current design record](../../foundation.md), [implementation progress](../../progress.md), [codebase map](../../codebase-map.md).

## Reading and verification

High-level arrows show the recruitment journey; the compact advisor block represents a separate use of saved job/CV evidence. Low-level solid arrows show logical flow; dotted purple lines denote shared AI/tool dependencies and teal lines denote storage access. Panels group workflows, not deployment containers: AssemblyAI is a cloud service, and media travels through P2P/LiveKit. Browser, API and worker responsibilities are summarized together to keep the drawing readable. Detailed implementation notes remain in the source references above.

Both PNGs were rendered from their corresponding SVGs and visually inspected. SVG parsing and all 136 text-label bounds were checked in Chromium. These are source-reviewed architecture illustrations, not evidence of a live public deployment, provider availability or media-call performance. Optional integrations require configuration; existing application verification limits remain in the project records.
