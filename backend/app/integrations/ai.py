import asyncio
import re
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from time import monotonic, perf_counter
from urllib.parse import quote
import httpx
from fastapi import Depends
from sqlalchemy.orm import Session, sessionmaker
from app.db.session import get_db
from app.core.config import get_settings
from app.core.logging import log_event
from app.integrations.model_catalog import collapse_aliases, distinct_models, eligible
from app.modules.ai.models import UnavailableModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

MODEL_ID = re.compile(r"^[a-zA-Z0-9@][a-zA-Z0-9_./:@+-]{0,199}$")
LABELS = {"ollama": "Ollama (local)", "gemini": "Gemini", "mistral": "Mistral", "groq": "Groq", "openrouter": "OpenRouter (free models)", "cloudflare": "Cloudflare Workers AI"}
CLOUDFLARE_JSON_MODELS = {"@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/meta/llama-3-8b-instruct",
                          "@cf/meta/llama-3.1-8b-instruct", "@hf/nousresearch/hermes-2-pro-mistral-7b",
                          "@hf/thebloke/deepseek-coder-6.7b-instruct-awq", "@cf/deepseek-ai/deepseek-r1-distill-qwen-32b"}

class ProviderError(Exception):
    def __init__(self, code, message, retryable=False, retry_after=0):
        super().__init__(message)
        self.code, self.message, self.retryable, self.retry_after = code, message, retryable, retry_after

def configuration(settings, provider):
    if provider == "ollama":
        return settings.ollama_base_url.rstrip("/"), {}
    keys = {"gemini": settings.gemini_api_key, "mistral": settings.mistral_api_key, "groq": settings.groq_api_key,
            "openrouter": settings.openrouter_api_key, "cloudflare": settings.cloudflare_api_token}
    urls = {"gemini": "https://generativelanguage.googleapis.com/v1beta", "mistral": "https://api.mistral.ai/v1",
            "groq": "https://api.groq.com/openai/v1", "openrouter": "https://openrouter.ai/api/v1",
            "cloudflare": f"https://api.cloudflare.com/client/v4/accounts/{settings.cloudflare_account_id}/ai"}
    if provider not in keys:
        raise ProviderError("unknown_provider", "Choose a supported provider")
    key = keys[provider].get_secret_value()
    if not key or (provider == "cloudflare" and not settings.cloudflare_account_id):
        raise ProviderError("not_configured", "This provider is not configured")
    return urls[provider], {"x-goog-api-key": key} if provider == "gemini" else {"Authorization": f"Bearer {key}"}

def provider_options(settings):
    result = []
    for provider, label in LABELS.items():
        try:
            url, _ = configuration(settings, provider)
            configured = bool(url)
        except ProviderError:
            configured = False
        result.append({"id": provider, "label": label, "configured": configured, "local": provider == "ollama"})
    return result

