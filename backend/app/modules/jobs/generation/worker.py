from app.modules.jobs.generation.service import GenerationContext
from app.modules.jobs.models import Job
from app.modules.jobs.generation.workflow import build_job_description_graph


def generation_input(db, request):
    target = db.get(Job, request.target_job_id) if request.target_job_id else None
    return {"title": request.input_title or (target.title if target else "")}


def generation_graph(sessions, providers, report, state, settings, sleep):
    context = GenerationContext(sessions, state["target_job_id"], state["owner_id"], state["job_id"])
    return build_job_description_graph(providers, report, context, settings, sleep)
