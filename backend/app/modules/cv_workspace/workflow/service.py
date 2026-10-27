from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import defer
from app.shared.processing.schemas import ProcessingLimits
from app.shared.applications.models import ApplicationCV
from app.modules.cv_workspace.collection.models import CVExtractionBatch, CVExtractionItem
from app.modules.cv_workspace.collection.service import cancel_batch, queue_extraction
from app.modules.analysis_reports.analysis.service import fingerprint
from app.modules.cv_workspace.screening.models import ScoringBatch, ScoringItem, SemanticMatch, SemanticSearch
from app.modules.cv_workspace.screening.service import cancel_scoring, current_matches, latest_search, match_read, queue_scoring, queue_search

STAGES = ("text", "analysis", "semantic", "scoring")
ACTIVE = {"queued", "running"}


def job_source(job):
    return fingerprint({"version": job.current_version, "approved": job.approved_version, "title": job.title,
        "description": job.description, "requirements": job.requirements, "details": job.jd_details, "weights": job.score_weights})


def active_children(db, job_id):
    return any(db.scalar(select(model.id).where(model.job_id == job_id, model.status.in_(ACTIVE)).limit(1))
        for model in (CVExtractionBatch, SemanticSearch, ScoringBatch))


def workflow_read(run):
    steps = {key: {field: value for field, value in step.items() if field in {"status", "total", "completed", "passed", "failed"}}
        for key, step in (run.steps or {}).items()}
    return {"id": run.id, "job_id": run.job_id, "status": run.status, "stage": run.stage,
        "total": len(run.sources), "steps": steps, "created_at": run.created_at,
        "completed_at": run.completed_at, "error_message": run.error_message}


def cancel_children(db, run):
    for stage, step in (run.steps or {}).items():
        for identifier in step.get("batches", []):
            model = CVExtractionBatch if stage in {"text", "analysis"} else SemanticSearch if stage == "semantic" else ScoringBatch
            child = db.scalar(select(model).where(model.id == UUID(identifier)).with_for_update())
            if not child or child.status not in ACTIVE:
                continue
            if stage in {"text", "analysis"}:
                cancel_batch(db, child, commit=False)
            elif stage == "scoring":
                cancel_scoring(db, child, commit=False)
            else:
                child.status, child.stage, child.completed_at = "cancelled", "cancelled", datetime.now(timezone.utc)
                for item in db.scalars(select(SemanticMatch).where(SemanticMatch.search_id == child.id,
                    SemanticMatch.status.in_(ACTIVE)).with_for_update()):
                    item.status = "cancelled"


def advance_workflow(db, run, job):
    if job_source(job) != run.source_hash or job.owner_id != run.owner_id:
        cancel_children(db, run)
        run.status, run.error_message = "failed", "Job content, approval, weights or ownership changed; start a new run"
        run.completed_at = datetime.now(timezone.utc)
        return
    stages = {key: dict(value) for key, value in (run.steps or {}).items()}
    stage = run.stage
    position = STAGES.index(stage)
    inputs = list(run.sources) if position == 0 else stages[STAGES[position - 1]].get("passed_ids", [])
    step = dict(stages.get(stage, {"attempted": [], "batches": []}))
    cvs = {str(cv.id): cv for cv in db.scalars(select(ApplicationCV).options(defer(ApplicationCV.sections), defer(ApplicationCV.profile)).where(ApplicationCV.job_id == job.id,
        ApplicationCV.id.in_([UUID(value) for value in inputs])))}
    valid = {key: cv for key, cv in cvs.items() if cv.content_hash == run.sources[key]}
    matches = current_matches(db, job) if stage in {"semantic", "scoring"} else {}
    scored = set(db.scalars(select(ScoringItem.cv_id).join(ScoringBatch).join(ApplicationCV)
        .where(ScoringBatch.job_id == job.id, ScoringBatch.job_version == job.current_version,
            ScoringItem.status == "ready", ScoringItem.cv_revision == ApplicationCV.screening_revision))) if stage == "scoring" else set()
    ready, passed, pending = [], [], []
    attempted = set(step.get("attempted", []))
    for identifier, cv in valid.items():
        if stage in {"text", "analysis"}:
            done = getattr(cv, "text_status" if stage == "text" else "analysis_status") == "ready"
            eligible = done
        else:
            match = matches.get(cv.id)
            current = match and match[0].status == "ready" and match[0].cv_revision == cv.screening_revision
            eligible = bool(current and match_read(match[0], cv, match[2], job)["eligible"])
            done = bool(current) if stage == "semantic" else eligible and cv.id in scored
        if done:
            ready.append(identifier)
            if eligible:
                passed.append(identifier)
        elif identifier not in attempted:
            pending.append(identifier)
    item_model = CVExtractionItem if stage in {"text", "analysis"} else SemanticMatch if stage == "semantic" else ScoringItem
    foreign_key = item_model.search_id if stage == "semantic" else item_model.batch_id
    children_active = bool(db.scalar(select(item_model.id).where(foreign_key.in_([UUID(value) for value in step.get("batches", [])]),
        item_model.status.in_(ACTIVE)).limit(1)))
    step.update(total=len(inputs), completed=len(ready), passed=len(passed), passed_ids=passed, status="running")
    stages[stage] = step
    run.status = "running"
    if children_active:
        run.steps = stages
        return
    if pending:
        limits = ProcessingLimits(**{key: run.settings[key] for key in ("timeout_seconds", "max_attempts")})
        candidates = pending[:100]
        retry = False
        if stage in {"text", "analysis"}:
            field = "text_status" if stage == "text" else "analysis_status"
            retry = getattr(valid[candidates[0]], field) == "failed"
            candidates = [key for key in pending if (getattr(valid[key], field) == "failed") == retry][:100]
            child = queue_extraction(db, job, run.settings["provider"], run.settings["model"],
                [UUID(key) for key in candidates], retry, stage, commit=False, limits=limits, workflow_id=run.id)
        elif stage == "semantic":
            previous = matches.get(valid[candidates[0]].id)
            retry = bool(previous and previous[0].status == "failed" and previous[0].cv_revision == valid[candidates[0]].screening_revision)
            candidates = [key for key in pending if bool((previous := matches.get(valid[key].id)) and previous[0].status == "failed"
                and previous[0].cv_revision == valid[key].screening_revision) == retry][:100]
            child = queue_search(db, job, SimpleNamespace(cv_ids=[UUID(key) for key in candidates], retry_failed=retry),
                commit=False, workflow_id=run.id)
        else:
            search = latest_search(db, job.id)
            child = queue_scoring(db, job, SimpleNamespace(search_id=search.id, cv_ids=[UUID(key) for key in candidates],
                provider=run.settings["provider"], model=run.settings["model"]), commit=False, limits=limits, workflow_id=run.id)
        step["attempted"] = [*step.get("attempted", []), *candidates]
        step["batches"] = [*step.get("batches", []), str(child["id"])]
        run.steps = {**stages, stage: step}
        return
    step.update(status="completed", completed=len(inputs), failed=len(inputs) - len(ready))
    run.steps = {**stages, stage: step}
    if position + 1 < len(STAGES):
        run.stage = STAGES[position + 1]
    else:
        run.status = "completed_with_errors" if any(row.get("failed") for row in run.steps.values()) else "completed"
        run.completed_at = datetime.now(timezone.utc)
