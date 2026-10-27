import asyncio
from app.core.config import Settings
from app.integrations.ai import ProviderError
from app.shared.ai.workflow import build_text_request_graph
from test_ai import FakeProviders

def test_shared_state_and_retry_after_are_carried_through_graph():
    updates, delays = [], []
    async def report(message, **changes):
        updates.append(changes)
    async def sleep(delay):
        delays.append(delay)
    async def check():
        graph = build_text_request_graph(FakeProviders([ProviderError("rate_limit", "Rate limited", True, 5), "answer"]), report, Settings(ai_retry_base_seconds=0.1), sleep)
        result = await graph.ainvoke({"job_id": "test", "provider": "ollama", "model": "sample", "prompt": " sample prompt ", "attempts": 0, "max_attempts": 3})
        assert result["prepared_prompt"] == "sample prompt" and result["result"] == "answer"
        assert result["status"] == "succeeded" and result["attempts"] == 2
        assert delays == [5]
        assert [update.get("attempts") for update in updates if "attempts" in update] == [1, 2]
    asyncio.run(check())

def test_total_generation_deadline_fails_safely():
    class SlowProviders:
        async def generate(self, provider, model, prompt):
            await asyncio.sleep(1)
    async def report(message, **changes):
        return None
    async def check():
        settings = Settings().model_copy(update={"ai_timeout_seconds": 0.01})
        graph = build_text_request_graph(SlowProviders(), report, settings)
        result = await graph.ainvoke({"job_id": "test", "provider": "ollama", "model": "sample", "prompt": "prompt", "attempts": 0, "max_attempts": 1})
        assert result["status"] == "failed" and result["error_code"] == "timeout"
    asyncio.run(check())
