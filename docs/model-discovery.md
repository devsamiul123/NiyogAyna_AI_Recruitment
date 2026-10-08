# Model discovery

The browser calls `GET /api/v1/ai/models?provider=...`. The backend queries the selected provider using server-side configuration; credentials are never returned to the browser. These are provider catalog entries, not a model list invented by the application.

| Provider | Catalog request | Filtering |
| --- | --- | --- |
| Ollama | `GET /api/tags`, then `POST /api/show` | Installed models with a completion capability; remote/cloud and embedding entries excluded. Metadata checks use bounded concurrency. |
| Gemini | `GET /v1beta/models` with pagination | `generateContent` support, text suitability, retirement rules and legacy-access policy. |
| Mistral | `GET /v1/models` | Explicit chat-completion capability; archived, deprecated and non-text entries excluded; connected alias families collapsed to one eligible ID, preferring dated versions. |
| Groq | `GET /openai/v1/models` | Active entries; speech, transcription, embedding, guard and other unsupported model types excluded. |
| OpenRouter | `GET /api/v1/models` | Text input/output and zero prompt/completion/request pricing. |
| Cloudflare Workers AI | `GET /accounts/{account}/ai/models/search?task=Text Generation` | Paginated entries with an explicit text-generation task; experimental/deprecated entries excluded. |

IDs are deduplicated. Mistral lists bidirectional aliases, so removing every ID that occurs in another entry's aliases would empty the catalog; alias grouping now retains one representative per family. A read-only check on 2026-10-08 returned HTTP 200, 46 catalog entries and eight eligible distinct families with the configured account. Distinct IDs with the same display name get an ID suffix so the options are distinguishable; different model versions remain separate. The long-lived worker caches catalog results for five minutes; API requests use fresh provider instances, and the refresh button forces discovery. Queue submission also checks a fresh catalog.

A catalog is not proof that inference works for a particular account: IAM restrictions, project eligibility, quotas and billing can still reject a listed model. No paid generation probes run across every model. A generation 404 or explicit unsupported/retired-model rejection hides that model for 30 minutes. Rejections are stored in the database under a hash of the provider configuration/credential scope so another key does not inherit the block. Authentication and quota errors are not treated as model retirement.

## Gemini 2.5

Google's notice, checked on 2026-10-08, says stable Gemini 2.5 models are limited to users who actively used them previously; it does not classify the entire stable series as shut down. New projects may see a catalog entry and still lack generation access. The app hides these entries by default. Existing eligible accounts can set `AI_INCLUDE_LEGACY_GEMINI_MODELS=true` and restart the API/worker; retired previews and non-text models stay excluded.

[Google's lifecycle notice](https://ai.google.dev/gemini-api/docs/deprecations) · [Mistral model cards](https://docs.mistral.ai/api/endpoint/models) · [Groq catalogs](https://console.groq.com/docs/models) · [OpenRouter catalog fields](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties) · [Cloudflare model search](https://developers.cloudflare.com/api/resources/ai/subresources/models/methods/list/)

## Generation progress

JD generation uses a 4,096-token request budget, bounded response/event sizes, deadlines and capped retries. All six adapters use ordinary text output without native schemas or JSON mode for this workflow. Explicit unsupported streaming falls back to a complete response before any output, within the attempt deadline. Optional explicit-schema adapter calls retain compatibility handling; JD creation/regeneration does not use them.

The worker persists real JD received-character counts and workflow stages. The UI polls each second; percentages reflect stages, not token completion. It generates a complete Markdown JD first, then uses a separate selected-provider/model call to identify short missing/recommended bullets. These are saved separately and displayed below Version history. Empty, oversized or unclosed reasoning-only JD output can retry. Failed suggestion review marks recommendations unavailable and keeps the completed JD, with a general review bullet. This adds one bounded model call after successful document generation, without consuming another JD attempt. Generated facts and completeness require human review against the supplied request/company sources. Sources are rechecked before saving; no external company lookup occurs. Provider errors distinguish access, billing, quota, context and safety; logs exclude raw provider errors and generated text.

Google's catalogs and lifecycle policies change. New retirements still require current metadata, a rejected generation, or an update to the app's explicit retirement rules.