def retry_delay(value):
    try:
        return max(0, float(value))
    except (ValueError, TypeError):
        try:
            return max(0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 0

def free_model(model):
    try:
        pricing = model.get("pricing", {})
        return all(Decimal(str(pricing.get(key, "-1"))) == 0 for key in ["prompt", "completion"]) and Decimal(str(pricing.get("request", "0"))) == 0
    except (InvalidOperation, TypeError):
        return False


def generation_error(response, settings, content):
    status = response.status_code
    body = content.decode(errors="replace").casefold()
    delay = retry_delay(response.headers.get("Retry-After"))
    retryable = status in {408, 429, 500, 502, 503, 504} and delay <= settings.ai_retry_max_seconds
    if status == 401:
        return ProviderError("provider_auth", "Provider credentials were rejected; check the configured API key")
    if status == 402:
        return ProviderError("provider_billing", "Provider credits or billing are required; check the provider account or choose another provider")
    if status == 403:
        return ProviderError("provider_auth", "Provider access was denied; check account permissions and model access")
    if status == 429:
        return ProviderError("rate_limit", "Provider rate limit or quota was reached; wait or check the provider account", retryable, delay)
    if status in {400, 422}:
        unsupported = any(word in body for word in ["not supported", "does not support", "unsupported", "not available", "not allowed", "unknown", "unrecognized"])
        if any(word in body for word in ["json_validate_failed", "json mode couldn't be met", "failed to generate json"]):
            return ProviderError("invalid_sections", "Provider could not generate valid JSON; retry or choose another model", True)
        if unsupported and any(word in body for word in ["response_format", "responseformat", "responsemimetype", "responsejsonschema", "json mode", "json_schema", "structured output"]):
            return ProviderError("unsupported_format", "Selected model does not support the requested JSON format")
        if unsupported and "stream" in body:
            return ProviderError("unsupported_stream", "Selected model does not support streaming")
        if any(word in body for word in ["context_length_exceeded", "context length", "context window", "too many tokens", "maximum context"]):
            return ProviderError("context_limit", "Request exceeds this model's context limit; shorten requirements or select fewer documents")
    if status == 404 or status in {400, 422} and "model" in body and any(word in body for word in ["not found", "does not exist", "decommission", "retired", "model_not_supported", "model is not supported"]):
        return ProviderError("model_unavailable", "Provider rejected this model; choose another model (hidden for 30 minutes)")
    if status in {400, 422}:
        return ProviderError("provider_http", "Provider rejected the request parameters (HTTP " + str(status) + "); choose another model or check provider limits")
    return ProviderError("provider_http", "Provider generation failed (HTTP " + str(status) + "); retry later", retryable, delay)


def gemini_schema(schema):
    allowed = {"$defs", "$ref", "type", "title", "description", "enum", "items", "minItems", "maxItems", "minimum", "maximum", "anyOf", "properties", "additionalProperties", "required"}
    result = {}
    for key, value in schema.items():
        if key == "const":
            result["enum"] = [value]
        elif key in {"properties", "$defs"}:
            result[key] = {name: gemini_schema(item) for name, item in value.items()}
        elif key in allowed:
            if isinstance(value, dict):
                result[key] = gemini_schema(value)
            elif isinstance(value, list):
                result[key] = [gemini_schema(item) if isinstance(item, dict) else item for item in value]
            else:
                result[key] = value
    return result


async def bounded_body(response, limit, truncate=False):
    parts, total = [], 0
    async for chunk in response.aiter_bytes():
        if total + len(chunk) > limit:
            if truncate:
                parts.append(chunk[:limit - total])
                break
            raise ProviderError("provider_response", "Provider response exceeds processing limits")
        parts.append(chunk)
        total += len(chunk)
    return b"".join(parts)


async def stream_events(response, ndjson=False):
    buffer, parts, total, event_size = "", [], 0, 0

    async def lines():
        nonlocal buffer, total
        async for chunk in response.aiter_text():
            total += len(chunk)
            if total > 2_000_000:
                raise ProviderError("provider_response", "Provider stream exceeds processing limits")
            buffer += chunk
            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                if len(line) > 100000:
                    raise ProviderError("provider_response", "Provider stream event exceeds processing limits")
                yield line.rstrip("\r")
            if len(buffer) > 100000:
                raise ProviderError("provider_response", "Provider stream event exceeds processing limits")
        if buffer:
            yield buffer

    async for line in lines():
        if ndjson:
            if line.strip():
                yield line.strip()
        elif line.startswith("data:"):
            part = line[5:].lstrip()
            event_size += len(part)
            if event_size > 100000:
                raise ProviderError("provider_response", "Provider stream event exceeds processing limits")
            parts.append(part)
        elif not line.strip() and parts:
            yield "\n".join(parts)
            parts, event_size = [], 0
        elif line.startswith("{") and not parts:
            yield line
    if parts:
        yield "\n".join(parts)

class Providers:
    def __init__(self, client, settings=None, sessions=None):
        self.client, self.settings = client, settings or get_settings()
        self.cache = {}
        self.sessions = sessions
        self.unavailable = {}
        self.model_parameters = {}

    def credential_scope(self, provider):
        base, headers = configuration(self.settings, provider)
        return sha256((base + json.dumps(headers, sort_keys=True)).encode()).hexdigest()

    def blocked_models(self, provider):
        blocked = {model for (name, model), expires in self.unavailable.items() if name == provider and expires > monotonic()}
        if self.sessions:
            with self.sessions() as db:
                blocked.update(db.scalars(select(UnavailableModel.model).where(
                    UnavailableModel.credential_scope == self.credential_scope(provider), UnavailableModel.provider == provider,
                    UnavailableModel.expires_at > datetime.now(timezone.utc),
                )))
        return blocked

    def block_model(self, provider, model):
        self.unavailable[provider, model] = monotonic() + 1800
        self.cache.pop(provider, None)
        if self.sessions:
            with self.sessions() as db:
                key = self.credential_scope(provider), provider, model
                insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
                expires = datetime.now(timezone.utc) + timedelta(minutes=30)
                statement = insert(UnavailableModel).values(credential_scope=key[0], provider=provider, model=model, expires_at=expires)
                db.execute(statement.on_conflict_do_update(index_elements=["credential_scope", "provider", "model"], set_={"expires_at": expires}))
                db.commit()

    async def request(self, provider, method, path, **options):
        base, headers = configuration(self.settings, provider)
        started = perf_counter()
        status = None
        try:
            response = await self.client.request(method, f"{base}{path}", headers=headers, **options)
            status = response.status_code
            if status >= 400:
                delay = retry_delay(response.headers.get("Retry-After"))
                retryable = status in {408, 429, 500, 502, 503, 504} and delay <= self.settings.ai_retry_max_seconds
                messages = {401: "Provider credentials were rejected", 403: "Provider access was denied", 404: "Provider model or endpoint is unavailable",
                            429: "Provider rate limit or quota was reached"}
                code = "rate_limit" if status == 429 else "provider_auth" if status in {401, 403} else "provider_http"
                raise ProviderError(code, messages.get(status, "Provider request failed"), retryable, delay)
            data = response.json()
            if not isinstance(data, dict) or data.get("success") is False or data.get("error"):
                raise ProviderError("provider_response", "Provider returned an unsuccessful response")
            return data
        except httpx.TimeoutException:
            raise ProviderError("timeout", "Provider response timed out", True) from None
        except httpx.RequestError:
            raise ProviderError("connection", "Could not connect to the provider", True) from None
        except ValueError:
            raise ProviderError("provider_response", "Provider returned an invalid response") from None
        finally:
            log_event("AI_MODEL", "provider_request", provider=provider, method=method, http_status=status,
                      duration_ms=round((perf_counter() - started) * 1000))

    async def models(self, provider, refresh=False):
        try:
            async with asyncio.timeout(12):
                return await self.load_models(provider, refresh)
        except TimeoutError:
            raise ProviderError("timeout", "Model discovery timed out; refresh to try again", True) from None
        except (KeyError, TypeError, AttributeError, IndexError, ValueError):
            raise ProviderError("provider_response", "Provider returned an invalid model list") from None

    async def load_models(self, provider, refresh=False):
        cached = self.cache.get(provider)
        if cached and not refresh and monotonic() - cached[0] < 300:
            blocked = await asyncio.to_thread(self.blocked_models, provider)
            return [item for item in cached[1] if item["id"] not in blocked]
        models = []
        if provider == "ollama":
            data = await self.request(provider, "GET", "/api/tags", timeout=10)
            semaphore = asyncio.Semaphore(4)
            async def local_model(item):
                name = item.get("name", "")
                if not MODEL_ID.fullmatch(name) or item.get("remote_host") or item.get("remote_model") or name.endswith(("-cloud", ":cloud")) or not eligible(provider, item, self.settings):
                    return None
                async with semaphore:
                    try:
                        metadata = await self.request(provider, "POST", "/api/show", json={"model": name}, timeout=5)
                    except ProviderError:
                        return None
                if "completion" not in metadata.get("capabilities", []):
                    return None
                return {"id": name, "label": name}
            models = [item for item in await asyncio.gather(*(local_model(item) for item in data.get("models", [])[:100])) if item]
        elif provider == "gemini":
            token = ""
            for _ in range(10):
                data = await self.request(provider, "GET", "/models", params={"pageSize": 1000, "pageToken": token}, timeout=10)
                models.extend({"id": item.get("name", "").removeprefix("models/"), "label": item.get("displayName", item.get("name"))}
                              for item in data.get("models", []) if eligible(provider, item, self.settings))
                token = data.get("nextPageToken")
                if not token:
                    break
        elif provider == "cloudflare":
            for page in range(1, 11):
                data = await self.request(provider, "GET", "/models/search", params={"task": "Text Generation", "hide_experimental": "true", "include_deprecated": "false", "page": page, "per_page": 100}, timeout=10)
                items = data.get("result", [])
                models.extend({"id": item.get("name"), "label": item.get("name")} for item in items if eligible(provider, item, self.settings))
                if len(items) < 100:
                    break
        else:
            data = await self.request(provider, "GET", "/models", timeout=10)
            cards = [item for item in data.get("data", []) if isinstance(item.get("id"), str) and MODEL_ID.fullmatch(item["id"]) and eligible(provider, item, self.settings)]
            if provider == "mistral":
                cards = collapse_aliases(cards)
            for item in cards:
                model = item.get("id", "")
                if not eligible(provider, item, self.settings):
                    continue
                if provider == "openrouter" and (not free_model(item) or "text" not in item.get("architecture", {}).get("output_modalities", [])):
                    continue
                if provider == "groq" and (not item.get("active", True) or any(word in model.lower() for word in ["whisper", "tts", "embedding"])):
                    continue
                self.model_parameters[provider, model] = item.get("supported_parameters") or []
                models.append({"id": model, "label": item.get("name", model)})
        blocked = await asyncio.to_thread(self.blocked_models, provider)
        result = distinct_models([item for item in models if isinstance(item.get("id"), str) and MODEL_ID.fullmatch(item["id"]) and item["id"] not in blocked])
        self.cache[provider] = (monotonic(), result)
        log_event("AI_MODEL", "models_loaded", provider=provider, count=len(result))
        return result

    async def generate(self, provider, model, prompt):
        try:
            return await self.generate_text(provider, model, prompt)
        except (KeyError, TypeError, AttributeError, IndexError, ValueError):
            raise ProviderError("provider_response", "Provider returned an invalid text response") from None

    async def generate_text(self, provider, model, prompt):
        if model not in {item["id"] for item in await self.models(provider)}:
            if model not in {item["id"] for item in await self.models(provider, refresh=True)}:
                raise ProviderError("model_unavailable", "The selected model is unavailable; refresh the model list")
        if provider == "ollama":
            data = await self.request(provider, "POST", "/api/generate", json={"model": model, "prompt": prompt, "stream": False, "options": {"num_predict": 1024}})
            result = data.get("response")
        elif provider == "gemini":
            data = await self.request(provider, "POST", f"/models/{quote(model, safe='')}:generateContent", json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"maxOutputTokens": 1024}})
            candidates = data.get("candidates", [])
            result = "".join(part.get("text", "") for part in candidates[0].get("content", {}).get("parts", [])) if candidates else None
        elif provider == "cloudflare":
            data = await self.request(provider, "POST", f"/run/{quote(model, safe='/@')}", json={"prompt": prompt, "max_tokens": 1024})
            result = data.get("result", {}).get("response")
        else:
            data = await self.request(provider, "POST", "/chat/completions", json={"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 1024, "stream": False})
            choices = data.get("choices", [])
            result = choices[0].get("message", {}).get("content") if choices else None
            if isinstance(result, list):
                result = "".join(part.get("text", "") for part in result if isinstance(part, dict))
        if not isinstance(result, str) or len(result) > 200000:
            raise ProviderError("provider_response", "Provider did not return a usable text response")
        return result

    async def stream_text(self, provider, model, prompt, max_tokens=4096, schema=None, timeout_seconds=None):
        if model not in {item["id"] for item in await self.models(provider)}:
            raise ProviderError("model_unavailable", "Selected model is unavailable; refresh and choose another model")
        base, headers = configuration(self.settings, provider)
        if provider == "ollama":
            path = "/api/generate"
            payload = {"model": model, "prompt": prompt, "stream": True, "options": {"num_predict": max_tokens, "temperature": 0.2}}
            if schema:
                payload["format"] = schema
        elif provider == "gemini":
            path = f"/models/{quote(model, safe='')}:streamGenerateContent?alt=sse"
            payload = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.2}}
            if schema:
                payload["generationConfig"]["responseMimeType"] = "application/json"
                payload["generationConfig"]["responseJsonSchema"] = gemini_schema(schema)
        elif provider == "cloudflare":
            path = f"/run/{quote(model, safe='/@')}"
            payload = {"prompt": prompt, "max_tokens": max_tokens, "stream": True}
            if schema and model in CLOUDFLARE_JSON_MODELS:
                payload = {"messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens, "stream": False,
                           "response_format": {"type": "json_schema", "json_schema": schema}}
        else:
            path = "/chat/completions"
            payload = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens, "stream": True}
            if schema and (provider in {"mistral", "groq"} or "response_format" in self.model_parameters.get((provider, model), [])):
                payload["response_format"] = {"type": "json_object"}
            if provider == "groq" and model.startswith(("qwen/", "deepseek-r1")):
                payload["reasoning_format"] = "hidden"
        for _ in range(3):
            received = False
            try:
                async for text in self.generation_response(provider, model, base, headers, path, payload, timeout_seconds=timeout_seconds):
                    received = True
                    yield text
                return
            except ProviderError as exc:
                if received:
                    raise
                if exc.code == "unsupported_format" and "response_format" in payload:
                    payload.pop("response_format")
                elif exc.code == "unsupported_format" and "responseMimeType" in payload.get("generationConfig", {}):
                    config = payload["generationConfig"]
                    if config.pop("responseJsonSchema", None) is None:
                        config.pop("responseMimeType")
                elif exc.code == "unsupported_stream" and payload.get("stream"):
                    payload["stream"] = False
                else:
                    raise
                log_event("AI_MODEL", "generation_compatibility_retry", provider=provider, error_code=exc.code)
        raise ProviderError("provider_http", "Selected model rejected compatible request formats; choose another model")

    async def generation_response(self, provider, model, base, headers, path, payload, timeout_seconds=None):
        total = 0
        started, status, error_code = perf_counter(), None, None
        try:
            async with self.client.stream("POST", base + path, headers=headers, json=payload, timeout=httpx.Timeout(timeout_seconds or self.settings.ai_timeout_seconds, connect=10)) as response:
                status = response.status_code
                if response.status_code >= 400:
                    body = await bounded_body(response, 20000, truncate=True)
                    error = generation_error(response, self.settings, body)
                    if error.code == "model_unavailable":
                        await asyncio.to_thread(self.block_model, provider, model)
                    raise error
                if payload.get("stream") is False:
                    body = await bounded_body(response, 200000)
                    try:
                        data = json.loads(body)
                        if data.get("error") or data.get("success") is False:
                            raise ProviderError("provider_response", "Provider returned an unsuccessful generation response")
                        if provider == "cloudflare":
                            text = data.get("result", {}).get("response")
                            if isinstance(text, dict):
                                text = json.dumps(text)
                            finished = None
                        else:
                            choice = data.get("choices", [])[0]
                            message = choice.get("message", {})
                            if message.get("refusal"):
                                raise ProviderError("provider_safety", "Provider safety filters blocked generation; review the requirements or choose another model")
                            text = message.get("content")
                            if isinstance(text, list):
                                text = "".join(part.get("text", "") for part in text if isinstance(part, dict))
                            finished = choice.get("finish_reason")
                        if finished == "length":
                            raise ProviderError("response_truncated", "Model output exceeded its limit; retry with a shorter description", True)
                        if finished == "content_filter":
                            raise ProviderError("provider_safety", "Provider safety filters blocked generation; review the requirements or choose another model")
                        if not isinstance(text, str) or not text.strip() or len(text) > 50000:
                            raise ValueError()
                    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
                        raise ProviderError("provider_response", "Provider did not return a usable job description") from None
                    yield text
                    return
                async for content in stream_events(response, ndjson=provider == "ollama"):
                    if content == "[DONE]":
                        break
                    try:
                        data = json.loads(content)
                        if data.get("error") or data.get("success") is False:
                            raise ProviderError("provider_response", "Provider interrupted generation", True)
                        if provider == "ollama":
                            text = data.get("response", "")
                            finished = data.get("done_reason")
                        elif provider == "gemini":
                            candidates = data.get("candidates", [])
                            candidate = candidates[0] if candidates else {}
                            text = "".join(part.get("text", "") for part in candidate.get("content", {}).get("parts", []) if not part.get("thought"))
                            finished = candidate.get("finishReason")
                        elif provider == "cloudflare":
                            text = data.get("response", data.get("result", {}).get("response", ""))
                            finished = None
                        else:
                            choices = data.get("choices", [])
                            choice = choices[0] if choices else {}
                            if choice.get("delta", {}).get("refusal"):
                                raise ProviderError("provider_safety", "Provider safety filters blocked generation; review the requirements or choose another model")
                            text = choice.get("delta", {}).get("content") or ""
                            if isinstance(text, list):
                                text = "".join(part.get("text", "") for part in text if isinstance(part, dict))
                            finished = choice.get("finish_reason")
                        if finished in {"length", "MAX_TOKENS"}:
                            raise ProviderError("response_truncated", "Model output exceeded its limit; retry with a shorter description", True)
                        if finished in {"content_filter", "SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT"} or provider == "gemini" and data.get("promptFeedback", {}).get("blockReason"):
                            raise ProviderError("provider_safety", "Provider safety filters blocked generation; review the requirements or choose another model")
                        if not isinstance(text, str):
                            raise ValueError()
                        total += len(text)
                        if total > 50000:
                            raise ProviderError("provider_response", "Model output exceeds the job description limit")
                        if text:
                            yield text
                    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
                        raise ProviderError("provider_response", "Provider returned an invalid stream") from None
                if total == 0:
                    raise ProviderError("provider_response", "Provider returned no job description; retry or choose another model", True)
        except httpx.TimeoutException:
            error_code = "timeout"
            raise ProviderError("timeout", "Provider response timed out", True) from None
        except httpx.RequestError:
            error_code = "connection"
            raise ProviderError("connection", "Provider connection was interrupted", True) from None
        except ProviderError as exc:
            error_code = exc.code
            raise
        finally:
            log_event("AI_MODEL", "provider_generation", provider=provider, http_status=status, error_code=error_code,
                      duration_ms=round((perf_counter() - started) * 1000))

async def get_providers(db: Session = Depends(get_db)):
    settings = get_settings()
    async with httpx.AsyncClient(timeout=httpx.Timeout(settings.ai_timeout_seconds, connect=10), follow_redirects=False) as client:
        yield Providers(client, settings, sessionmaker(bind=db.get_bind(), expire_on_commit=False))
