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
        if provider == "ollama":
            chunks = [{"response": "{", "done": False}, {"response": "}", "done": True}]
            body = "\n".join(json.dumps(item) for item in chunks)
        elif provider == "gemini":
            assert payload["generationConfig"]["responseMimeType"] == "application/json"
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
