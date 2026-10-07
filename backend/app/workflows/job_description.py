import asyncio
import random
from datetime import datetime, timedelta, timezone
from time import monotonic
from typing import TypedDict
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from app.integrations.ai import ProviderError
from app.modules.jobs.generation import EvidenceError, compose_prompt, generation_schema, validate_sections
from app.workflows.state import AIState


class JobDescriptionState(AIState, total=False):
    title: str
    sources: list[dict]
    sections: dict
    repair_fields: list[str]


def build_job_graph(providers, report, context, settings, sleep=asyncio.sleep):
    async def prepare(state):
        await report("Checking job requirements", status="running", stage="prepare", progress=10)
        return {"prepared_prompt": state["prompt"].strip()}

    async def retrieve(state):
        await report("Retrieving company evidence", stage="retrieve", progress=20)
        try:
            sources = await asyncio.to_thread(context.retrieve)
            await report("Company evidence retrieved", stage="retrieve", progress=25)
            return {"sources": sources, "error_code": None}
        except EvidenceError as exc:
            return {"error_code": "no_evidence", "error_message": str(exc)}

    async def compose(state):
        await report("Preparing the structured job prompt", stage="compose", progress=30)
        return {"prepared_prompt": compose_prompt(state["title"], state["prompt"], state["sources"])}

    async def generate(state):
        attempt = state["attempts"] + 1
        await report("Generating job sections", status="running", stage="generate", progress=35, attempts=attempt,
                     output_chars=0, error_code=None, error_message=None, next_retry_at=None)
        prompt = compose_prompt(state["title"], state["prompt"], state["sources"], state["repair_fields"]) if state.get("repair_fields") else state["prepared_prompt"]
        try:
            async with asyncio.timeout(settings.ai_timeout_seconds):
                if hasattr(providers, "stream_text"):
                    output, last_report = [], monotonic()
                    count = 0
                    async for delta in providers.stream_text(state["provider"], state["model"], prompt, schema=generation_schema(state["prompt"], state["sources"], state["title"])):
                        output.append(delta)
                        count += len(delta)
                        if monotonic() - last_report >= 0.75:
                            await report("Receiving job sections", stage="generate", output_chars=count)
                            last_report = monotonic()
                    result = "".join(output)
                    await report("Model output received", stage="generate", progress=80, output_chars=count)
                else:
                    result = await providers.generate(state["provider"], state["model"], prompt)
            return {"attempts": attempt, "result": result, "error_code": None, "retryable": False}
        except TimeoutError:
            return {"attempts": attempt, "error_code": "timeout", "error_message": "Job generation timed out", "retryable": True, "retry_after": 0}
        except ProviderError as exc:
            return {"attempts": attempt, "error_code": exc.code, "error_message": exc.message, "retryable": exc.retryable, "retry_after": exc.retry_after}

    async def validate(state):
        await report("Validating sections and company references", stage="validate", progress=85)
        try:
            sections = validate_sections(state["result"], state["sources"], state["prompt"], state["title"])
            return {"sections": sections, "error_code": None, "repair_fields": []}
        except ValidationError as exc:
            fields = list(dict.fromkeys(".".join(map(str, error["loc"])) or "JSON object" for error in exc.errors()))[:10]
        except EvidenceError as exc:
            fields = [str(exc)]
        return {"error_code": "invalid_sections", "error_message": "Model output could not be validated against the required structure or provided evidence; retry or choose another model",
                "retryable": True, "retry_after": 0, "repair_fields": fields}

    def after_generate(state):
        if not state.get("error_code"):
            return "validate"
        return "retry" if state.get("retryable") and state["attempts"] < state["max_attempts"] else "fail"

    async def retry(state):
        delay = min(settings.ai_retry_max_seconds, settings.ai_retry_base_seconds * 2 ** (state["attempts"] - 1) + random.uniform(0, settings.ai_retry_base_seconds))
        delay = max(delay, state.get("retry_after", 0))
        await report("Retrying job generation", status="retry_wait", stage="retry", progress=35,
                     error_code=state["error_code"], error_message=state["error_message"],
                     next_retry_at=datetime.now(timezone.utc) + timedelta(seconds=delay))
        await sleep(delay)
        return {"result": None}

    async def complete(state):
        await report("Saving validated job draft", stage="save", progress=95)
        try:
            await asyncio.to_thread(context.save, state["sections"], state["sources"], state["provider"], state["model"], state["job_id"])
            return {"status": "succeeded", "progress": 100}
        except EvidenceError as exc:
            await report("Company evidence changed", status="failed", stage="failed", error_code="evidence_changed", error_message=str(exc))
            return {"status": "failed"}

    async def fail(state):
        await report("Job generation failed", status="failed", stage="failed", error_code=state["error_code"],
                     error_message=state["error_message"], next_retry_at=None)
        return {"status": "failed"}

    builder = StateGraph(JobDescriptionState)
    for name, node in [("prepare", prepare), ("retrieve", retrieve), ("compose", compose), ("generate", generate), ("validate", validate), ("retry", retry), ("complete", complete), ("fail", fail)]:
        builder.add_node(name, node)
    builder.add_edge(START, "prepare")
    builder.add_edge("prepare", "retrieve")
    builder.add_conditional_edges("retrieve", lambda state: "fail" if state.get("error_code") else "compose")
    builder.add_edge("compose", "generate")
    builder.add_conditional_edges("generate", after_generate)
    builder.add_conditional_edges("validate", lambda state: "complete" if not state.get("error_code") else "retry" if state["attempts"] < state["max_attempts"] else "fail")
    builder.add_edge("retry", "generate")
    builder.add_edge("complete", END)
    builder.add_edge("fail", END)
    return builder.compile()
