# Delivery verification

## Requirement advisor verification, 25 October 2026

Subsequent requested simplification: the advisor now includes all job CVs without a source selector or separate live/synthetic cohorts. All 36 scoped backend checks and 178 frontend checks passed after removal, including mixed-source extraction/cancellation, MCP schema changes and preservation of previous reports through migration 0036/downgrade/re-upgrade. Updated production images and the disposable PostgreSQL migration/ORM/evidence lifecycle helper passed. Existing separate-pool results remain outdated history. The original full-suite totals below were recorded before this refinement; browser/live-provider/deployed acceptance remains open.

The feature-specific checks use fictional CV sections and deterministic provider doubles. All 35 scoped backend cases passed across the regression/focused runs. They cover exact AND/unknown/gap counts, interacting single/pair requirements, explicit experience changes, locks, source grounding, separate pools, version/owner changes, manual-review conflicts, cancellation/retry/recovery, role/session boundaries, bounded outputs/history and unavailable MCP service. The full backend regression passed **606 cases** in three isolated processes (198 / 222 / 186), with the final protocol/lifecycle refinements rechecked in a 14-case focused run. See [progress.md](progress.md) for task records.

A real stdio SDK client and the application LangGraph host returned identical findings. The independent `app.modules.jobs.feasibility.demo` host exercised all four discovered tools, including simulation and source inspection. A source revision during an application run prevented saving the stale result. These tests use a local fixture HTTP endpoint for transport; separate in-memory SDK tests exercise the actual authenticated API/access rules. No real applicant or live provider was contacted.

All **178 frontend tests** passed, including the connected analysis/source-review/JD-editor flow, read-only polling, navigation cleanup, late-response rejection, owner/version-scoped notes and protected named routes. Final production frontend/backend images built successfully; the existing large-chunk warning remains. The production backend loaded API/worker/MCP code, upgraded a temporary SQLite database to migration 0035 and passed Alembic/ORM comparison; Nginx configuration passed.

On disposable PostgreSQL 16 + pgvector, a populated 0034 database upgraded to 0035 with ORM parity and preserved source records. Two simultaneous worker claims produced exactly one claim; evidence saving, CV/job cascade deletion, stale aggregate history and downgrade/re-upgrade passed. The isolated container had no published ports or application volumes and was removed after verification. The repeat helper is `backend/tests/manual_feasibility_database_check.py`: it requires an empty disposable database, creates only fictional records and deliberately refuses a populated database.

Repeat focused checks from `backend` using the installed development environment:

```powershell
python -m pytest -q tests/test_feasibility_analysis.py tests/test_feasibility_evidence.py tests/test_feasibility_lifecycle.py tests/test_recruitment_mcp.py tests/test_mcp_stdio.py tests/test_diagrams.py
```

For the optional database helper, set `DATABASE_URL` to an empty disposable PostgreSQL/pgvector database and `PYTHONPATH` to the backend directory, then run `python tests/manual_feasibility_database_check.py` from `backend`. It runs migrations and deletes its fictional test records; never point it at an application deployment.

Browser visual layout, actual model extraction accuracy/latency, a real external MCP host UI, deployed restart behaviour and simultaneous deletion/ownership changes during live model work remain separate acceptance. Existing application services were not restarted and existing records were not changed. The operator walkthrough, environment settings and independent demo commands are in [innovation.md](innovation.md#running-and-demonstrating-the-delivered-feature).

## Recorded local results, 22 October 2026

The repeatable `backend/tests/test_delivery_workflow.py` check uploaded **20 fictional CVs: 10 native PDF and 10 DOCX**, parsed their real files through the extraction subprocess, ran the durable four-stage coordinator and reopened saved results. The database was temporary SQLite. LLM and 768-dimensional embedding responses were deterministic test doubles. This measures application orchestration and native parsing, not cloud-model latency, matching quality, OCR throughput or PostgreSQL vector performance.

| Observation | Result |
| --- | --- |
| Upload through saved workflow result | 32.779 seconds |
| Text extracted / AI summaries saved | 20 / 20 |
| Matched or close / scored | 15 / 15 |
| Unmatched and excluded from scoring | 5 |
| Concurrent authenticated signaling/readiness checks | 31 |
| Slowest combined heartbeat, SDP relay and readiness check | 0.081 seconds |

The coordinator is recreated between ticks and uses persisted source/settings state. Signaling remained available while the worker processed CVs on another thread. The relay test uses synthetic SDP and proves signaling responsiveness; it does **not** prove an actual camera/microphone call, media quality or communication across routers. Existing browser unit tests exercise peer setup and isolated audio capture with browser API doubles.

Additional verified checks:

- Privacy: 62 scoped backend checks, including erasure, shared-record protection, raw-audio expiry, late-result rejection, OCR cleanup and existing extraction/transcription behavior.
- Security: 53 distinct backend checks across regression/corrected focused runs, including safe errors, scoring input filtering, auth, dependency/volume declarations and durable orchestration. The final security/screening run passed 28 checks.
- Frontend: all 157 tests and production build passed. The existing large-bundle warning remains.
- Installed backend environment: `pip check` passed. The tracked-file privacy checker found no unreviewed matching files or credential patterns. Its coverage is deliberately limited.

These runs used Windows and the existing local Python 3.14 environment. Docker images specify Python 3.12. Docker's CLI is absent from this machine, so container builds, migrations on PostgreSQL, restart persistence and cold installation were not rerun for this delivery.

## Repeat the automated checks

From the repository root, with the development environment installed:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests/test_data_protection.py tests/test_security_delivery.py tests/test_delivery_workflow.py -q -s
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe ..\tools\check_repository.py
cd ..\frontend
npm.cmd test
npm.cmd run build
```

The delivery test prints one `DELIVERY_METRICS` JSON object without candidate data. It uses temporary fixtures and does not contact real AI providers or alter application records.

## Isolated Docker verification

After installing Docker and Compose 2.24.4 or later:

```powershell
powershell -ExecutionPolicy Bypass -File infra/verify-clean-start.ps1 -NoCache
```

The helper creates a random `niyogayna-check-*` Compose project with private configuration in ignored `.qa`, unique image names, random loopback ports and new named volumes. It builds, waits for service health, checks the migration head, writes fictional database/file markers and checks them after restarts. It removes only that generated project's containers and volumes by default. Use `-Keep` to retain it for inspection. No existing `.env`, production project or existing volume is changed. Images and build cache remain.

**Status: script syntax checked; Docker execution pending.** `-NoCache` rebuilds image layers and pulls base images but may reuse BuildKit cache mounts. To verify a truly blank computer, run the README installation on a clean machine or VM with no prior application/model/dependency cache. Record versions, build duration, migration head, service health and the restart result. Do not use `down --volumes` on your real project.

## Remaining live acceptance checks

1. Use 20 labelled synthetic CVs with the configured real LLM/embedding services. Record end-to-end and stage runtimes, pass counts, provider/model, failures and retries. Verify the target with those actual provider/hardware settings.
2. Keep a real interviewer/candidate camera and microphone call running on two devices while CV work runs. Check audio continuity, captions, reconnect behavior and UI responsiveness. For different networks, configure suitable HTTPS/reachability and ICE/TURN infrastructure.
3. On isolated PostgreSQL, verify migrations from empty and populated databases, candidate erasure with running workers, and concurrent ownership/job changes. Confirm private files and saved reports survive ordinary restarts and deleted files disappear after the cleanup worker runs.
4. Finish cold-machine installation and present the system using only fictional or consented data. These external checks remain open until their evidence is recorded.
