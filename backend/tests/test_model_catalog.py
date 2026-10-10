import asyncio
import json
import httpx
import pytest
from sqlalchemy.orm import sessionmaker
from app.core.config import Settings
from app.integrations.ai import ProviderError, Providers
from app.integrations.model_catalog import distinct_models, eligible


def settings(**values):
    return Settings(gemini_api_key="key", mistral_api_key="key", groq_api_key="key", openrouter_api_key="key", cloudflare_api_token="key", cloudflare_account_id="account", **values)


@pytest.mark.parametrize("provider", ["ollama", "gemini", "mistral", "groq", "openrouter", "cloudflare"])
def test_streaming_adapter_text_and_request_format(provider):
    seen = []
    def respond(request):
        seen.append(request)
        if request.method == "GET":
            data = {"models": [{"name": "sample", "supportedGenerationMethods": ["generateContent"]}],
                    "data": [{"id": "sample", "pricing": {"prompt": "0", "completion": "0"}, "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]}, "capabilities": {"completion_chat": True}}],
                    "result": [{"name": "sample", "task": {"name": "Text Generation"}}]}
            return httpx.Response(200, json=data)
        payload = json.loads(request.content)
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion"]})
        assert "format" not in payload and "response_format" not in payload
        assert "responseJsonSchema" not in payload.get("generationConfig", {})
        if provider == "ollama":
            chunks = [{"response": "{", "done": False}, {"response": "}", "done": True}]
            body = "\n".join(json.dumps(item) for item in chunks)
        elif provider == "gemini":
            assert "responseMimeType" not in payload["generationConfig"]
            assert payload["generationConfig"]["maxOutputTokens"] == 4096
            chunks = [{"candidates": [{"content": {"parts": [{"text": text}]}}]} for text in ["{", "}"]]
            body = "\n\n".join("data: " + json.dumps(item) for item in chunks)
        elif provider == "cloudflare":
            assert payload["stream"] is True
            body = 'data: {"response":"{"}\n\ndata: {"response":"}"}\n\ndata: [DONE]\n'
        else:
            assert payload["stream"] is True and payload["max_tokens"] == 4096
            chunks = [{"choices": [{"delta": {"content": text}}]} for text in ["{", "}"]]
            body = "\n\n".join("data: " + json.dumps(item) for item in chunks) + "\n\ndata: [DONE]\n"
        return httpx.Response(200, text=body)
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            adapter = Providers(client, settings())
            result = "".join([chunk async for chunk in adapter.stream_text(provider, "sample", "JSON job")])
            assert result == "{}"
    asyncio.run(check())


def test_model_capabilities_aliases_duplicate_labels_and_legacy_policy():
    assert not eligible("gemini", {"name": "gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]}, settings())
    assert eligible("gemini", {"name": "gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]}, settings(ai_include_legacy_gemini_models=True))
    for model in ["gemini-2.0-flash", "gemini-3-pro-preview", "gemini-2.5-flash-preview-09-25", "gemini-3.8-flash-tts", "gemini-2.5-flash-image"]:
        assert not eligible("gemini", {"name": model, "supportedGenerationMethods": ["generateContent"]}, settings())
    assert not eligible("mistral", {"id": "mistral-embed", "capabilities": {"completion_chat": True}}, settings())
    assert not eligible("mistral", {"id": "unknown"}, settings())
    assert not eligible("cloudflare", {"name": "@cf/../../danger"}, settings())
    assert not eligible("groq", {"id": "llama-guard-4"}, settings())
    assert not eligible("cloudflare", {"name": "unknown"}, settings())
    assert not eligible("cloudflare", {"name": "test", "task": {"name": "Text Embeddings"}}, settings())
    assert not eligible("openrouter", {"id": "caption", "architecture": {"input_modalities": ["image"], "output_modalities": ["text"]}}, settings())
    assert not eligible("groq", {"id": "retired", "expiration_date": "2020-01-01"}, settings())
    models = distinct_models([{"id": "a", "label": "Same"}, {"id": "b", "label": "Same"}, {"id": "a", "label": "Same"}])
    assert len(models) == 2 and models[0]["label"] != models[1]["label"]
    def respond(request):
        return httpx.Response(200, json={"data": [{"id": "canonical", "aliases": ["canonical-latest"], "capabilities": {"completion_chat": True}}, {"id": "canonical-latest", "capabilities": {"completion_chat": True}}, {"id": "ocr", "capabilities": {"completion_chat": False}}]})
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            assert [item["id"] for item in await Providers(client, settings()).models("mistral")] == ["canonical"]
    asyncio.run(check())


def test_ollama_capability_detection_excludes_unknown_and_embedding_models():
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"models": [{"name": name} for name in ["language", "vectors", "unknown"]]})
        name = json.loads(request.content)["model"]
        return httpx.Response(200, json={"capabilities": {"language": ["completion"], "vectors": ["embedding"], "unknown": []}[name]})
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            assert [item["id"] for item in await Providers(client, settings()).models("ollama")] == ["language"]
    asyncio.run(check())


def test_unusable_model_rejections_persist_across_provider_instances(db):
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "retired-model", "active": True}, {"id": "working-model", "active": True}]})
        return httpx.Response(404, json={"error": "private credentials and model not found"})
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            factory = sessionmaker(bind=db.bind)
            adapter = Providers(client, settings(), factory)
            with pytest.raises(ProviderError) as exc:
                async for chunk in adapter.stream_text("groq", "retired-model", "test"):
                    pass
            assert exc.value.code == "model_unavailable" and "private" not in str(exc.value)
            fresh = Providers(client, settings(), factory)
            assert [item["id"] for item in await fresh.models("groq", refresh=True)] == ["working-model"]
            changed = settings().model_copy(update={"groq_api_key": Settings(groq_api_key="another-key").groq_api_key})
            assert len(await Providers(client, changed, factory).models("groq")) == 2
    asyncio.run(check())


