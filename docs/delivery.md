# Delivery and demonstration guide

Local delivery candidate: `v0.6.0-rc.1`. This is a release candidate while the live/cold-machine checks in [verification.md](verification.md) and the actual presentation remain pending. No remote release or Git push is part of this delivery.

## Before the demonstration

1. Follow the [README](../README.md) on the target machine. Create separate administrator, interviewer and fictional candidate accounts. Keep real applicant data and credentials out of demonstrations and screenshots.
2. Select an actually available text model in the sidebar. Confirm Ollama has the configured 768-dimensional embedding model. Choose local or Groq speech and explain which data leaves the machine.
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
| 20-23 min | Show scoped candidate deletion using disposable fictional records, background file cleanup, safe errors and read-only MCP tool boundaries. |
| 23-25 min | State measured versus unverified results, discuss limits, demonstrate the current Module 8 innovation with its recorded verification limits and answer questions. |

Keep prepared fictional completed results for provider outages. Clearly label them as previously generated examples. Never present synthetic transcript text as a real interview. Sending actual email or publishing a real post is optional and must use an intended demonstration recipient/account.

## Release checklist

- Review `.env.example`, migration head and installed provider settings. Never commit `.env`, session tokens, dumps or real CV/media.
- Run the checks in [verification.md](verification.md) and the tracked-file checker. Retain the controlled benchmark's provider/database qualifications.
- On the isolated target, verify database/private-file persistence after restart and cascade deletion while workers are active.
- Rehearse the deck in `delivery-demo.pptx` and the sequence above with fictional data. Record the actual presentation date and outcome afterward.
- Keep [WBS actuals](wbs-actuals.md) accurate. A prepared helper, slide deck or local tag is not evidence of a live presentation or cold-machine installation.
