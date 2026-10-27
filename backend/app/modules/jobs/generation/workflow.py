import asyncio
import random
from datetime import datetime, timedelta, timezone
from time import monotonic
from langgraph.graph import END, START, StateGraph
from app.integrations.ai import ProviderError
from app.core.logging import log_event
from app.modules.jobs.generation.service import EvidenceError
from app.modules.jobs.generation.document_output import DocumentOutputError, compose_document_prompt, compose_information_prompt, parse_document, parse_information
from app.shared.ai.state import AIState


class JobDescriptionState(AIState, total=False):
    title: str
    sources: list[dict]
    document: dict
    feedback: str | None
    revision_prompt: str | None


def build_job_description_graph(providers, report, context, settings, sleep=asyncio.sleep):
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
        await report("Preparing the complete JD prompt", stage="compose", progress=30)
        return {"prepared_prompt": compose_document_prompt(state["title"], state["prompt"], state["sources"], state.get("revision_prompt"))}

    async def generate(state):
        attempt = state["attempts"] + 1
        await report("Writing the complete job description", status="running", stage="generate", progress=35, attempts=attempt,
                     output_chars=0, error_code=None, error_message=None, next_retry_at=None)
        prompt = compose_document_prompt(state["title"], state["prompt"], state["sources"], state.get("revision_prompt"), state.get("feedback")) if state.get("feedback") else state["prepared_prompt"]
        try:
            async with asyncio.timeout(state.get("timeout_seconds", settings.ai_timeout_seconds)):
                if hasattr(providers, "stream_text"):
                    output, last_report = [], monotonic()
                    count = 0
                    async for delta in providers.stream_text(state["provider"], state["model"], prompt, timeout_seconds=state.get("timeout_seconds", settings.ai_timeout_seconds)):
                        output.append(delta)
                        count += len(delta)
                        if monotonic() - last_report >= 0.75:
                            await report("Receiving the job description", stage="generate", output_chars=count)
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
        await report("Preparing the completed job description", stage="validate", progress=82)
        try:
            document = parse_document(state["result"], state["title"])
            return {"document": document, "error_code": None, "feedback": None}
        except DocumentOutputError as exc:
            return {"error_code": "invalid_document", "error_message": str(exc),
                    "retryable": True, "retry_after": 0, "feedback": str(exc)}

    async def recommend(state):
        await report("Reviewing missing or recommended information separately", stage="recommend", progress=85)
        prompt = compose_information_prompt(state["title"], state["document"]["description"], state["prompt"],
                                            state["sources"], state.get("revision_prompt"))
        document = dict(state["document"])
        try:
            async with asyncio.timeout(state.get("timeout_seconds", settings.ai_timeout_seconds)):
                if hasattr(providers, "stream_text"):
                    parts = []
                    async for delta in providers.stream_text(state["provider"], state["model"], prompt, max_tokens=768, timeout_seconds=state.get("timeout_seconds", settings.ai_timeout_seconds)):
                        parts.append(delta)
                    raw = "".join(parts)
                else:
                    raw = await providers.generate(state["provider"], state["model"], prompt)
            document["missing_information"] = parse_information(raw)
            document["information_status"] = "generated"
            await report("Short missing-information suggestions prepared", stage="recommend", progress=90)
        except Exception as exc:
            log_event("WORKFLOW", "job_information_unavailable", job_id=state["job_id"], error_type=type(exc).__name__)
            document["missing_information"] = [{"kind": "recommended", "message": "Review unconfirmed details before publication."}]
            document["information_status"] = "unavailable"
            await report("Suggestions unavailable; keeping the completed JD", stage="recommend", progress=90)
        return {"document": document}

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
        await report("Saving the complete JD and version history", stage="save", progress=95)
        try:
            await asyncio.to_thread(context.save, state["document"], state["sources"], state["provider"], state["model"], state["job_id"])
            return {"status": "succeeded", "progress": 100}
        except EvidenceError as exc:
            await report("The JD could not be saved", status="failed", stage="failed", error_code="save_conflict", error_message=str(exc))
            return {"status": "failed"}

    async def fail(state):
        await report("Job generation failed", status="failed", stage="failed", error_code=state["error_code"],
                     error_message=state["error_message"], next_retry_at=None)
        return {"status": "failed"}

    builder = StateGraph(JobDescriptionState)
    for name, node in [("prepare", prepare), ("retrieve", retrieve), ("compose", compose), ("generate", generate), ("validate", validate), ("recommend", recommend), ("retry", retry), ("complete", complete), ("fail", fail)]:
        builder.add_node(name, node)
    builder.add_edge(START, "prepare")
    builder.add_edge("prepare", "retrieve")
    builder.add_conditional_edges("retrieve", lambda state: "fail" if state.get("error_code") else "compose", ["compose", "fail"])
    builder.add_edge("compose", "generate")
    builder.add_conditional_edges("generate", after_generate, ["validate", "retry", "fail"])
    builder.add_conditional_edges("validate", lambda state: "recommend" if not state.get("error_code") else "retry" if state["attempts"] < state["max_attempts"] else "fail", ["recommend", "retry", "fail"])
    builder.add_edge("recommend", "complete")
    builder.add_edge("retry", "generate")
    builder.add_edge("complete", END)
    builder.add_edge("fail", END)
    return builder.compile()