def test_stream_truncation_and_invalid_events_fail_safely():
    async def check():
        for content in ['data: {"choices":[{"delta":{},"finish_reason":"length"}]}', 'data: private-malformed-json']:
            def respond(request):
                if request.method == "GET":
                    return httpx.Response(200, json={"data": [{"id": "sample"}]})
                return httpx.Response(200, text=content)
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                with pytest.raises(ProviderError) as exc:
                    async for chunk in Providers(client, settings()).stream_text("groq", "sample", "test"):
                        pass
                assert "private" not in str(exc.value)
    asyncio.run(check())


def test_multiline_sse_and_stream_limits():
    from app.integrations.ai import stream_events
    async def check():
        response = httpx.Response(200, text=': heartbeat\ndata: {"choices":\ndata: [{"delta":{"content":"text"}}]}\n\ndata: [DONE]\n\n')
        result = [event async for event in stream_events(response)]
        assert json.loads(result[0])["choices"][0]["delta"]["content"] == "text" and result[1] == "[DONE]"
        oversized = httpx.Response(200, text='data: ' + 'x' * 100001)
        with pytest.raises(ProviderError):
            async for event in stream_events(oversized):
                pass
    asyncio.run(check())



def test_mistral_circular_aliases_keep_one_eligible_model_per_family():
    cards = [
        {"id": "mistral-small-latest", "aliases": ["mistral-small-2506"], "capabilities": {"completion_chat": True}},
        {"id": "mistral-small-2506", "aliases": ["mistral-small-latest", "small-alias"], "capabilities": {"completion_chat": True}},
        {"id": "small-alias", "aliases": ["mistral-small-latest"], "capabilities": {"completion_chat": True}},
        {"id": "standalone", "aliases": None, "capabilities": {"completion_chat": True}},
        {"id": "mistral-embed", "aliases": ["standalone"], "capabilities": {"completion_chat": False}},
        {"id": "archived-chat", "aliases": ["standalone"], "archived": True, "capabilities": {"completion_chat": True}},
    ]
    def respond(request):
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json={"data": cards})
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            models = await Providers(client, settings()).models("mistral")
            assert [model["id"] for model in models] == ["mistral-small-2506", "standalone"]
    asyncio.run(check())


