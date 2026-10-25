from fastapi import APIRouter, Depends, HTTPException
from app.shared.auth.dependencies import require_admin
from app.shared.ai.workflow import build_text_request_graph
from app.modules.jobs.generation.workflow import build_job_description_graph
from app.modules.analysis_reports.analysis.workflow import build_interview_analysis_graph
from app.modules.cv_workspace.workflow.service import STAGES as CV_STAGES
from app.modules.analysis_reports.batches.service import INTERVIEW_STEPS
from app.modules.jobs.feasibility.workflow import build_feasibility_graph

router = APIRouter(tags=["Workflow diagrams"], dependencies=[Depends(require_admin)])
REGISTRY = {
    "text_request": ("Text generation and retries", build_text_request_graph),
    "job_description": ("Job description generation and refinement", build_job_description_graph),
    "interview_analysis": ("Interview evidence analysis and retries", build_interview_analysis_graph),
    "cv_processing": ("CV extraction, matching and ranking", None),
    "interview_review": ("Interview analysis and assessment reports", None),
    "requirement_feasibility": ("Job requirement feasibility advisor", build_feasibility_graph),
}


def workflow_diagram(key):
    title, factory = REGISTRY[key]
    if factory is None:
        steps = CV_STAGES if key == "cv_processing" else INTERVIEW_STEPS
        labels = {"text": "Extract CV text", "analysis": "Summarize CV", "semantic": "Match job requirements",
            "scoring": "Score and rank CVs", "qa": "Analyze questions and answers", "claims": "Verify CV claims",
            "scores": "Score interview evidence", "quality": "Review interview quality", "assessment": "Save assessment and report"}
        nodes = [f'{step}["{labels[step]}"]' for step in steps]
        return {"id": key, "title": title, "mermaid": "flowchart LR\n    " + " --> ".join(nodes)}
    if factory is build_feasibility_graph:
        graph = factory(None, None, "live", [])
    elif factory is build_job_description_graph:
        graph = factory(None, None, None, None)
    elif factory is build_interview_analysis_graph:
        graph = factory(None)
    else:
        graph = factory(None, None, None)
    return {"id": key, "title": title, "mermaid": graph.get_graph().draw_mermaid()}


@router.get("")
def list_workflow_diagrams():
    try:
        return [workflow_diagram(key) for key in REGISTRY]
    except Exception:
        raise HTTPException(503, "Workflow diagrams could not be loaded") from None
