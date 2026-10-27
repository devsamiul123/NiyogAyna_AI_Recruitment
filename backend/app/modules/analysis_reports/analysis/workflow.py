from typing import TypedDict
from langgraph.graph import END, START, StateGraph
from app.integrations.ai import ProviderError


class AnalysisState(TypedDict, total=False):
    attempt: int
    output: str
    result: dict
    error: str | None
    retryable: bool
    max_attempts: int
    retry_after: float


def build_interview_analysis_graph(context):
    async def prepare(state):
        await context.progress("prepare", 10)
        return {"error": None}

    async def analyze(state):
        attempt = state.get("attempt", 0) + 1
        await context.progress("analyze", 35, attempt)
        try:
            return {"attempt": attempt, "output": await context.generate(), "error": None, "retry_after": 0}
        except ProviderError as exc:
            return {"attempt": attempt, "error": exc.code, "retryable": exc.retryable, "retry_after": exc.retry_after}
        except TimeoutError:
            return {"attempt": attempt, "error": "timeout", "retryable": True, "retry_after": 0}

    async def validate(state):
        await context.progress("validate", 80)
        try:
            return {"result": context.validate(state["output"]), "error": None}
        except ValueError:
            return {"error": "invalid_evidence", "retryable": True}

    async def retry(state):
        await context.retry(state["attempt"], state.get("retry_after", 0))
        return {}

    async def save(state):
        await context.save(state["result"])
        return {}

    async def fail(state):
        await context.fail(state["error"])
        return {}

    def route(state):
        if not state.get("error"):
            return "validate"
        return "retry" if state.get("retryable") and state["attempt"] < state["max_attempts"] else "fail"

    builder = StateGraph(AnalysisState)
    for name, node in [("prepare", prepare), ("analyze", analyze), ("validate", validate), ("retry", retry), ("save", save), ("fail", fail)]:
        builder.add_node(name, node)
    builder.add_edge(START, "prepare")
    builder.add_edge("prepare", "analyze")
    builder.add_conditional_edges("analyze", route, ["validate", "retry", "fail"])
    builder.add_conditional_edges("validate", lambda state: "save" if not state.get("error") else route(state), ["save", "retry", "fail"])
    builder.add_edge("retry", "analyze")
    builder.add_edge("save", END)
    builder.add_edge("fail", END)
    return builder.compile()
