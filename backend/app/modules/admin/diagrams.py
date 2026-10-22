from fastapi import APIRouter, Depends, HTTPException
from app.modules.auth.dependencies import require_admin
from app.modules.ai.workflow import build_graph
from app.modules.jobs.workflow import build_job_graph
from app.modules.post_interview.workflow import build_analysis_graph

router = APIRouter(prefix="/api/v1/admin/diagrams", tags=["Workflow diagrams"], dependencies=[Depends(require_admin)])
REGISTRY = {
    "ai_request": ("AI request", build_graph),
    "job_description": ("Job description generation", build_job_graph),
    "job_revision": ("Job description revision", build_job_graph),
    "interview_analysis": ("Post-interview analysis", build_analysis_graph),
}


def workflow_diagram(key):
    title, factory = REGISTRY[key]
    if factory is build_job_graph:
        graph = factory(None, None, None, None)
    elif factory is build_analysis_graph:
        graph = factory(None)
    else:
        graph = factory(None, None, None)
    return {"id": key, "title": title, "mermaid": graph.get_graph().draw_mermaid()}


@router.get("")
def diagrams():
    try:
        return [workflow_diagram(key) for key in REGISTRY]
    except Exception:
        raise HTTPException(503, "Workflow diagrams could not be loaded") from None
