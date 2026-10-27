# Planned versus actual WBS

Updated 25 October 2026; the Module 6 measurements below retain their original 22 October date. Planned effort comes from `wbs.json`. Actual engineering hours were not tracked reliably and are **not recorded**; elapsed test runtime is not a substitute for labour hours. Completion means the stated local evidence only. External acceptance remains explicit.

Modules 1-5 are implemented according to the existing foundation/progress records and the user's declared scope. Their detailed evidence and limits remain in those records. Module 7 records risk mitigations, not a claim that every risk has disappeared. Module 8 corrections and the Job Requirement Feasibility Advisor are implemented; task evidence and remaining external acceptance follow below and in progress.md. Historical delivery measurements are unchanged.

| WBS task | Planned hours | Actual status | Evidence / limits |
| --- | ---: | --- | --- |
| 6.1.1 Use sample or synthetic data (N13) | 1 | Implemented; local checks passed | Labelled fictional fixtures/generators and privacy guidance. |
| 6.1.2 Delete candidate and linked records (N19) | 1.5 | Implemented; local checks passed | Scoped candidate erasure, derived-record cascades and retryable file cleanup. |
| 6.1.3 Remove temporary media (N16) | 1 | Implemented; local checks passed | Server/browser audio retention and interrupted OCR scratch cleanup. |
| 6.1.4 Keep data and secrets out of repo and logs (N14, N22) | 1 | Implemented; bounded local checks passed | Structured log redaction, media ignores and tracked-file check; no complete history audit. |
| 6.2.1 Load secrets from env and add .env.example (N7, D4) | 0.5 | Implemented; local checks passed | Environment-only secret settings and example/default checks. |
| 6.2.2 Validate API input and return safe errors (N8, N12) | 1.5 | Implemented; local checks passed | Safe unexpected errors, request IDs, ownership/input/queue bounds. |
| 6.2.3 Use job-related data for scoring (N20) | 0.5 | Implemented; local checks passed | Job-evidence scoring, contact separation and explicit-trait filtering; fairness limits remain. |
| 6.2.4 Pin dependencies and keep data after restarts (N11, N26) | 0.5 | Implemented; local checks passed | Pins/lockfile, pip check and persisted local coordinator tests; Docker restart pending. |
| 6.3.1 Process 20 CVs and record runtime (N1) | 1.5 | Controlled benchmark passed; live run pending | 20 real native files, deterministic providers, SQLite: 32.779 seconds. |
| 6.3.2 Run call with CV work in background (N5) | 0.5 | Partial; real media acceptance pending | 31 concurrent signaling/readiness checks during CV processing; no live camera/audio claim. |
| 6.3.3 Check failures, roles, deletion and restart | 1.5 | Local checks passed; deployed checks pending | 59 auth/lifecycle/privacy regression checks plus benchmark; PostgreSQL concurrency/restart pending. |
| 6.3.4 Verify clean one-command Docker startup (D2, D6) | 0.5 | Helper prepared; execution pending | PowerShell syntax passed; Docker CLI unavailable on this machine. |
| 6.4.1 Finish README with setup, usage and limits (G2, P2.3) | 1.5 | Updated; local documentation checks passed | Setup/usage/privacy/limits and delivery references in README. |
| 6.4.2 Save final architecture under docs (P2.6) | 0.5 | Documented | As-built components, graphs, data flow, ownership, storage and deployment limits. |
| 6.4.3 Update planned versus actual WBS (P2.5) | 0.5 | Documented; historical hours unavailable | Task estimates retained; actual statuses and measured checks recorded without invented effort. |
| 6.4.4 Add privacy note and demo slides (P2.7, P2.9) | 0.5 | Prepared | Privacy note and editable demo deck with fictional-data demonstration guide. |
| 6.4.5 Tag release and present system (G8, P2.8) | 0.5 | Local release candidate; presentation pending | Local annotated v0.6.0-rc.1 tag; human presentation and external acceptance still required. |

Module 6 planned total: **15 hours across 17 tasks**. Actual hours: not recorded. Verification detail: [verification.md](verification.md). Design: [foundation.md](foundation.md) and [architecture.md](architecture.md).

## Module 8 innovation, 25 October 2026

| WBS task | Planned hours | Actual status | Evidence / limits |
| --- | ---: | --- | --- |
| 8.2.1 Define advisor scope and evidence and MCP contracts (C1, C2, C3) | 2 | Implemented; local checks passed | innovation.md scope/rationale, bounded contracts, documentation audit and six-task WBS. |
| 8.2.2 Build versioned requirements and applicant evidence matrix | 4 | Implemented; local checks passed | Versioned requirements and exact-source evidence; worker reuse/retry/cancel/source guards and ownership and all-source job coverage (updated 25 October). |
| 8.2.3 Calculate pool bottlenecks and bounded what-if scenarios | 3 | Implemented; local checks passed | Exact baseline, interacting requirements, unknowns, locked criteria and bounded numeric simulations. |
| 8.2.4 Replace recruitment MCP with authenticated advisor tools and client workflow | 4 | Implemented; local checks passed | One real stdio server; application/external-host parity, authentication, source inspection, safe failures and no fallback. |
| 8.2.5 Integrate the advisor workspace and recruiter-reviewed JD changes (C5, C6) | 4 | Implemented; local checks passed | Protected workspace, responsive panels, source drawer and recruiter-controlled JD review; all 178 frontend checks passed. |
| 8.2.6 Verify end-to-end behaviour and document demonstration and limits (C7, C8) | 3 | Implemented; local checks passed | Lifecycle/CLI checks, populated SQLite/PostgreSQL migration parity, concurrent claims, deletion cascades and production builds; external acceptance remains explicit in verification.md. |

Feature 8.2 planned total: **20 hours across six tasks**. Actual engineering hours are not recorded. The plan, MCP rationale and demonstration are in [innovation.md](innovation.md); exact regression evidence and external limits are in [progress.md](progress.md) and [verification.md](verification.md).
