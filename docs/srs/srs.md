<!--
PDF export: render this Markdown with embedded HTML/CSS enabled, then print the
rendered document to A4 PDF. Enable background graphics and disable the browser's
default headers/footers. This file contains its own print styles and page breaks.
-->

<style>
@page {
  size: A4;
  margin: 18mm 16mm 19mm;
  @top-right { content: "NA-SRS-001  |  Version 1.3"; font: 8pt Arial, sans-serif; color: #65758b; }
  @bottom-left { content: "NiyogAyna  |  Software Requirements Specification"; font: 8pt Arial, sans-serif; color: #65758b; }
  @bottom-right { content: counter(page); font: 8pt Arial, sans-serif; color: #65758b; }
}
@page :first {
  margin: 0;
  @top-right { content: none; }
  @bottom-left { content: none; }
  @bottom-right { content: none; }
}
* { box-sizing: border-box; }
body { max-width: 178mm; margin: 28px auto; color: #243247; background: #fff; font: 10.5pt/1.48 "Segoe UI", Arial, sans-serif; }
h1, h2, h3, h4 { color: #173858; line-height: 1.22; break-after: avoid; page-break-after: avoid; }
h1 { margin: 30pt 0 16pt; padding-bottom: 9pt; border-bottom: 2px solid #2c6489; font-size: 23pt; }
h2 { margin: 19pt 0 9pt; font-size: 15pt; }
h3 { margin: 14pt 0 7pt; font-size: 11.5pt; }
p, ul, ol { margin: 7pt 0; }
p, li { orphans: 3; widows: 3; }
li { margin-bottom: 4pt; }
a { color: #225c84; text-decoration: none; overflow-wrap: anywhere; }
strong { color: #193a59; }
table { width: 100%; margin: 12pt 0 16pt; border-collapse: collapse; table-layout: fixed; font-size: 9pt; line-height: 1.4; }
thead { display: table-header-group; }
th { background: #e9f0f6; color: #173858; text-align: left; font-weight: 650; }
th, td { padding: 8px 9px; border: 1px solid #cfdae5; vertical-align: top; overflow-wrap: anywhere; }
th:first-child, td:first-child { width: 26%; }
table:has(th:nth-child(3)) th:first-child { width: 22%; }
table:has(th:nth-child(3)) th:nth-child(2) { width: 58%; }
table:has(th:nth-child(3)) th:nth-child(3) { width: 20%; }
.document-control table:nth-of-type(2) th:first-child { width: 14%; }
.document-control table:nth-of-type(2) th:nth-child(2) { width: 22%; }
.document-control table:nth-of-type(2) th:nth-child(3) { width: 64%; }
tr { break-inside: avoid; page-break-inside: avoid; }
tbody tr:nth-child(even) { background: #f7f9fc; }
blockquote { margin: 12pt 0; padding: 10pt 13pt; border-left: 3px solid #2c6489; background: #f0f5f9; }
blockquote p { margin: 0; }
code { padding: 1px 3px; background: #edf2f7; font: 9pt Consolas, "Courier New", monospace; overflow-wrap: anywhere; }
pre { padding: 11px; white-space: pre-wrap; border: 1px solid #d8e2eb; background: #f6f8fb; break-inside: avoid; }
pre code { padding: 0; background: none; }
hr { margin: 20pt 0; border: 0; border-top: 1px solid #d2dde7; }
.cover { min-height: 245mm; padding: 30mm 8mm 16mm; border-top: 7px solid #245b80; display: flex; flex-direction: column; justify-content: space-between; }
.cover .kicker { margin: 0 0 22mm; text-transform: uppercase; letter-spacing: 2.5px; font-size: 9pt; color: #54728c; }
.cover h1 { margin: 0; padding: 0; border: 0; font-size: 44pt; letter-spacing: -1px; }
.cover .subtitle { margin: 12pt 0; max-width: 145mm; font-size: 24pt; line-height: 1.2; color: #345b7a; }
.cover .positioning { max-width: 135mm; margin-top: 18pt; font-size: 12pt; color: #536a7d; }
.cover .details { margin-top: 30mm; padding-top: 12pt; border-top: 1px solid #b9cbd9; font-size: 10pt; }
.cover .details p { margin: 5pt 0; }
.cover .baseline { margin-top: 20pt; font-size: 9pt; color: #65758b; }
.toc a { color: #243f5c; }
.toc li { margin-bottom: 8pt; }
.document-control h1 { margin-top: 0; }
.small { font-size: 9pt; color: #5b6f83; }
@media print {
  html, body { width: auto; max-width: none; margin: 0; padding: 0; }
  body { font-size: 10pt; print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  body > h1 { margin-top: 24pt; }
  body > h1:has(#introduction) { break-before: page; page-break-before: always; margin-top: 0; }
  p:has(> strong:first-child) { break-inside: avoid; page-break-inside: avoid; }
  .cover { height: 297mm; min-height: 297mm; padding: 40mm 22mm 24mm; break-after: page; page-break-after: always; }
  .document-control { break-after: page; page-break-after: always; }
  .toc { break-after: page; page-break-after: always; }
  a { color: inherit; }
}
</style>

<div class="cover">
  <div>
    <p class="kicker">Product requirements baseline</p>
    <h1>NiyogAyna</h1>
    <p class="subtitle">Software Requirements<br>Specification</p>
    <p class="positioning">AI-assisted recruitment, interview intelligence and evidence-based decision support.</p>
  </div>
  <div class="details">
    <p><strong>Document ID:</strong> NA-SRS-001</p>
    <p><strong>Version:</strong> 1.3</p>
    <p><strong>Date:</strong> 27 October 2026</p>
    <p><strong>Status:</strong> Draft for stakeholder review</p>
    <p><strong>Audience:</strong> Product stakeholders, developers, testers and evaluators</p>
    <p class="baseline">Source baseline: commit ca919f2 and subsequent documentation updates; database migrations through 0038.<br>Requirements describe intended behaviour. Verification limits are stated separately.</p>
  </div>
</div>

<div class="document-control">

## Document control

| Attribute | Value |
| --- | --- |
| Product | NiyogAyna: Agentic AI From Job Creation to Hiring Decision |
| Specification owner | NiyogAyna project maintainer |
| Document purpose | Define the product's scope, externally observable behaviour, constraints and acceptance conditions. |
| Baseline date | 27 October 2026, Asia/Dhaka |
| Approval state | Review pending; no stakeholder approval is implied. |
| Source of implementation status | `docs/progress.md` and `docs/verification.md` |
| Change control | Review changes to requirements, dependent workflows, data, interfaces and acceptance tests together. |

### Revision history

| Version | Date | Description |
| --- | --- | --- |
| 1.0 | 25 October 2026 | Initial full-project SRS incorporating the current workspaces, public interview access, integrations and unified Job Requirement Feasibility Advisor. |
| 1.1 | 26 October 2026 | Source review: add synthetic interview, office-calendar, session-management, shared AI-selection and directory requirements; clarify semantic calculations, advisor safeguards, guest links and acceptance coverage. |
| 1.2 | 26 October 2026 | Replace local/Groq speech recognition with AssemblyAI streaming, provider-specific consent and bounded final-turn processing. |
| 1.3 | 27 October 2026 | Synchronize extracted-CV advisor scope, AI requirement drafts, full-set simulations, unified JD tools, completed-round comparison, low-evidence quality handling and portable Ollama setup. |

### Review and approval

| Responsibility | Review responsibility | State |
| --- | --- | --- |
| Product stakeholder | Scope, business rules and acceptance priorities | Pending |
| Technical reviewer | Feasibility, security, interfaces and data integrity | Pending |
| Quality reviewer | Requirement clarity, traceability and acceptance coverage | Pending |

> This is a requirements specification, not a certification or a declaration that every deployment acceptance condition has passed. Historical test results and outstanding live checks remain in the verification records.

</div>

<div class="toc">

## Contents

1. [Introduction](#introduction)
2. [Overall product description](#product-description)
3. [Operational workflows and use cases](#workflows)
4. [Functional requirements](#functional-requirements)
5. [External interface requirements](#interfaces)
6. [Data requirements and lifecycle](#data-requirements)
7. [Business rules and calculation policies](#business-rules)
8. [Non-functional requirements](#non-functional-requirements)
9. [Deployment and technical constraints](#deployment)
10. [Verification and acceptance](#acceptance)
11. [Requirements traceability](#traceability)
12. [Assumptions, risks and open decisions](#assumptions)
13. [Appendix A: Supported limits and defaults](#limits)
14. [Appendix B: PDF export guidance](#pdf-export)

### Reading guide

Stakeholders should begin with Sections 1-3 and 7. Developers should also use Sections 4-6 and 9. Testers should use the requirement identifiers, Section 10 and the traceability matrix in Section 11. Operators should review Sections 8-9 and Appendix A.

### Requirement conventions

**Shall** identifies a mandatory requirement within this baseline. **Should** expresses a recommendation. **May** identifies a permitted option. A requirement marked **conditional** applies when its integration or optional capability is enabled.

Identifiers are stable references: `FR` denotes a functional requirement, `DR` a data requirement, `BR` a business rule, `NFR` a quality requirement and `AC` an acceptance scenario. Priority **P1** means essential to the supported recruitment workflow; **P2** means an extension or conditional integration. Priority does not represent completion status.

</div>

# <a id="introduction"></a>1. Introduction

## 1.1 Purpose

This document specifies NiyogAyna as a recruitment workspace that connects job creation, application collection, CV processing, candidate evaluation, interviews and evidence-based assessment. It establishes a shared basis for implementation, review, testing and controlled change.

The specification covers the current product baseline, including implemented optional capabilities and the Job Requirement Feasibility Advisor. It separates product obligations from deployment-dependent acceptance, particularly model quality, live media performance and external service behaviour.

## 1.2 Product scope

NiyogAyna supports an interviewer in preparing and publishing job descriptions, collecting applications and CVs, inspecting job-specific rankings, scheduling interviews, conducting calls, analysing interview evidence and reviewing consolidated assessments. Administrators manage access, company documents and operational settings. Candidates manage their own applications and participate in authorized interviews.

The advisor examines requirements against **the selected job's CVs with successfully extracted nonempty text**. It shows requirement coverage and evaluates explicit custom changes. It does not predict application volume or automatically rewrite the JD, alter scores, publish a post or select a candidate.

## 1.3 Intended outcomes

- Reduce repeated manual work while retaining recruiter control over consequential actions.
- Preserve the connection between a finding and its saved CV or transcript evidence.
- Make missing information, failures and outdated results visible.
- Maintain clear candidate, interviewer and administrator access boundaries.
- Support repeatable local deployment and a credible demonstration using fictional or authorized sample data.

## 1.4 Definitions

| Term | Meaning in this specification |
| --- | --- |
| JD | The saved job description, with its version and approval state. |
| CV | A private PDF or DOCX document attached to a job or application. |
| RAG | Retrieval-augmented generation using selected saved company-document excerpts. |
| Semantic match | Document relevance to the approved JD, calculated from saved text embeddings. |
| Grounded finding | A finding with a valid reference to an exact saved source excerpt; this does not establish factual truth. |
| Source snapshot | A fingerprinted collection of source versions and processing settings used for a result. |
| Stale result | A saved result whose relevant source snapshot no longer matches current data. |
| Interview round | One scheduled interview session for a candidate and job. Multiple rounds are permitted. |
| Assessment | A saved, source-checked consolidation of CV and interview findings for one round. |
| MCP | Model Context Protocol; the typed tool boundary used by the advisor and independent clients. |
| Unknown / unassessed | Insufficient usable evidence, rather than a zero score or proof of a missing skill. |

## 1.5 Source documents and precedence

| Source | Role |
| --- | --- |
| [Business information document](docs/document.md) | Assignment objectives, original F1-F10 features, innovation expectations and N/D/G constraints. |
| [Work breakdown structure](docs/wbs.json) | Current delivery hierarchy and feature identifiers. |
| [Foundation](docs/foundation.md) | Implemented design and documented limitations. |
| [Architecture](docs/architecture.md) and [codebase map](docs/codebase-map.md) | Runtime boundaries, ownership and current navigation. |
| [Innovation design](docs/innovation.md) | Advisor evidence, scenario and MCP contracts. |
| [Privacy](docs/privacy.md) and [verification](docs/verification.md) | Data handling, acceptance evidence and remaining limits. |
| [README](README.md) and [development guide](docs/development.md) | Installation, configuration and operator/developer procedures. |

Approved scope changes recorded in the current design supersede older implementation descriptions. For example, the former general recruitment MCP catalog is replaced by the advisor catalog, and the advisor no longer separates live and synthetic CVs. A newly identified conflict shall be reviewed rather than silently treated as an implemented capability.

# <a id="product-description"></a>2. Overall product description

## 2.1 Product perspective

NiyogAyna is a browser-based application with a Python API, background processing and persistent relational/vector storage. It is designed for one company workspace with interviewer-owned jobs, not as a general multi-tenant recruitment service.

The browser communicates with the API through the application origin. A separate worker performs queued AI, parsing, transcription, publication, email and cleanup operations. Authenticated stdio MCP services expose advisor calculations and job-workspace commands with separate authorization and tool contracts.

## 2.2 User classes and access

| Actor | Authorized responsibilities |
| --- | --- |
| Administrator | Manage accounts, company documents, office calendar, processing policy, optional public-access controls and workflow diagrams. Administrator status alone does not grant interviewer access to hiring records. |
| Interviewer | Manage owned jobs and applications; process CVs; inspect private scores; schedule and conduct assigned interviews; analyse evidence; manage assessments, advisor runs and scoped erasure. |
| Candidate | Register, maintain their account, apply to open jobs, upload their own application CV, view their own submission metadata and join explicitly linked interviews. |
| Invited guest | Exchange a valid invitation grant for limited access to one assigned interview room without a candidate account. |
| Deployment operator | Configure environment secrets, services, backups, persistent storage, networking and external providers. This is an operational responsibility, not an additional browser role. |
| Independent MCP client | Invoke the advisor's bounded read-only tools under an authenticated interviewer session. |

Candidates and guests shall not receive recruitment scores, rankings, transcripts, internal analyses or assessments through their interfaces. Ownership shall be enforced at the API, regardless of which links or controls the browser displays.

## 2.3 Capability groups

| Group | Principal capability |
| --- | --- |
| Access and administration | Sessions, role separation, company documents and operational policy. |
| Pre-interview | JD generation/editing, publishing, application links, CV intake, extraction, semantic matching, scoring and scheduling. |
| During interview | Authorized room lifecycle, audio/video, consented transcription and optional face-reference matching. |
| Post-interview | Q&A analysis, CV claim review, interview dimensions, interview quality, assessment and comparison. |
| Innovation | Requirement coverage, interacting bottlenecks, bounded what-if scenarios and source review through MCP. |
| Protection and delivery | Source integrity, cancellation, recovery, erasure, private storage, observability and reproducible deployment. |

## 2.4 Operating environment and dependencies

The supported deployment consists of a Vue 3 interface, FastAPI API, Python worker and PostgreSQL with pgvector, orchestrated by Docker Compose. Chrome or Edge is recommended for interview media. Camera/microphone access requires a browser secure context.

Text generation requires a configured supported provider and an available model. Semantic matching requires the configured 768-dimensional Ollama embedding model. Transcription uses AssemblyAI cloud streaming with server-side credentials and explicit provider consent. SMTP, Blogger, Bluesky, Google Drive/Forms, LiveKit and Cloudflare are conditional integrations with separate credentials and availability.

## 2.5 Excluded capabilities

This baseline does not include automatic hiring/rejection, offer management, payroll, job-board aggregation, a general database chatbot, cultural-fit personality inference, timed candidate task assessment, automatic job-form creation, scheduled Drive polling, distributed worker coordination, automatic labour-market forecasting or guaranteed unbiased AI decisions.

Email verification, password recovery, login throttling, built-in malware scanning and candidate CV replacement are not current product capabilities. Their absence shall be considered during any public-production readiness review.

# <a id="workflows"></a>3. Operational workflows and use cases

## 3.1 End-to-end workflow

1. The administrator configures accounts, company documents and operational settings.
2. The interviewer creates a JD, reviews generated content, sets score weights and approves the current version.
3. The interviewer opens applications and optionally publishes the approved JD with application links.
4. Candidates submit CVs, or the interviewer collects them through bulk upload or explicit Drive import.
5. CV Extract (the Applied Jobs workspace) processes a saved CV cohort through extraction, summaries, semantic matching and scoring.
6. The interviewer reviews the shortlist and schedules selected applicants through the invitation workflow.
7. Authorized participants join the interview; consent determines whether transcription or identity processing is permitted.
8. After completion, Analysis & Reports runs the five-stage review and saves source-checked assessments.
9. The interviewer compares current assessments and exports reports for human review.
10. Where requirements appear overly restrictive, the advisor evaluates the saved applicant evidence. Any resulting JD edit, approval, rescoring or republication remains explicit.

## 3.2 Principal use cases

| Use case | Trigger and successful outcome |
| --- | --- |
| UC-01 Prepare a job | Interviewer supplies role information and selected company sources. A reviewable, versioned JD is saved and explicitly approved with valid weights. |
| UC-02 Submit an application | Candidate follows an application link, signs in and applies. One account-linked application and its validated CV submission are recorded. |
| UC-03 Process job CVs | Interviewer starts processing. Current saved CVs complete eligible stages, while failures, exclusions and current scores remain visible. |
| UC-04 Schedule interviews | Interviewer filters the scored roster, selects applicants and chooses office-valid times. Sessions are saved or reviewed invitation emails are queued. |
| UC-05 Conduct an interview | Authorized participants join and the owner starts the round. Media controls work, consented text is saved, and the owner completes the session. |
| UC-06 Review interview evidence | Interviewer analyses completed rounds. Current findings and assessments are available with traceable sources and explicit missing information. |
| UC-07 Review requirements | Interviewer confirms JD criteria and analyses extracted CV text. Coverage and custom simulations support a recruiter decision. |
| UC-08 Erase candidate data | Interviewer confirms an owned selection. Associated records are deleted transactionally and private-file cleanup is queued. |

## 3.3 Failure and alternate flows

A missing integration shall disable or fail only the dependent operation with actionable feedback. Invalid files shall not enter processing. A failed model call shall retain a visible status and bounded retry path. Cancelling a run shall prevent its late results from overwriting current data. A changed or deleted source shall invalidate affected work rather than produce a mixed-version result.

For uncertain external writes, the system shall distinguish reconciliation from safe retry. Local deletion shall not be represented as successful deletion of an external post or provider-held copy when that external action could not be verified.

# <a id="functional-requirements"></a>4. Functional requirements

## 4.1 Accounts and authorization - P1

**FR-AUTH-01.** The system shall support public candidate registration and authenticated login/logout using validated account details and expiring sessions.

**FR-AUTH-02.** The system shall restrict staff account creation and account administration to authorized administration paths; candidates shall not assign themselves a staff role.

**FR-AUTH-03.** The system shall enforce administrator, interviewer, candidate and room-guest permissions on protected API operations.

**FR-AUTH-04.** The system shall limit an interviewer to owned recruitment records and a candidate to explicitly linked applications, account data and interviews. Email equality shall not establish account ownership.

**FR-AUTH-05.** The system shall support validated self-profile updates, password-confirmed candidate self-deletion and authorized deletion of other accounts by an administrator. An administrator shall not delete their current account.

**FR-AUTH-06.** Session expiry, revocation or logout shall prevent subsequent protected reads and mutations. The interface shall clear inaccessible private detail views when access is lost.

## 4.2 Company documents and job descriptions - P1

**FR-JD-01.** Administrators shall be able to upload validated PDF/DOCX company documents, inspect extraction status, retry failures and delete documents and their retrieval data.

**FR-JD-02.** The system shall retain source locations for extracted company text and retrieve only eligible saved material from the selected company-document scope.

**FR-JD-03.** An interviewer shall be able to create an owned job draft using a title, role information, selected company documents and an available text model.

**FR-JD-04.** JD generation and prompted refinement shall use explicit LangGraph stages, persist progress and save source/model provenance. Retrieved text shall not act as executable instructions. One JD workspace shall contain the saved document, instruction input, score weights, application/publication controls and unified history. Its visible stages shall be Generate and Save JD, Approve JD, Open Applications, Start Live Link and Publish JD.

**FR-JD-05.** The system shall permit manual editing of the saved title/body, keep version history and reject a save based on a changed version.

**FR-JD-06.** A new JD version shall retain its relevant prompt, processing state and provenance. Missing-information suggestions shall remain separate from the public job body.

**FR-JD-07.** The interviewer shall set technical-skill, relevant-experience and qualification weights totalling 100 before approving the current JD. An instruction may specify one, two or all three weights: unspecified categories shall rebalance to 100, while three explicit weights must total 100. Invalid values and stale job versions shall be rejected.

**FR-JD-08.** Changing relevant JD content or evaluation settings shall require renewed review and shall make dependent results or publication snapshots outdated as applicable.

**FR-JD-09.** The unified instruction input shall use the selected LLM and authenticated job-workspace MCP tools to revise or approve a JD, adjust weights, control application intake, save application links, start a configured live tunnel or request publication. An explicit prompt may invoke up to five supported actions in dependency order. Tools shall recheck role, ownership, current version and operation prerequisites. Publication shall require explicit user intent; failed tools shall fail visibly. A configured valid external application or Google Form link may be saved before publication without starting a tunnel.

## 4.3 Publishing and candidate applications - P1/P2

**FR-PUB-01.** The interviewer shall control draft, open and closed application intake. New applications and CV attachments shall be rejected when intake prerequisites are not satisfied.

**FR-PUB-02.** When configured, the system shall prepare platform-appropriate Blogger and Bluesky posts from the approved JD and saved application links, excluding internal evidence and processing history. This integration is P2.

**FR-PUB-03.** Publication shall require an explicit action and saved current settings. The system shall record platform, job version, status and resulting URL, and prevent duplicate successful publication for that version/platform.

**FR-PUB-04.** The interviewer shall be able to save a Google Form responder link and an application-origin override. Link inputs shall update the draft message preview; publication shall use saved settings.

**FR-PUB-05.** The interface shall offer the detected browser origin and manual origin editing so application links can reflect the deployment address. Changing an address shall not claim to rewrite previously sent messages or posts.

**FR-PUB-06.** An application link shall preserve the selected job through validated login/registration navigation. Only an explicit Apply action shall create the unique account/job application.

**FR-PUB-07.** Candidates shall be able to attach one validated CV to their own eligible application and view submission metadata without receiving extracted text, profiles, scores or other applicants' data.

## 4.4 CV collection and processing - P1

**FR-CV-01.** The interviewer shall be able to upload multiple PDF/DOCX CVs into an owned job subject to file, batch and job limits. Upload alone shall not invoke an AI model.

**FR-CV-02.** The system shall validate file type, signature, size and applicable document/archive constraints before storing a CV under a private generated identifier.

**FR-CV-03.** Text extraction shall preserve source locations and use OCR for supported scanned pages or embedded raster images. Per-file status and failures shall remain available.

**FR-CV-04.** Explicit AI analysis shall summarize saved CV text into nullable personal information, skills, education, experience, projects, certifications, extracurricular activities and other content. Missing information shall not be invented.

**FR-CV-05.** Applied Jobs shall provide one job-based collection with original downloads, reviewed contact information, current matches/scores, queue progress and a reusable CV detail view.

**FR-CV-06.** Starting the complete CV workflow shall snapshot the current CV set, model and processing policy, then complete extraction, summaries, semantic matching and scoring in stage order.

**FR-CV-07.** Successful current stages shall be reused. Failed items shall not pass into dependent stages, and later uploads shall wait for another explicit run.

**FR-CV-08.** The system shall support explicit retry/cancellation, duplicate-work protection and persisted recovery according to the saved attempt budget. Navigation or logout shall not cancel server-side processing.

**FR-CV-09.** The interviewer shall be able to generate job-linked fictional PDF/DOCX CVs for controlled testing and export the generated dataset. Intended test labels shall not be presented as computed evaluation results. This capability is P2.

## 4.5 Google Drive and Form intake - P2, conditional

**FR-DRIVE-01.** An interviewer shall be able to connect an accessible Drive folder to an owned job and explicitly check for new supported CV files.

**FR-DRIVE-02.** The import worker shall download eligible direct-child PDF/DOCX files, reuse existing validation/storage and record deduplication identifiers so repeated checks do not create duplicate CVs.

**FR-DRIVE-03.** Import status shall distinguish imported, duplicate, rejected and failed items, with bounded listing/downloads and retryable transient failures. Import shall not automatically start extraction or scoring.

**FR-DRIVE-04.** An accessible Google Form edit link shall allow discovery of initialized file-upload questions and their storage folders. Multiple eligible questions shall require an explicit selection.

**FR-DRIVE-05.** Saving a validated form connection shall atomically store its responder link and private CV source. The collection interface shall use that source without requiring the folder path to be shown or re-entered.

**FR-DRIVE-06.** Inaccessible, uninitialized or invalid form connections shall fail without overwriting a valid saved configuration. A short/published responder link alone shall not be represented as sufficient to discover editable upload metadata.

## 4.6 Semantic matching, scoring and ranking - P1

**FR-SCR-01.** The system shall create/reuse job-scoped vector representations from saved eligible CV text and job-related summaries using the configured embedding model.

**FR-SCR-02.** Semantic matching shall compare CV evidence with the approved JD and show matching, close-match or unmatched labels, requirement coverage and source excerpts.

**FR-SCR-03.** Only current matching or close-matching CVs shall proceed to scoring. Unmatched, stale, duplicate or otherwise ineligible scoring submissions shall be rejected.

**FR-SCR-04.** Scoring shall evaluate technical skills, relevant experience and qualifications separately from job-relevant evidence, then calculate the weighted total using the saved job weights.

**FR-SCR-05.** The interface shall expose score components, reasons, source excerpts, source versions and job-specific rankings. Tied scores shall remain representable.

**FR-SCR-06.** Contact details and detected protected-trait information shall be excluded from evaluation inputs. Reviewed contact editing shall not alter the original uploaded CV file.

**FR-SCR-07.** Ranking/export operations shall remain owner-scoped; CSV exports shall escape formula-leading values. Saved evaluation results shall not become candidate-visible through exports or alternate routes.

## 4.7 Scheduling and invitations - P1/P2

**FR-SCH-01.** Schedule & Invite shall present the selected job's current scored applicants with a minimum-score slider from 0 to 100 and available semantic labels. Defaults shall be score 70 and Matching.

**FR-SCH-02.** The interviewer shall explicitly select applicants and review recipient details. Filter changes shall remove hidden selections, and the displayed roster shall preserve CV/application identity independently of edited email addresses.

**FR-SCH-03.** Scheduling shall validate future, timezone-aware appointments against the configured office calendar. An identical candidate/job/start-time appointment shall not be duplicated; repeated rounds at different times shall be permitted. The current allocator is not a general cross-job staff-availability or overlapping-meeting resolver.

**FR-SCH-04.** The workflow shall support Candidates, Date & Time and conditional Email Preview stages, with an option to save sessions without sending email.

**FR-SCH-05.** Sending invitations shall require explicit final confirmation of the preview. The system shall create/reuse valid sessions and queue per-recipient mail transactionally.

**FR-SCH-06.** Delivery history shall distinguish queued, sent, failed, cancelled and uncertain outcomes as applicable. Sent shall mean SMTP acceptance, not guaranteed inbox delivery; ambiguous delivery shall not be blindly retried.

**FR-SCH-07.** Where guest invitations are enabled, a single-use grant shall exchange for limited access to its assigned room. Replacement, expiry, schedule/contact changes, completion or deletion shall revoke affected access.

**FR-SCH-08.** Invitation-body editing shall support only the plain-text placeholders `{{candidate_name}}`, `{{job_title}}`, `{{interview_time}}` and `{{meeting_url}}`. Name and link placeholders shall remain present. Preview shall resolve the selected recipient; delivery shall substitute values once without executing template code or HTML.

**FR-SCH-09.** History shall show candidate, interview time and email-delivery state. Resend shall be visible only for failed deliveries with attempts remaining; the server shall revalidate the current contact, session, source and time before requeueing. Sent, uncertain, cancelled and exhausted deliveries shall not use that retry action.

**FR-SCH-10.** Your Sessions shall follow the selected job, allow candidate-name search and default to Scheduled, including in-progress rounds. Completed shall be a separate filter; rows shall be ordered newest-created first rather than by appointment date.

**FR-SCH-11.** The owner shall be able to confirm deletion of one or several selected sessions. Related transcripts, audio, invitation/access records and derived round analysis/assessments shall be removed through the linked-data cleanup rules. Unrelated rounds, applications and login accounts shall remain.

## 4.8 Interview room and media - P1

**FR-INT-01.** Only the owner and an explicitly authorized candidate or room guest shall join an interview. An unlinked account or matching email alone shall not grant access.

**FR-INT-02.** Only the owner shall start or end the session; both participants shall have joined before start. Repeated lifecycle requests shall preserve original timestamps, and a completed room shall not restart.

**FR-INT-03.** The room shall support local/remote audio and video, audio-only participation, mute, camera control, leave/end and clear device/connectivity feedback.

**FR-INT-04.** The default media path shall support WebRTC with authorized signaling. When configured, LiveKit shall use server-issued, room-scoped media tokens without exposing its signing secret.

**FR-INT-05.** Leaving, completion or revoked access shall stop affected browser media tracks. Reconnection shall preserve or restore the permitted media state without granting broader access.

**FR-INT-06.** Public interview origins and optional tunnel controls shall remain administrator/operator managed. A working HTTP tunnel shall not be represented as providing WebRTC media relay or a stable permanent address.

**FR-INT-07.** Guest email links shall identify the exact interview room and carry an opaque invitation token in the URL fragment. Exchange shall remove the token from browser/router history and create a separate room-scoped cookie, without creating a full candidate login. Persisted history shall retain a clean link and hashed access credentials only.

**FR-INT-08.** With managed Quick Tunnel enabled, email submission/delivery shall require a valid live public origin. Delivery shall use the current origin; stopping or restarting the tunnel shall not imply that old emailed URLs continue to work. Stable-domain and temporary-origin setup shall remain distinguishable.

## 4.9 Consent and transcript - P1

**FR-STT-01.** Audio capture for transcription shall require both participants' current consent and a started interview. Withdrawal, completion or call loss shall stop new capture.

**FR-STT-02.** The system shall capture interviewer and candidate channels separately where available, retain speaker attribution and timestamps, and show captions only to the authorized interviewer.

**FR-STT-03.** Recognition shall use AssemblyAI cloud streaming after explicit provider disclosure and consent. Each accepted audio chunk shall retain its provider identity; old-provider consent shall not authorize transfer to AssemblyAI.

**FR-STT-04.** Saved transcripts shall be reopenable. Authorized speaker-label corrections shall preserve the source text and invalidate affected analysis snapshots.

**FR-STT-05.** Temporary upload failures shall permit bounded retry of retained browser chunks. Recognition failures shall expose gaps and clear raw server audio according to the retention policy.

**FR-STT-06.** English/Bangla text shall be preserved when returned by recognition. The system shall not imply guaranteed recognition accuracy or identify multiple people sharing one microphone through channel labels alone.

**FR-STT-07.** Terminal speech-recognition failure shall automatically discard the affected server audio and retain a visible transcript gap, so downstream review does not require a manual retry/discard action. Missing audio shall not be silently reconstructed or treated as proof of a poor answer.

**FR-STT-08.** Outbound AssemblyAI sessions shall have a bounded deadline, response size and turn count, and shall be terminated explicitly. Only finalized turns shall persist; formatted revisions shall not create duplicate turns. Browser/server chunks tagged for retired providers or lacking the new browser provider marker shall not be transferred to AssemblyAI. Consent shall be checked before dispatch and before saving delayed output.

## 4.10 Candidate identity and profile - P2, conditional

**FR-ID-01.** Face-reference enrollment shall require explicit consent from the authorized candidate and support withdrawal. Raw reference images shall remain in browser memory rather than being stored by the API.

**FR-ID-02.** The system shall validate and encrypt the supported face descriptor, apply expiry, and compare only against the expected candidate's eligible reference.

**FR-ID-03.** Missing references, low similarity, unavailable models/cameras or multiple faces shall produce an unknown/unavailable state. A similarity result shall not grant access or assert verified legal identity or liveness.

**FR-ID-04.** The interviewer shall be able to inspect the scheduled candidate's permitted saved profile and current evaluation context independently of face-match success. Candidate/guest interfaces shall omit that private context.

## 4.11 Post-interview analysis - P1/P2

**FR-ANA-01.** Analysis shall require an owned completed interview and usable saved transcript evidence. Mixed/ambiguous speaker labels shall require review where necessary.

**FR-ANA-02.** Q&A analysis shall group questions, candidate answers and follow-ups; evaluate relevance, accuracy, completeness and clarity; and identify covered or unexplored job needs.

**FR-ANA-03.** Retained Q&A judgments shall cite valid saved exchanges. Invalid or ambiguous citations shall be omitted with warnings where usable evidence remains; unsupported ratings shall remain unassessed.

**FR-ANA-04.** CV claim review shall distinguish supported, contradiction, unsupported and undiscussed findings using eligible CV/transcript sources. Non-supported findings shall permit neutral follow-up rather than imply deception. This analysis is P2.

**FR-ANA-05.** Interview scoring shall independently assess six nullable dimensions: technical skill, textual communication, problem solving, response relevance, demonstrated experience and job alignment. An overall mean shall require all six assessable dimensions. This analysis is P2.

**FR-ANA-06.** Interview quality review shall report evidenced question value, competency coverage, speaking balance and improvement suggestions, distinguishing word-count balance from measured speaking duration. Greeting-only evidence shall permit a completed low-evidence review without fabricated questions or competency scores. When no interviewer speech was captured, the system shall save a deterministic insufficient-evidence result without an LLM call. This analysis is P2.

**FR-ANA-07.** One explicit start shall run Q&A, claims, interview scores, quality and assessment across the selected rounds. Each stage shall finish for all selected rounds before the next stage begins; records that fail prerequisites shall not advance. Failures shall remain visible, and explicit resume shall target missing, failed or outdated stages while reusing current results.

**FR-ANA-08.** The interface shall show compact completion/status summaries and expandable findings/history. Opening the page or a result drawer shall not queue new analysis.

**FR-ANA-09.** Q&A output shall tolerate absent/null optional findings while validating any retained evidence. It shall distinguish interview, no-interview and uncertain conversation states. No-interview shall require representative exact transcript evidence and no retained Q&A pairs; missing audio or an empty model response alone shall remain uncertain.

**FR-ANA-10.** Analysis & Reports shall select the first available job on entry and support individual, selected or bulk completed-round processing. Status filters shall include not analyzed (default), analyzed, need attention and all. Current completed results shall not be selected for duplicate processing; retry/resume shall retain current successful stages.

## 4.12 Assessment, comparison and reports - P1

**FR-ASM-01.** The system shall prepare a deterministic consolidated assessment from the linked CV/current saved CV result and current required Q&A analysis, without an additional consolidation model call.

**FR-ASM-02.** Optional claims, interview scores and quality findings shall be included only when current and available; omitted optional findings and missing evidence shall be explicit.

**FR-ASM-03.** Saving an assessment shall recheck its sources. The saved round snapshot shall retain separate components, strengths, gaps, coverage and source references without issuing a hiring decision.

**FR-ASM-04.** Comparison shall allow all eligible completed interview rounds from the same job, including multiple rounds of one candidate and mixed real/synthetic rounds with visible labels. Each selectable round shall have all four current analyses and a current saved assessment. Select All shall include every eligible round in the loaded job scope; stale or incomplete rounds shall be excluded and rejected on submission. At least two distinct rounds shall be required.

**FR-ASM-05.** Differing model provenance and synthetic interview context shall remain visible where relevant to interpretation. Comparison shall not declare an automatic winner.

**FR-ASM-06.** An authorized interviewer shall be able to view/download a standalone printable HTML report containing component results, provenance and cited source material. Unsaved or stale assessments shall not export as current reports.

## 4.13 Job Requirement Feasibility Advisor and MCP - P1

**FR-ADV-01.** The interviewer shall access the advisor from an owned job or its Applied Jobs workspace. Only CVs with successfully extracted nonempty text shall enter readiness counts, evidence pages, extraction dispatch and calculations, regardless of upload source. Stored, queued, failed or empty text extractions shall be excluded.

**FR-ADV-02.** The interviewer shall explicitly confirm up to ten job-related criteria using exact current-JD excerpts, a criterion type, mandatory/desirable status and optional essential lock. Experience thresholds shall be explicitly present in the cited JD text.

**FR-ADV-03.** Build Evidence shall explicitly queue eligible saved CV text using the selected model and processing policy, reuse current evidence and support retry/cancellation. Visiting the workspace shall not invoke a model.

**FR-ADV-04.** Each requirement finding shall be supported, an explicit gap or unknown. Non-unknown findings shall require an exact saved CV excerpt/location; experience calculations shall use directly stated years rather than inferred employment dates.

**FR-ADV-05.** Analyze Pool shall calculate the baseline, per-criterion coverage and permitted single/pair bottlenecks against one consistent current-job snapshot, retaining unknowns and a fixed denominator.

**FR-ADV-06.** Custom simulations shall support changes to any unlocked mandatory criteria within the maximum ten confirmed criteria, by making them desirable and/or lowering an explicit experience threshold. At least one mandatory criterion shall remain. Selecting a criterion shall default to making it desirable without an additional action dropdown; experience criteria shall offer an optional lower-threshold control.

**FR-ADV-07.** Results shall expose affected criteria, evidence-supported gain, unresolved records and retained essential criteria. The workspace shall show full-width requirement coverage and custom simulations without an automatic Requirement Bottlenecks panel. The MCP calculation contract shall retain single/pair scenarios and their gain relative to the better single change.

**FR-ADV-08.** Source inspection shall provide bounded evidence pages. An authorized manual correction shall require the current source/snapshot and valid saved evidence; a correction shall invalidate affected analyses.

**FR-ADV-09.** One stdio MCP server shall expose `describe_applicant_pool`, `find_requirement_bottlenecks`, `simulate_requirement_changes` and `get_requirement_evidence`. The web workflow and independent client shall use these tools as the calculation boundary, without a silent direct-service fallback.

**FR-ADV-10.** Every tool read shall recheck interviewer access, job ownership and applicable snapshot consistency. Tools shall not expose SQL, arbitrary URLs, credentials, JD mutations, publication or candidate actions.

**FR-ADV-11.** In-app MCP processes shall use their current interviewer's expiring session and exclude provider/database credentials from the child environment. Independently authenticated clients shall use private session storage and their own session lifecycle.

**FR-ADV-12.** Review JD Change shall pass a source/version-scoped review note to the existing manual editor. Simulations shall leave the saved JD and scores unchanged; only an explicit JD edit/save shall create a new version. Approval, rescoring and republication shall remain separate actions.

**FR-ADV-13.** The system shall retain bounded report history and safe tool-call metadata. Changed eligible sources and pre-unification separate-pool reports shall be marked outdated. Newly extracted nonempty CV text shall change pool membership and invalidate previous snapshots; an unextracted upload alone shall not change the denominator or invalidate a report.

**FR-ADV-14.** Draft from JD shall explicitly call the selected text model with the saved JD and admin timeout to propose up to ten candidate qualifications, excluding company background, location, salary and employment conditions. Exact excerpts, explicit experience years and protected-criterion rules shall be validated. Drafts shall remain editable and unsaved until confirmation. Invalid rows shall produce warnings; failed or empty drafts shall preserve editor content. Changed JD or requirement revisions shall require refresh.

**FR-ADV-15.** Readiness shall include only the extracted-text pool defined in FR-ADV-01. Within that pool, missing, failed or outdated AI evidence shall remain unknown rather than removing the CV from the denominator. Semantic matching or scoring shall not be prerequisites for evidence extraction. Analysis shall require at least one current evidence-ready CV; fewer than five shall trigger an exploratory warning. Cancellation shall still reach active evidence work if its CV becomes ineligible.

## 4.14 Administration, erasure and background operations - P1

**FR-OPS-01.** Administrators shall configure the office calendar and supported processing timeout/attempt policy. Newly submitted work shall snapshot the policy; later policy edits shall not silently change an active run.

**FR-OPS-02.** The system shall expose persisted queue status, progress, understandable errors, applicable cancellation/retry and worker availability feedback. UI polling shall not resubmit work.

**FR-OPS-03.** Administrators shall inspect diagrams of the actual registered workflows without executing them or exposing runtime prompts, data or credentials.

**FR-OPS-04.** Confirmed candidate erasure shall validate the entire owned selection and transactionally remove linked recruitment records while preserving unrelated data and the candidate login account unless separate account deletion is requested.

**FR-OPS-05.** Private-file cleanup shall be queued with record deletion and retried by the worker. Local erasure shall not claim removal of backups, exports, delivered emails or external provider copies.

**FR-OPS-06.** When a CV is deleted, its advisor evidence shall be deleted. Job-level aggregate history shall become stale after cohort changes and remain subject to retention; deleting the job shall remove its advisor configuration and reports.

**FR-OPS-07.** Office Calendar shall support common opening/closing times and lunch/breaks, weekly holidays, weekday overrides, dated holidays and date-specific office overrides in the configured timezone. Explicit breaks shall fit within same-day office hours and shall not overlap. Short-day overrides shall inherit only common breaks that fit their hours.

**FR-OPS-08.** When enabled, the calendar shall require a maintained start/end range. The date picker shall expose unavailable dates and break/office information. Slot allocation shall advance through working windows and days, preserving the requested interval and rejecting a batch that cannot fit before the maintained range ends. Disabled/unconfigured office rules shall allow otherwise-valid future times.

**FR-OPS-09.** Calendar changes shall use version checks. A scheduling preview based on an outdated calendar shall be refreshed before submission rather than silently saved against changed rules.

## 4.15 Candidate directory and workspace summaries - P1

**FR-DIR-01.** The candidate directory shall show compact, searchable records from the interviewer's owned jobs, with a job filter. The interface shall not offer manual candidate creation as an alternative to supported application/CV intake.

**FR-DIR-02.** Directory summaries shall show application counts, semantically eligible-job counts, appointed interview rounds and participated rounds. A job-specific score shall be shown only when one job is selected. Synthetic completed rounds shall not count as actual candidate attendance.

**FR-DIR-03.** The interviewer overview shall summarize accessible job, candidate and session activity without exposing other owners' records. Candidate and administrator landing pages shall retain their own role-specific scope.

## 4.16 Synthetic interview generation - P2, testing only

**FR-TST-01.** Interviews Schedule shall offer explicit bulk transcript generation for existing eligible scheduled sessions linked to current scored matching/close CVs. The selectable list shall show one row per session, including separate rounds for the same candidate. Sessions with existing participant activity, audio/transcripts, completed/synthetic state or active duplicate generation shall be excluded.

**FR-TST-02.** The interviewer shall choose question count, English/Bangla/mixed language and follow-up inclusion. The selected text model shall use job/CV source content to generate interviewer questions and candidate answers with varied competency coverage, answer quality and CV-claim consistency. Bengali output shall use Bengali script rather than transliteration; variation labels shall describe requested test scenarios, not verified outcomes.

**FR-TST-03.** Generation shall persist a bounded batch with per-session progress, saved model/policy, cancellation and safe errors. It shall recheck ownership and the job/CV/session snapshot before saving, and shall not overwrite an interview that changed or acquired participant activity during generation.

**FR-TST-04.** Success shall populate the same scheduled session with speaker-labelled text, preserve its identifier and appointment, mark it synthetic/completed and cancel applicable pending invitation delivery. Generated timestamps shall be identified as simulated; no real audio, attendance or candidate performance shall be claimed. Synthetic results shall remain visibly labelled during analysis, assessment and comparison.

## 4.17 Shared text-model selection - P1

**FR-AI-01.** A compact expandable AI Provider item in the interviewer sidebar shall own the shared text-provider/model selection for new generation, CV analysis/scoring, interview analysis, advisor evidence and synthetic-transcript requests. Speech recognition and semantic embeddings shall retain separate configuration and shall not appear as interchangeable text-generation models.

**FR-AI-02.** Selection shall be retained per interviewer account in browser storage without provider credentials. Sign-out shall clear in-memory state and prevent late discovery responses from restoring another user's selection. Each new queued request shall retain its submitted model; changing the sidebar shall not change existing work.

**FR-AI-03.** Provider/model discovery shall expose availability/configuration errors. The default text selection is Gemini / `gemini-3.5-flash-lite`; if unavailable, an explicit available selection shall be required rather than a claim that the default is usable. This default is configuration behaviour, not a guarantee of provider availability or pricing.

# <a id="interfaces"></a>5. External interface requirements

## 5.1 User interfaces

The interface shall use consistent navigation, responsive native-sized controls and a shared text-model selector. Unavailable actions shall explain their prerequisites. Sending, publishing and destructive actions shall require explicit confirmation.

| Workspace | Principal route / interface responsibility |
| --- | --- |
| Jobs | `/jobs` and `/jobs/:jobId`; unified JD, instruction input, approval, weights, applications, publishing and history. |
| Publishing | Inside `/jobs/:jobId`; intake, links, previews and publication history. The legacy publish route redirects to this workspace. |
| CV Extract (Applied Jobs) | `/cv-workspace/:jobId`; collect, process and review job CVs and scores. |
| Requirement advisor | `/jobs/:jobId/feasibility`; confirm criteria, inspect evidence and simulate changes. |
| Interviews Schedule | `/interviews`; scored roster, scheduling, synthetic transcripts, sessions and delivery. |
| Interview entry | `/interviews/:sessionId`; assigned participant/guest entry and room access. |
| Analysis & Reports | `/analysis-reports`; completed rounds, combined analysis, comparison and reports. |
| Candidates | `/candidates`; owned candidate directory and scoped erasure. |
| Candidate portal | `/candidate/*`; own jobs, applications, account and interviews. |
| Administration | `/admin/*`; accounts, processing policy, calendar, documents, public access and diagrams. |

CV and analysis workspaces shall open the first available job. A reusable drawer shall consolidate CV details and scores. Analysis and reports shall use a closable right-side drawer at approximately 70% desktop width or full width on small screens. Primary panels shall show concise stage counts and one start action, with expandable history and technical details.

Canonical and supported legacy routes shall enforce the same access rules. A direct URL shall not bypass authorization.

## 5.2 API and signaling interfaces

- Application APIs shall use the `/api/v1` prefix, validated request bodies, bounded pagination and documented OpenAPI contracts.
- Queue submission shall normally return an accepted operation identifier/status rather than wait for model completion. The advisor's bounded analysis orchestration is a documented synchronous exception.
- Authentication shall use protected cookies. Mutating application requests shall require the defined same-origin request protections.
- Errors shall carry a safe user-facing explanation and appropriate status; validation, authentication, forbidden, missing, conflict, capacity and service-failure conditions shall remain distinguishable.
- Interview signaling shall use participant-checked WebSockets and short-lived signaling tickets. Signaling shall not make transcript or evaluation data candidate-accessible.
- Supported JD progress streaming shall remain compatible with the chosen reverse proxy/public origin; an integration that cannot support it shall be documented as limited.

## 5.3 External service interfaces

| Integration | Contract and failure boundary |
| --- | --- |
| Text providers | Discovered available models; server-side credentials; bounded calls, safe errors and policy-aware retries. Supported adapters include Ollama, Gemini, Mistral, Groq, OpenRouter and Cloudflare Workers AI. |
| Ollama embeddings | Configured local/service endpoint and supported 768-dimensional vectors; incompatible dimensions shall be rejected. |
| Speech recognition | AssemblyAI v3 streaming with environment-selected Universal streaming and server-side API-key authentication; no local/Groq speech fallback. |
| Google Drive/Forms | Configured read-only OAuth access; bounded metadata/list/download requests; no Drive writes, form creation or automatic application-account association. |
| Blogger/Bluesky | Explicit publication using approved saved content and server-side posting credentials; platform limits and uncertain writes remain visible. |
| SMTP | Server-configured SSL or certificate-validated STARTTLS; bounded delivery, per-recipient history and explicit uncertain outcomes. |
| WebRTC/LiveKit | Authorized media transport; environment-dependent ICE/TURN or managed connectivity; no promise that application tunneling alone solves media connectivity. |
| Cloudflare | Conditional application HTTPS exposure; lifecycle and temporary-origin limitations remain visible to operators. |
| MCP client | Local stdio SDK transport with an interviewer session: guarded job-workspace actions and bounded read-only advisor tools. No public MCP listener is required. |

## 5.4 Hardware interfaces

Interview media requires user-authorized microphones and, for video/identity capabilities, cameras. The application shall handle missing devices or denied access with actionable messages. Local text/embedding models require operator-provided CPU, memory and storage capacity appropriate to the selected models; this baseline does not prescribe unverified minimum hardware.

# <a id="data-requirements"></a>6. Data requirements and lifecycle

## 6.1 Principal data groups

| Data group | Required information and relationships |
| --- | --- |
| Accounts and sessions | Role, account identity, password hash and hashed session token/expiry; guest access remains separate and room-scoped. |
| Company documents | Private source file, extraction state, located text/chunks and administrator provenance. |
| Jobs and versions | Interviewer owner, title/body, intake/approval, weights, versioned generation/edit provenance and selected sources. |
| Postings and application links | Platform/version, saved destination/link snapshot, processing state and remote URL. |
| Applications and CVs | Explicit account/job application, candidate association, private file identifier, source, source text, revisions and summaries. |
| Matching and scores | Job/CV snapshot, vector metadata, relevance/coverage, score components, weights, evidence and model provenance. |
| Scheduling and invitations | Candidate/CV/job/round linkage, appointment, delivery state, reviewed recipient and access grants. |
| Interview evidence | Lifecycle, consent, speaker-labelled transcript, timestamps and temporary audio processing state. |
| Optional identity | Encrypted expected-candidate descriptor, consent, expiry and derived match state. |
| Analyses and assessments | Interview/kind, source fingerprints, nullable findings, citations, component scores and saved round snapshot. |
| Advisor | Current confirmed job criteria, per-CV source-linked evidence and bounded job-level aggregate reports/tool trace. |
| Operational work | Queue/run identifiers, selected policy, stages, attempts, cancellation state, safe errors and cleanup records. |
| Office calendar | Versioned singleton policy, timezone, maintained range, common hours/breaks, weekly closures and weekday/date exceptions. |
| Synthetic interview work | Batch/item status, requested variation, source fingerprint, selected model, saved policy and target session; simulated evidence remains distinct from actual participation. |

## 6.2 Integrity requirements

**DR-01.** Persisted recruitment records shall retain explicit job and relevant candidate/application/round relationships. Association shall not be inferred solely from matching names or email addresses.

**DR-02.** Referential integrity and transaction boundaries shall prevent partially applied account/application creation, scheduling, reviewed configuration saves and selected-record erasure.

**DR-03.** Derived results shall retain the source revisions, relevant settings and provenance needed to determine whether they remain current.

**DR-04.** Source changes, cancellation, deletion or changed ownership shall be rechecked before saving delayed results. Old run identifiers shall not overwrite newer retries.

**DR-05.** Original private documents and source excerpts shall remain distinguishable from AI summaries, manual contact corrections and reviewer judgments.

**DR-06.** Unknown, unavailable, not discussed, failed and stale shall remain distinct from zero, negative evidence and successful completion in stored results and interfaces.

## 6.3 Retention and deletion

| Category | Retention / removal requirement |
| --- | --- |
| Original CV/company files | Private persistent storage until authorized deletion; physical cleanup may lag behind transactional removal while the cleanup worker retries. |
| Transcript text and assessments | Persist across normal restarts until authorized linked-record deletion. |
| Raw server transcription audio | Clear after successful/failed recognition; expire unprocessed audio under the configured retention policy while cleanup is running. |
| Unsent browser audio | Remove after successful upload and prune expired/undated chunks when the browser queue is accessed. |
| Video | Do not store interview video recordings in this baseline. |
| Identity reference | Encrypted, consent-controlled and time-limited; withdraw/expire/purge as specified in Appendix A. |
| Advisor evidence | Cascade with its CV or job configuration. |
| Advisor aggregate reports | Keep at most the latest 30 completed runs per job; mark changed-cohort reports stale; cascade on job deletion. |
| Drive import tombstones | Minimal remote file identifiers may remain to avoid unwanted reimport; they shall not imply deletion of external Drive files. |
| Backups, external copies and exports | Operator/provider retention applies; application erasure shall not claim automatic deletion of these copies. |

## 6.4 Migration and compatibility

Migrations shall preserve existing source/business records unless an authorized change explicitly removes them. Migration 0036 removes the obsolete advisor pool column while preserving report history; older separate-pool snapshots shall remain outdated. API and worker code shall be deployed consistently with the migration head.

# <a id="business-rules"></a>7. Business rules and calculation policies

**BR-01 - Human decision authority.** AI findings, rankings, face matches and advisor scenarios shall remain aids to human review. They shall not trigger an automatic hiring decision or disciplinary conclusion.

**BR-02 - Current approval.** Publication and dependent evaluation shall use the required approved JD version and saved weights. Updating a JD shall not silently rewrite earlier posts, sent emails or saved result snapshots.

**BR-03 - CV weighted total.** For technical skills `T`, relevant experience `E`, qualifications `Q`, and percentage weights `wT`, `wE`, `wQ`, the total shall be `(T*wT + E*wE + Q*wQ) / 100`, with weights summing to 100. A model shall not override the server-calculated total.

**BR-04 - Semantic labels.** The baseline thresholds are Matching at relevance at least 72%, Close Match at least 60% and below Matching, and Unmatched below Close Match. Relevance shall not be presented as a calibrated qualification probability.

**BR-05 - Interview aggregate.** The overall interview score shall be the equal-weight mean of all six assessable dimensions. A missing dimension shall suppress that aggregate rather than become zero.

**BR-06 - Assessment components.** CV and interview components shall remain separately inspectable. Consolidation shall not invent a new undifferentiated hiring score; missing optional analyses shall be explicit.

**BR-07 - Advisor baseline.** A CV is evidence-supported only when every mandatory criterion is supported. Any explicit negative mandatory criterion produces an explicit-gap classification; otherwise missing evidence produces an unresolved classification. Desirable criteria shall not exclude a CV.

**BR-08 - Advisor scenario bounds.** Essential locks shall be retained, each criterion changed at most once, and at least one mandatory requirement preserved. Numeric relaxation shall reuse directly cited experience years. Counts shall use the same job-CV denominator throughout a run.

**BR-09 - No implicit edits.** A simulation or Review JD Change action shall not modify the JD, score weights or saved candidate scores. Only the existing explicit editor save shall create the revised JD version.

**BR-10 - No application-volume claim.** The advisor shall describe evidence in submitted CVs. It shall not claim to explain non-applicants, advertising reach, salary competitiveness or future application volume.

**BR-11 - Source-grounding limits.** Exact quotation shall establish traceability only. A supported CV statement shall not be presented as verified ability, and an undiscussed claim shall not become a contradiction.

**BR-12 - External action uncertainty.** SMTP acceptance, remote publication requests and best-effort external cleanup shall retain their actual observable state. Ambiguous outcomes shall not be automatically repeated when repetition could duplicate an external action.

**BR-13 - Absolute semantic classification.** For a fixed JD/requirement set, saved CV content, embedding configuration and thresholds, matching shall be calculated per CV, independently of other CVs in the batch. For each JD requirement, take the best bounded cosine similarity among that CV's chunks, then average those similarities for its relevance. Adding other CVs shall not itself change that CV's match label. Rank position may change; source/model changes may require recomputation. A CV relevance score is distinct from the weighted LLM evaluation score.

**BR-14 - Scheduling scope.** The office allocator shall treat the configured interval as the slot length that must fit wholly within a working window. A dated holiday shall close that date; otherwise a date-specific override shall take precedence over weekly hours. It shall not extend the maintained date range automatically.

# <a id="non-functional-requirements"></a>8. Non-functional requirements

## 8.1 Performance and responsiveness

**NFR-PERF-01.** Long model, parsing and delivery work shall use persisted background processing with observable state. Non-AI requests shall not wait for that work to finish. The advisor orchestration shall remain bounded by its documented deadline.

**NFR-PERF-02.** Acceptance shall measure end-to-end processing of at least 20 sample CVs, including stage runtimes, failures, pass counts, provider/model and hardware/database conditions. Deterministic-provider timings shall not be presented as live-provider throughput.

**NFR-PERF-03.** The system shall support one active interview concurrently with background CV processing without losing stored work. Media stability, API responsiveness and transcript latency shall be measured in that combined workload.

**NFR-PERF-04.** The worker shall publish availability feedback and the UI shall identify an overdue heartbeat under the documented threshold. Transcript polling shall not be blocked by audio upload retries.

Specific production latency/throughput service levels require measured target-environment evidence and stakeholder agreement. This baseline does not convert a local benchmark into an availability or response-time guarantee.

## 8.2 Security

**NFR-SEC-01.** Passwords and session tokens shall be stored using the designated secure hashes; session cookies shall be HttpOnly, use the applicable SameSite policy and be Secure for public HTTPS deployment.

**NFR-SEC-02.** Secrets shall be supplied through private environment/operational configuration, excluded from browser bundles, source control, prompts, tool results and operational logs. The repository shall provide an unpopulated configuration example.

**NFR-SEC-03.** Inputs, upload formats, URLs, pagination and queue capacities shall be validated and bounded server-side. Sensitive file reads and source downloads shall require authorization.

**NFR-SEC-04.** Public API and media deployment shall use suitable secure transport and protected network configuration. Documented local HTTP exceptions shall remain limited to private testing.

**NFR-SEC-05.** Client errors shall not disclose stack traces, private paths, credentials, raw provider responses or internal prompts. Rendered reports and source text shall be escaped, and applicable responses shall disable caching and content sniffing.

## 8.3 Privacy and evaluation integrity

**NFR-PRIV-01.** Tests and demonstrations shall use authorized sample, fictional or appropriately anonymized data. Private applicant documents, transcripts, recordings, screenshots and dumps shall not enter the public repository.

**NFR-PRIV-02.** The application shall disclose which selected external services receive CV/job text, audio or media, and distinguish application deletion from external retention.

**NFR-PRIV-03.** Transcription and optional identity processing shall require explicit applicable consent and provide withdrawal/retention behaviour. Stored identity descriptors shall be encrypted and scoped to the expected candidate.

**NFR-PRIV-04.** Evaluation shall use job-relevant evidence, exclude detected contact/protected-trait information and retain unknown states. Documentation shall state that filtering, model instructions and exact citations do not guarantee fairness or correctness.

## 8.4 Reliability, usability and maintainability

**NFR-REL-01.** Persisted records and queued work shall survive ordinary service restarts. Each workflow shall recover, resume or expose an interrupted state according to its documented policy; distributed exactly-once execution is not promised.

**NFR-REL-02.** Transient failures shall use bounded timeouts/retries and applicable provider cooldowns. A failed dependency shall not erase unrelated successful work or silently switch to a different provider/calculation path.

**NFR-UX-01.** Primary workflows shall expose understandable empty, pending, active, complete, stale, cancelled and attention states. Keyboard-accessible controls, labelled inputs, non-colour-only feedback and usable narrow-screen layouts shall be provided; formal accessibility certification is outside current verification.

**NFR-MNT-01.** Code shall use page/feature ownership with separately shared services, validated API models, explicit workflow state and pinned dependencies. The README, OpenAPI contracts, source map and verification guidance shall remain consistent with released behaviour.

**NFR-OBS-01.** Structured operational logs shall identify safe operation/request context and failure category without recording candidate content, credentials, query tokens or raw prompts/responses.

# <a id="deployment"></a>9. Deployment and technical constraints

## 9.1 Required platform

| Layer | Baseline constraint |
| --- | --- |
| Backend and AI logic | Python, FastAPI and Pydantic validation. |
| Workflow orchestration | LangGraph with explicit state, nodes, transitions and error paths where applicable; durable coordinators manage bulk stages. |
| Frontend | Vue 3 Composition API with feature-owned components and shared UI/authentication/services. |
| Storage | PostgreSQL and pgvector for persistent relational/vector data; private named file volumes. |
| Packaging | Docker Compose services for frontend, API, worker, PostgreSQL and Ollama, with persistent private-file and model volumes. |
| MCP | Separate authenticated stdio services for job-workspace actions and read-only advisor calculations, using real SDK clients; independent clients share the advisor contract. |
| Repository | Git version history, ignored private data/secrets, reproducible configuration examples and documentation. |

## 9.2 Deployment requirements

The operator shall build/start the stack with the documented Compose command. Database readiness, migrations and configured Ollama model setup shall precede API readiness. The API and worker shall use compatible code, Docker service addresses and private volumes. A one-shot setup shall reuse installed models and pull missing nomic-embed-text:latest, llama3.2:3b, qwen2.5:3b and qwen2.5:0.5b models when automatic downloads are enabled; failed setup shall block dependent startup. Normal recreation shall preserve named-volume data. CPU operation is the default, with an optional NVIDIA GPU overlay. Managed cloudflared runs in the backend image; cloud AI, speech, mail and LiveKit Cloud remain external services.

The supported architecture uses one API process for in-memory signaling and one background-worker deployment. Horizontal scaling, shared signaling state, distributed locks/checkpointing and high-availability guarantees require additional design and acceptance.

## 9.3 Configuration and network assumptions

The default application port is 8080; API/database host access is loopback-bound by default. Public/LAN access shall use the documented origin, cookie and media settings. A reachable host shall remain awake and online for hosted interviews.

Provider keys, OAuth credentials, SMTP settings, application origins and conditional media/tunnel settings shall remain server/operator configuration. The advisor requires no new provider API key beyond the configured evidence-extraction model and its interviewer authentication.

## 9.4 Delivery obligations

Delivery shall include installation and lifecycle commands, configuration reference, scope/limits, sample-data guidance, relevant automated checks, an innovation rationale and a versioned repository baseline. Clean-machine startup, real media calls and human presentation shall be recorded only after actual execution; a helper script or local release tag shall not substitute for acceptance evidence.

# <a id="acceptance"></a>10. Verification and acceptance

## 10.1 Verification approach

Requirements shall be verified by the appropriate combination of schema/unit tests, API/permission tests, database migrations, worker lifecycle tests, real MCP protocol tests, rendered-component tests, production builds, browser review and deployment trials.

Each acceptance record shall identify the tested revision, environment, input data, expected/observed outcome and remaining limitation. Automated doubles may verify orchestration and source rules; they shall not be used as evidence of live model quality, delivery to an inbox or camera/microphone performance.

## 10.2 Acceptance scenarios

| Scenario | Required outcome and principal coverage |
| --- | --- |
| AC-01 Access isolation | Anonymous, wrong-role, other-owner and wrong-candidate requests cannot read or modify protected data; logout/expiry revokes later access. Covers FR-AUTH and NFR-SEC. |
| AC-02 JD lifecycle | Create/generate/edit/approve a JD; retain source/history; reject stale saves. Exercise one/two/three-weight instructions, dependent multi-tool actions, explicit publication and external links without a tunnel. Verify job-workspace MCP ownership, version and failure checks. Covers FR-JD, FR-PUB and BR-02. |
| AC-03 Intake and publication | Apply explicitly once per account/job, validate own CV upload, preview current saved links, enforce publishing prerequisites and duplicate protection. Covers FR-PUB. |
| AC-04 CV pipeline | Process a representative 20-CV set; verify stage barriers, pass-forward eligibility, successful-result reuse, later-upload isolation and retry/cancel/restart behaviour. Covers FR-CV, FR-SCR and NFR-PERF. |
| AC-05 Drive/form connection | Discover an accessible initialized upload question; save its private source; import supported new files once; reject invalid links and preserve valid configuration on failure. Covers FR-DRIVE. |
| AC-06 Scoring integrity | Recompute weighted totals, show nullable/missing evidence correctly, exclude unmatched CVs and mark changed sources stale. Covers FR-SCR and BR-03/04. |
| AC-07 Scheduling and mail | Verify score-70/Matching defaults, selection stability, office/time constraints, session-only mode, explicit email preview/send and uncertain-delivery handling. Covers FR-SCH. |
| AC-08 Live room and guest access | Verify assigned participants, single-use grant scope, lifecycle, media controls and revocation. Complete a two-device call on the target network. Covers FR-INT and NFR-PERF-03. |
| AC-09 Consent and transcript | Block capture without AssemblyAI consent/key; reject retired or untagged provider uploads; preserve speaker/text/timestamps and saved history; deduplicate formatted finals; bound/terminate streams, expose gaps, stop on withdrawal and enforce raw-audio retention. Verify actual recognition latency and language quality separately. Covers FR-STT. |
| AC-10 Optional identity | Verify consent, descriptor validation/encryption/expiry, withdrawal and unknown states without changing authorization. Covers FR-ID. |
| AC-11 Analysis and report | Assess complete rounds and compare all eligible same-job rounds, including repeated candidates and mixed synthetic/real context. Reject partial or stale results, preserve unassessed dimensions and print a readable source-backed report. Covers FR-ANA and FR-ASM. |
| AC-12 Advisor calculation | Use mixed-source CVs with extracted nonempty text; exclude unextracted files while retaining missing AI evidence as unknown. Verify AI drafts/exact excerpts, explicit save, snapshot changes after extraction, baseline counts, full-set simulations, locks, numeric bounds and source corrections. Keep the bottleneck panel absent and saved JD/scores unchanged. Covers FR-ADV-01 through FR-ADV-08 and FR-ADV-12 through FR-ADV-15. |
| AC-13 MCP execution | Discover/call all four advisor tools through real stdio and compare web/independent results. Exercise the separate job-workspace client with authorized explicit actions. Reject unauthorized, stale and oversized requests; fail visibly without a direct fallback. Covers FR-ADV-09 through FR-ADV-11 and FR-JD-09. |
| AC-14 Protection and deployment | Verify erasure/cascades, cleanup retries, safe logs, populated migrations, persistence and isolated clean startup. Check Ollama first setup, cached models, disabled downloads, failure propagation and optional GPU configuration. Covers FR-OPS, DR and deployment constraints. |
| AC-15 Office and session management | Exercise disabled rules, common/short-day hours, inherited breaks, weekly and dated holidays, date overrides, range exhaustion and concurrent calendar edits. Verify repeated rounds, status/order/search and selected session cascades. Covers FR-OPS-07 through FR-OPS-09, FR-SCH-10/11 and BR-14. |
| AC-16 Synthetic interviews | Queue different rounds of one candidate; verify request bounds, varied fictional output, late source/activity rejection, cancellation, same-session saving, synthetic labels, invitation cancellation and no attendance inflation. Covers FR-TST. |
| AC-17 Shared selection and directory | Verify per-account model selection, unavailable defaults, logout isolation and queued snapshots; inspect owned directory counts, job-only scores and overview isolation. Covers FR-AI and FR-DIR. |
| AC-18 Edge evidence and communication | Keep per-CV semantic labels stable when adding unrelated CVs. Exercise nullable/no-interview Q&A and completed low-evidence quality when interviewer speech is absent; do not fabricate competency scores. Verify recognition-gap discard, safe invitation placeholders and failed-only bounded Resend. Covers BR-13, FR-ANA-06/09, FR-STT-07 and FR-SCH-08/09. |

## 10.3 Evidence state at this baseline

This 27 October SRS revision synchronizes requirements with the current implementation and dated repository verification records. Recent focused checks cover extracted-only advisor membership, selected-model requirement drafting, multi-criterion MCP simulations, low-evidence quality completion and comparison of completed rounds. Earlier full-suite and deployment records remain historical evidence. Updating this specification does not constitute a new runtime acceptance run or prove every environment has passed.

Remaining external acceptance includes browser visual/print review of application reports, real-model extraction and scoring interpretation, sustained two-device media/transcription behaviour, live SMTP/platform/Google integrations as configured, deployment-specific concurrent mutation/restart behaviour and a true cold-machine installation. Detailed evidence and qualifications remain in [verification.md](docs/verification.md) and [progress.md](docs/progress.md).

# <a id="traceability"></a>11. Requirements traceability

## 11.1 Functional traceability

| SRS family | Current WBS / assignment relationship | Acceptance |
| --- | --- | --- |
| FR-AUTH | 1.3; N9 access separation | AC-01 |
| FR-JD | 2.1-2.3; company RAG and F1/F2 preparation | AC-02 |
| FR-PUB | 2.4; publishing, application links and candidate intake | AC-03 |
| FR-CV | 2.5; F1 CV screening and private processing | AC-04 |
| FR-DRIVE | Current 2.4/2.5 intake extensions | AC-05 |
| FR-SCR | 2.6; F1 ranking and F2 evidence-based scoring | AC-04, AC-06, AC-18 |
| FR-SCH | 2.7.1, 3.1 and current scheduling refinements | AC-07, AC-15, AC-18 |
| FR-INT | 3.1-3.2; F3 video interview and public guest extension | AC-08 |
| FR-STT | 3.3; F4 speech recognition/transcription | AC-09, AC-18 |
| FR-ID | 3.4; optional F7 candidate identity/profile | AC-10 |
| FR-ANA | 4.1-4.4; F5 and optional F8/F9/F10 analyses | AC-11, AC-18 |
| FR-ASM | 5.1-5.3; F6 consolidation, comparison and reports | AC-11 |
| FR-ADV | 8.2 F11; current MCP catalog supersedes the original 5.4 catalog | AC-12, AC-13 |
| FR-OPS | 1.4, 2.7.2, 6.1-6.4 and approved 8.1 refinements | AC-14, AC-15 |
| FR-DIR | 1.2/1.3, 6.1.2 and current 8.1 workspace refinements | AC-01, AC-17 |
| FR-TST | Testing extensions to 2.5, 3.1/3.3 and 8.1; supports F5/F6 demonstrations | AC-16 |
| FR-AI | 1.4 and current 8.1 shared-selector refinements | AC-17 |

## 11.2 Non-functional traceability

| Assignment requirements | SRS coverage |
| --- | --- |
| N1-N6: throughput, latency, media, responsiveness, concurrency, degradation | NFR-PERF-01 through NFR-PERF-04; NFR-REL-02; AC-04/08/09. |
| N7-N12: credentials, validation, access, transport, dependencies, safe errors | FR-AUTH; NFR-SEC-01 through NFR-SEC-05; NFR-MNT-01. |
| N13-N20: authorized data, repository hygiene, minimization, consent, disclosure, erasure, fairness | FR-ID; FR-OPS-04 through FR-OPS-06; DR-05/06; NFR-PRIV-01 through NFR-PRIV-04; NFR-OBS-01. |
| N21-N26: reproducibility, logging, code quality, documentation, usability, persistence | NFR-REL-01; NFR-UX-01; NFR-MNT-01; NFR-OBS-01; Section 9. |
| D1-D8: containers, startup, Compose, configuration, volumes, clean verification, image hygiene, commands | Section 9; AC-14; README/deployment acceptance. |
| G1-G8: repository access, documentation, incremental history, descriptive commits, branches, hygiene, project records, tag | Section 9.4 and project delivery records; repository/presentation acceptance remains separately evidenced. |

WBS modules 7 and 8.1 track risks/corrections rather than a second independent product. Their effects are incorporated in the current requirements, constraints and verification records. This SRS does not replace detailed task estimates or progress tracking.

## 11.3 Innovation acceptance relationship

| Assignment criterion | SRS requirement / delivery evidence |
| --- | --- |
| C1-C2: originality and relevance | FR-ADV and BR-07 through BR-11 define requirement-combination feasibility, distinct from candidate scoring. The rationale in [innovation.md](docs/innovation.md) explains the problem, value and alternatives; originality remains an evaluator judgment. |
| C3-C4: rationale and independent design | The separate innovation rationale supplies the written design argument. Authorship/independent-design assessment requires project evidence and evaluator review; this SRS does not certify it. |
| C5-C6: working implementation and integration | AC-12/13 exercise the job workspace, saved CV evidence, actual MCP path and explicit JD-edit handoff. Target deployment demonstration remains separately recorded. |
| C7-C8: documentation and presentation | README, innovation guide and the delivery runbook describe the feature. A final live demonstration and justification must be recorded after it occurs. |

# <a id="assumptions"></a>12. Assumptions, risks and open decisions

## 12.1 Assumptions

- The company is entitled to use supplied job material, applicant documents and the selected external services.
- Participants provide the required consent, and the operator selects a suitable lawful deployment/privacy policy.
- The interviewer reviews AI output and has authority to approve job requirements and recruitment communications.
- The host, storage and configured providers have sufficient capacity; relevant provider quotas and internet connectivity are available.
- Interview accounts/application links are explicitly associated, and source data may remain incomplete or incorrect.

## 12.2 Principal risks and required treatment

| Risk | Required treatment / residual limit |
| --- | --- |
| Unsupported AI interpretation | Preserve citations, unknown states and human review; exact text matching does not validate the judgment. |
| Provider outage, quotas or model changes | Discover models, use bounded attempts, retain safe errors and permit explicit retry. |
| Poor scans, mixed languages or audio | Expose parsing/transcription gaps and permit source review; measure quality with representative inputs. |
| Media/network failure | Use suitable secure origins and ICE/TURN or configured LiveKit; verify on target devices/networks. |
| Concurrent edits or delayed results | Check versions, snapshots, ownership and run identifiers before persistence. |
| Residual personal data | Apply scoped erasure, retention and private storage; manage backups, exports and external copies separately. |
| Misuse of advisor relaxation | Retain essential locks and show trade-offs; do not claim that increased supported counts imply better hires or more applications. |
| Host outage or scaling pressure | Retain persistent data; use the supported single-instance boundaries; design additional availability/scaling before expansion. |

## 12.3 Open acceptance decisions

1. Agree production hardware, workload, latency/throughput targets and an actual measurement protocol.
2. Confirm the production identity of the data controller, consent wording, backup retention and external-provider policy.
3. Decide whether public deployment requires additional controls currently absent, including recovery, verification, throttling or malware scanning.
4. Complete accessibility/browser/device review and assess whether formal conformance is required.
5. Record stakeholder acceptance of live model/media/integration behaviour and clean-machine installation.

Changes to these decisions shall be versioned with their effect on scope, data protection, architecture and acceptance. Approval of this document shall not automatically approve an untested deployment or an external publication.

# <a id="limits"></a>13. Appendix A: Supported limits and defaults

These values describe the current baseline. A configurable setting shall be validated within its supported range and saved with new work where applicable. Changing a limit requires corresponding validation, interface, documentation and test updates.

| Area | Baseline limit / default |
| --- | --- |
| Private PDF/DOCX upload | 10 MB per file; interviewer CV upload up to 50 files / 100 MB per request. |
| Job CV collection | Up to 1,000 CVs per job. |
| CV processing | Up to 100 CVs per processing sub-batch; the durable full workflow advances the saved cohort through stage barriers. |
| New CV/model attempt policy | Default 120 seconds and 3 total attempts; supported 5-600 seconds and 1-5 attempts. |
| CV parsing safeguards | Up to 200 PDF pages, 50 OCR images, 12 megapixels/image and 1 million extracted characters. Unsupported/oversized inputs may fail. |
| CV AI input | Bounded saved input, including an 80,000-character JSON cap for relevant CV analysis paths. |
| Semantic embeddings | 768 dimensions; default relevance thresholds 72% Matching and 60% Close Match. |
| Drive check | Up to 50 eligible files / 100 MB per explicit check; direct children only; bounded listing. |
| Invitation selection | Up to 500 applicants per request, subject to available pending-mail capacity and other eligibility rules. |
| Scored-roster filters | Minimum score 70 and Matching by default; score selector range 0-100. |
| Office calendar | Disabled by default; Asia/Dhaka or UTC; maintained range spanning at most 730 days; at most 10 breaks per office-day definition. |
| Scheduling interval / deletion | 5-240 minutes, default 30; selected session deletion up to 1,000 IDs per request. |
| Invitation bodies / retries | Up to 6,000 characters and 32 allowlisted placeholder occurrences; three delivery attempts, with explicit retry only for eligible failed mail. |
| Synthetic transcript generation | 1-50 distinct eligible sessions per request; 2-12 main questions (default 6), up to 2 follow-ups per question; English/Bangla/mixed. |
| Shared text-model default | Gemini / `gemini-3.5-flash-lite`, subject to configured provider/model discovery; speech and embeddings are independent. |
| Application session | Default 8 hours, configurable within the supported server range. |
| Guest access | Room-scoped session for up to 8 hours; invitation grant expires 24 hours after scheduled start and is single-use. |
| AssemblyAI speech | Server-side API key; ASSEMBLYAI_SPEECH_MODEL defaults to universal-3-6-pro, with Universal-3.5 Pro / English / Multilingual streaming alternatives; Universal streaming does not support Bangla; 30-second total request deadline (10-120 configurable), 1-4 concurrent chunks (default 2). |
| Raw unprocessed audio | Default expiry after 30 minutes, enforced while cleanup runs. |
| Transcript chunk admission | Up to 10 seconds / 350 KB per uploaded chunk; 120 outstanding chunks globally; 14,400 chunks and two-hour offsets per session. |
| Face reference | One eligible expected-candidate reference; 256-dimensional descriptor; expiry after 30 days. |
| Face-match state | Baseline cosine threshold 0.85; refresh/expiry state is not a calibrated probability or identity proof. |
| Advisor criteria and changes | At most 10 confirmed criteria and 10 custom changes; at least 1 mandatory criterion remains and locked criteria cannot change. Experience thresholds/observations are finite values from 0 to 60 years. |
| Advisor evidence | Up to 100 queued items per dispatch within global capacity; evidence pages up to 10 records. |
| Advisor execution | Up to 3 concurrent analysis/source operations; analysis orchestration deadline 90 seconds. |
| MCP output/read bounds | Tool output up to 160,000 UTF-8 bytes; upstream reads up to 3 MB with a 15-second request bound. |
| Advisor history | Latest 30 completed reports per job; workspace returns the latest 10. |
| Worker availability | Heartbeat approximately every 5 seconds; interface flags absence after 30 seconds. |

# <a id="pdf-export"></a>14. Appendix B: PDF export guidance

## 14.1 Recommended export method

1. Open this file in a Markdown renderer that supports tables, embedded HTML and the included CSS. A browser-based rendered HTML view is suitable.
2. Choose **Print / Save as PDF**, paper **A4**, portrait orientation and **100%** scale.
3. Enable **background graphics** so table shading and cover accents remain visible.
4. Disable the browser's default headers/footers to avoid duplicate titles, URLs and page numbers.
5. Retain the stylesheet's margins; it defines section-break rules, repeated table headings and running footer/page numbers for compatible print engines.
6. Review every exported page for table clipping, isolated headings, font substitution and working contents links before distributing it.

## 14.2 Portability

The requirements remain readable as ordinary Markdown. The cover and print controls use embedded HTML/CSS; viewers that sanitize styles may show the content without the designed pagination. Some Markdown-to-LaTeX/PDF tools ignore HTML, CSS and browser page counters. Use a compatible HTML/browser export path for the intended presentation rather than assuming identical output from every exporter.

The document uses system fonts, text and compact tables without remote images or diagram plug-ins. Export should not require uploading project data to an external conversion service. Keep the editable `srs.md` as the source of record and identify the document version/date on any distributed PDF.