@pytest.mark.parametrize("status,body,code,retryable", [
    (401, "private key", "provider_auth", False),
    (403, "private account", "provider_auth", False),
    (402, "private billing", "provider_billing", False),
    (429, "private quota", "rate_limit", True),
    (503, "private upstream", "provider_http", True),
    (400, "context_length_exceeded private prompt", "context_limit", False),
    (400, "json_validate_failed private output", "invalid_sections", True),
    (400, "model was decommissioned private identifier", "model_unavailable", False),
    (400, "bad parameter private data", "provider_http", False),
])
def test_generation_http_errors_are_specific_safe_and_do_not_hide_access_failures(status, body, code, retryable):
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "sample"}]})
        return httpx.Response(status, json={"error": {"message": body}}, headers={"Retry-After": "1"})
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            adapter = Providers(client, settings())
            with pytest.raises(ProviderError) as exc:
                async for text in adapter.stream_text("groq", "sample", "JSON job"):
                    pass
            assert exc.value.code == code and exc.value.retryable is retryable
            assert "private" not in str(exc.value)
            assert bool(adapter.blocked_models("groq")) is (code == "model_unavailable")
    asyncio.run(check())


def test_unsupported_json_parameter_falls_back_without_hiding_model():
    payloads = []
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "sample", "capabilities": {"completion_chat": True}}]})
        payloads.append(json.loads(request.content))
        if len(payloads) == 1:
            return httpx.Response(400, json={"error": "This model does not support response_format"})
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"{}"}}]}\n\ndata: [DONE]\n\n')
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            adapter = Providers(client, settings())
            assert "".join([text async for text in adapter.stream_text("mistral", "sample", "JSON job", schema={"type": "object"})]) == "{}"
            assert payloads[0]["response_format"] == {"type": "json_object"}
            assert "response_format" not in payloads[1]
            assert not adapter.blocked_models("mistral")
    asyncio.run(check())


@pytest.mark.parametrize("content", ["{}", [{"type": "text", "text": "{}"}]])
def test_unsupported_stream_uses_complete_response(content):
    payloads = []
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "sample"}]})
        payloads.append(json.loads(request.content))
        if len(payloads) == 1:
            return httpx.Response(400, json={"error": "Streaming is not supported for this model"})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}]})
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            adapter = Providers(client, settings())
            assert "".join([text async for text in adapter.stream_text("groq", "sample", "JSON job")]) == "{}"
            assert [payload["stream"] for payload in payloads] == [True, False]
            assert not adapter.blocked_models("groq")
    asyncio.run(check())


def test_cloudflare_json_schema_uses_nonstreaming_and_accepts_object_response():
    model = "@cf/meta/llama-3.1-8b-instruct"
    schema = {"type": "object", "properties": {"company_overview": {"type": "string"}}}
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"result": [{"name": model, "task": {"name": "Text Generation"}}]})
        payload = json.loads(request.content)
        assert payload["stream"] is False
        assert payload["response_format"] == {"type": "json_schema", "json_schema": schema}
        return httpx.Response(200, json={"success": True, "result": {"response": {"company_overview": "Company builds software."}}})
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            raw = "".join([text async for text in Providers(client, settings()).stream_text("cloudflare", model, "JSON job", schema=schema)])
            assert json.loads(raw) == {"company_overview": "Company builds software."}
    asyncio.run(check())


def test_gemini_native_schema_compatibility_retry_retains_json_mode():
    schema = {"type": "object", "properties": {"location": {"type": "string", "const": "Dhaka", "maxLength": 500}}, "required": ["location"]}
    payloads = []
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"models": [{"name": "sample", "supportedGenerationMethods": ["generateContent"]}]})
        payloads.append(json.loads(request.content))
        if len(payloads) == 1:
            return httpx.Response(400, json={"error": "responseJsonSchema is not supported by this model"})
        return httpx.Response(200, text='data: {"candidates":[{"content":{"parts":[{"text":"{}"}]}}]}\n\n')
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            adapter = Providers(client, settings())
            assert "".join([text async for text in adapter.stream_text("gemini", "sample", "JSON job", schema=schema)]) == "{}"
            assert payloads[0]["generationConfig"]["responseJsonSchema"]["properties"]["location"] == {"type": "string", "enum": ["Dhaka"]}
            assert "responseJsonSchema" not in payloads[1]["generationConfig"]
            assert payloads[1]["generationConfig"]["responseMimeType"] == "application/json"
            assert not adapter.blocked_models("gemini")
    asyncio.run(check())


