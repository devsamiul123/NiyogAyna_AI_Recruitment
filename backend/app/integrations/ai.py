import asyncio
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from time import monotonic, perf_counter
from urllib.parse import quote
import httpx
from app.core.config import get_settings
from app.core.logging import log_event

MODEL_ID = re.compile(r"^[a-zA-Z0-9@][a-zA-Z0-9_./:@+-]{0,199}$")
LABELS = {"ollama": "Ollama (local)", "gemini": "Gemini", "mistral": "Mistral", "groq": "Groq", "openrouter": "OpenRouter (free models)", "cloudflare": "Cloudflare Workers AI"}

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

class Providers:
    def __init__(self, client, settings=None):
        self.client, self.settings = client, settings or get_settings()
        self.cache = {}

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
            return cached[1]
        models = []
        if provider == "ollama":
            data = await self.request(provider, "GET", "/api/tags", timeout=10)
            models = [{"id": item.get("name"), "label": item.get("name")} for item in data.get("models", [])
                      if not item.get("remote_host") and not item.get("remote_model") and not item.get("name", "").endswith(("-cloud", ":cloud"))]
        elif provider == "gemini":
            token = ""
            for _ in range(10):
                data = await self.request(provider, "GET", "/models", params={"pageSize": 1000, "pageToken": token}, timeout=10)
                models.extend({"id": item.get("name", "").removeprefix("models/"), "label": item.get("displayName", item.get("name"))}
                              for item in data.get("models", []) if "generateContent" in item.get("supportedGenerationMethods", []))
                token = data.get("nextPageToken")
                if not token:
                    break
        elif provider == "cloudflare":
            for page in range(1, 11):
                data = await self.request(provider, "GET", "/models/search", params={"task": "Text Generation", "page": page, "per_page": 100}, timeout=10)
                items = data.get("result", [])
                models.extend({"id": item.get("name"), "label": item.get("name")} for item in items)
                if len(items) < 100:
                    break
        else:
            data = await self.request(provider, "GET", "/models", timeout=10)
            for item in data.get("data", []):
                model = item.get("id", "")
                if provider == "openrouter" and (not free_model(item) or "text" not in item.get("architecture", {}).get("output_modalities", ["text"])):
                    continue
                if provider == "mistral" and not item.get("capabilities", {}).get("completion_chat", True):
                    continue
                if provider == "groq" and (not item.get("active", True) or any(word in model.lower() for word in ["whisper", "tts", "embedding"])):
                    continue
                models.append({"id": model, "label": item.get("name", model)})
        result = sorted({item["id"]: item for item in models if isinstance(item.get("id"), str) and MODEL_ID.fullmatch(item["id"])}.values(), key=lambda item: item["id"])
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

async def get_providers():
    settings = get_settings()
    async with httpx.AsyncClient(timeout=httpx.Timeout(settings.ai_timeout_seconds, connect=10), follow_redirects=False) as client:
        yield Providers(client, settings)
