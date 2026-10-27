# Delivery and demonstration guide

Local delivery candidate: `v0.6.0-rc.1`. This is a release candidate while the live/cold-machine checks in [verification.md](verification.md) and the actual presentation remain pending. No remote release or Git push is part of this delivery.

## Before the demonstration

1. Follow the [README](../README.md) on the target machine. Create separate administrator, interviewer and fictional candidate accounts. Keep real applicant data and credentials out of demonstrations and screenshots.
2. Select an actually available text model in the sidebar. Confirm Ollama has the configured 768-dimensional embedding model. Configure ASSEMBLYAI_API_KEY for interview speech and explain that consented audio goes to AssemblyAI.
3. Configure office hours/breaks/holidays if demonstrating constrained scheduling. Prepare a synthetic job and enough fictional CVs, including matches, close matches and unrelated CVs.
4. Complete the recorded acceptance checklist before describing the installation or live call as verified. Preserve logs only after checking they contain safe operational metadata.

## Suggested 25-minute presentation

| Time | Demonstration |
| --- | --- |
| 0-3 min | Explain the recruitment problem, roles, architecture and human-review boundary. |
| 3-6 min | Upload a synthetic company policy, generate/refine a JD, set weights and approve it. |
| 6-11 min | Collect synthetic applications and start the four CV stages once. Navigate away and return, explain pass counts, show evidence/contact details for an eligible ranked CV. |
| 11-15 min | Schedule repeated rounds within office rules and explain invitation delivery. Join a call with fictional accounts if the devices/network are verified. Show interviewer-only captions and transcription consent. |
| 15-20 min | Use a prepared completed synthetic round. Start Analysis & reports, inspect all five outcomes in one drawer and compare current saved assessments. Explain evidence links, missing discussion and stale sources. |
| 20-24 min | Open Requirement feasibility for a prepared fictional job/pool. Show a pair bottleneck, retained essential criterion, a custom scenario, source review and the JD review note. Run the independent MCP demo and compare its snapshot/counts with the web report. Use disposable records for deletion if time permits. |
| 24-25 min | State measured versus unverified results, explain unknown evidence and human review, and answer questions. |

Keep prepared fictional completed results for provider outages. Clearly label them as previously generated examples. Never present synthetic transcript text as a real interview. Sending actual email or publishing a real post is optional and must use an intended demonstration recipient/account.

The advisor walkthrough, exact six-record calculation example, MCP login/demo/logout commands and environment guidance are in [innovation.md](innovation.md#running-and-demonstrating-the-delivered-feature). The old general assessment/ranking MCP catalog has been replaced by the single advisor server.

## Release checklist

- Review `.env.example`, migration head and installed provider settings. Never commit `.env`, session tokens, dumps or real CV/media.
- Run the checks in [verification.md](verification.md) and the tracked-file checker. Retain the controlled benchmark's provider/database qualifications.
- On the isolated target, verify database/private-file persistence after restart and cascade deletion while workers are active.
- Rehearse [the reviewed presentation](slide/NiyogAyna_Presentation_Guide.pptx) and the sequence above with fictional data. Its eleven required sections include the supplied screenshots and architecture diagrams; [the slide guide](slide/README.md) maps their final slide numbers and retains the original capture reference. Record the actual presentation date and outcome afterward.
- Keep [WBS actuals](wbs-actuals.md) accurate. A prepared helper, slide deck or local tag is not evidence of a live presentation or cold-machine installation.