@pytest.mark.parametrize("parameters,uses_json", [([], False), (["response_format"], True)])
def test_openrouter_json_format_follows_catalog_capabilities(parameters, uses_json):
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "sample:free", "supported_parameters": parameters,
                "pricing": {"prompt": "0", "completion": "0"}, "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]}}]})
        payload = json.loads(request.content)
        assert ("response_format" in payload) is uses_json
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"{}"}}]}\n\ndata: [DONE]\n\n')
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            assert "".join([text async for text in Providers(client, settings()).stream_text("openrouter", "sample:free", "JSON job", schema={"type": "object"})]) == "{}"
    asyncio.run(check())


@pytest.mark.parametrize("model,hides_reasoning", [("qwen/qwen3.8-27b", True), ("openai/gpt-oss-20b", False)])
def test_groq_json_mode_keeps_reasoning_separate_without_unsupported_gpt_oss_parameter(model, hides_reasoning):
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": model}]})
        payload = json.loads(request.content)
        assert payload["response_format"] == {"type": "json_object"}
        assert (payload.get("reasoning_format") == "hidden") is hides_reasoning
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"{}","reasoning":"private reasoning"}}]}\n\ndata: [DONE]\n\n')
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            assert "".join([text async for text in Providers(client, settings()).stream_text("groq", model, "JSON job", schema={"type": "object"})]) == "{}"
    asyncio.run(check())


def test_complete_response_limits_and_safety_failures():
    model = "@cf/meta/llama-3.1-8b-instruct"
    async def check():
        for body, code in [({"result": {"response": "x" * 200001}}, "provider_response"), ({"result": {"response": "x" * 50001}}, "provider_response")]:
            def respond(request):
                if request.method == "GET":
                    return httpx.Response(200, json={"result": [{"name": model, "task": {"name": "Text Generation"}}]})
                return httpx.Response(200, json=body)
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                with pytest.raises(ProviderError) as exc:
                    async for text in Providers(client, settings()).stream_text("cloudflare", model, "JSON job", schema={"type": "object"}):
                        pass
                assert exc.value.code == code
        def blocked(request):
            if request.method == "GET":
                return httpx.Response(200, json={"models": [{"name": "sample", "supportedGenerationMethods": ["generateContent"]}]})
            return httpx.Response(200, text='data: {"promptFeedback":{"blockReason":"SAFETY"}}\n\n')
        async with httpx.AsyncClient(transport=httpx.MockTransport(blocked)) as client:
            with pytest.raises(ProviderError) as exc:
                async for text in Providers(client, settings()).stream_text("gemini", "sample", "JSON job"):
                    pass
            assert exc.value.code == "provider_safety" and not exc.value.retryable
    asyncio.run(check())


def test_stream_generation_logs_only_safe_metadata(monkeypatch):
    records = []
    monkeypatch.setattr("app.integrations.ai.log_event", lambda tag, event, **values: records.append({"event": event, **values}))
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "sample"}]})
        return httpx.Response(429, json={"error": "private-key private-prompt private-output"})
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with pytest.raises(ProviderError):
                async for text in Providers(client, settings()).stream_text("groq", "sample", "private-prompt"):
                    pass
    asyncio.run(check())
    assert "private" not in json.dumps(records)
    generation = [record for record in records if record["event"] == "provider_generation"]
    assert generation[0]["http_status"] == 429 and generation[0]["error_code"] == "rate_limit"


@pytest.mark.parametrize("body,code", [('data: [DONE]\n\n', "provider_response"),
    ('data: {"choices":[{"delta":{"refusal":"private refusal"}}]}\n\n', "provider_safety")])
def test_empty_stream_and_refusal_have_specific_safe_failures(body, code):
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "sample"}]})
        return httpx.Response(200, text=body)
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with pytest.raises(ProviderError) as exc:
                async for text in Providers(client, settings()).stream_text("groq", "sample", "JSON job"):
                    pass
            assert exc.value.code == code and "private" not in str(exc.value)
    asyncio.run(check())


@pytest.mark.parametrize("limit", [None, 45, 600])
def test_cv_timeout_is_forwarded_to_the_actual_http_stream(limit):
    def respond(request):
        assert request.extensions["timeout"]["read"] == (limit or 120)
        return httpx.Response(200, text='{"response":"{}","done":true}\n')
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            adapter = Providers(client, settings())
            async def models(provider):
                return [{"id": "sample"}]
            adapter.models = models
            output = "".join([part async for part in adapter.stream_text("ollama", "sample", "test", timeout_seconds=limit)])
            assert output == "{}"
    asyncio.run(check())
