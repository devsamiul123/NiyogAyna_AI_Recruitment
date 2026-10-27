import asyncio
import random
from datetime import datetime, timedelta, timezone
from langgraph.graph import END, START, StateGraph
from app.integrations.ai import ProviderError
from app.shared.ai.state import AIState

def build_text_request_graph(providers, report, settings, sleep=asyncio.sleep):
    async def prepare(state: AIState):
        changes = {"status": "running", "stage": "prepare", "progress": 10}
        await report("Preparing the request", **changes)
        return {**changes, "prepared_prompt": state["prompt"].strip()}

    async def generate(state: AIState):
        attempt = state["attempts"] + 1
        changes = {"status": "running", "stage": "generate", "progress": 35, "attempts": attempt,
                   "error_code": None, "error_message": None}
        await report("Waiting for the model response", **changes, next_retry_at=None)
        try:
            async with asyncio.timeout(state.get("timeout_seconds", settings.ai_timeout_seconds)):
                if hasattr(providers, "stream_text"):
                    result = "".join([part async for part in providers.stream_text(state["provider"], state["model"],
                        state["prepared_prompt"], max_tokens=1024, timeout_seconds=state.get("timeout_seconds", settings.ai_timeout_seconds))])
                else:
                    result = await providers.generate(state["provider"], state["model"], state["prepared_prompt"])
            return {**changes, "result": result, "retryable": False}
        except TimeoutError:
            return {**changes, "result": None, "error_code": "timeout", "error_message": "Provider response timed out", "retryable": True, "retry_after": 0}
        except ProviderError as exc:
            return {**changes, "result": None, "error_code": exc.code, "error_message": exc.message,
                    "retryable": exc.retryable, "retry_after": exc.retry_after}

    def after_generate(state: AIState):
        if not state.get("error_code"):
            return "validate"
        return "retry" if state["retryable"] and state["attempts"] < state["max_attempts"] else "fail"

    async def validate(state: AIState):
        await report("Validating the response", stage="validate", progress=85)
        result = (state.get("result") or "").strip()
        if not result:
            return {"stage": "validate", "progress": 85, "result": None, "error_code": "empty_response", "error_message": "Provider returned an empty response", "retryable": True, "retry_after": 0}
        return {"stage": "validate", "progress": 85, "result": result, "error_code": None, "error_message": None}

    async def retry(state: AIState):
        delay = min(settings.ai_retry_max_seconds, settings.ai_retry_base_seconds * 2 ** (state["attempts"] - 1) + random.uniform(0, settings.ai_retry_base_seconds))
        delay = max(delay, state.get("retry_after", 0))
        changes = {"status": "retry_wait", "stage": "retry", "progress": 35}
        await report("Temporary provider failure; retry scheduled", **changes, error_code=state["error_code"],
                     error_message=state["error_message"], next_retry_at=datetime.now(timezone.utc) + timedelta(seconds=delay))
        await sleep(delay)
        return changes

    async def complete(state: AIState):
        changes = {"status": "succeeded", "stage": "complete", "progress": 100, "error_code": None, "error_message": None}
        await report("Response ready", **changes, result=state["result"], next_retry_at=None)
        return changes

    async def fail(state: AIState):
        changes = {"status": "failed", "stage": "failed", "progress": state.get("progress", 35)}
        await report("AI request failed", **changes, error_code=state["error_code"], error_message=state["error_message"], next_retry_at=None)
        return changes

    builder = StateGraph(AIState)
    for name, node in [("prepare", prepare), ("generate", generate), ("validate", validate), ("retry", retry), ("complete", complete), ("fail", fail)]:
        builder.add_node(name, node)
    builder.add_edge(START, "prepare")
    builder.add_edge("prepare", "generate")
    builder.add_conditional_edges("generate", after_generate, ["validate", "retry", "fail"])
    builder.add_conditional_edges("validate", lambda state: "complete" if not state.get("error_code") else "retry" if state["attempts"] < state["max_attempts"] else "fail", ["complete", "retry", "fail"])
    builder.add_edge("retry", "generate")
    builder.add_edge("complete", END)
    builder.add_edge("fail", END)
    return builder.compile()
