from sqlalchemy import select

from app.modules.jobs.service import history
from app.modules.jobs.publishing.models import JobPosting
from app.modules.jobs.workspace.models import JobWorkspaceEvent

WEIGHT_KEYS = ("technical_skills", "relevant_experience", "qualifications")


def record_action(db, job, kind, summary):
    db.add(JobWorkspaceEvent(job_id=job.id, kind=kind, summary=summary, version=job.current_version))


def adjusted_weight_targets(current, targets):
    if not targets or any(key not in WEIGHT_KEYS or type(value) is not int or not 0 <= value <= 100
            for key, value in targets.items()):
        raise ValueError("Choose valid scoring categories and integer percentages from 0 to 100")
    specified = sum(targets.values())
    if specified > 100:
        raise ValueError("Score weights cannot exceed 100% in total")
    other = [key for key in WEIGHT_KEYS if key not in targets]
    remaining = 100 - specified
    if not other:
        if remaining:
            raise ValueError("All three score weights must total 100%")
        return {key: targets[key] for key in WEIGHT_KEYS}
    values = current or {"technical_skills": 50, "relevant_experience": 30, "qualifications": 20}
    other_total = sum(values[key] for key in other)
    first = round(remaining * values[other[0]] / other_total) if other_total else remaining // 2
    allocations = {other[0]: remaining} if len(other) == 1 else {other[0]: first, other[1]: remaining - first}
    return {key: targets[key] if key in targets else allocations[key] for key in WEIGHT_KEYS}


def adjusted_weights(current, dimension, percentage):
    return adjusted_weight_targets(current, {dimension: percentage})


def workspace_history(db, job_id, offset=0, limit=40):
    window = offset + limit + 1
    generations = history(db, job_id, limit=window)["generation_history"]
    actions = db.scalars(select(JobWorkspaceEvent).where(JobWorkspaceEvent.job_id == job_id)
        .order_by(JobWorkspaceEvent.created_at.desc(), JobWorkspaceEvent.id.desc()).limit(window)).all()
    posts = db.scalars(select(JobPosting).where(JobPosting.job_id == job_id)
        .order_by(JobPosting.created_at.desc(), JobPosting.id.desc()).limit(window)).all()
    rows = [{"id": str(item["id"]), "kind": "jd", "summary": "Manual JD update" if item["workflow"] == "manual_update" else "JD " + item["workflow"].replace("job_", "").replace("_", " "),
             "status": item["status"], "version": item["version"], "created_at": item["created_at"],
             "prompt": item["prompt"] if item["workflow"] != "manual_update" else None,
             "provider": item["provider"], "model": item["model"],
             "error_message": item["error_message"]} for item in generations]
    rows.extend({"id": str(item.id), "kind": item.kind, "summary": item.summary,
                 "status": "complete", "version": item.version, "created_at": item.created_at} for item in actions)
    rows.extend({"id": str(item.id), "kind": "publication", "summary": "Publish to " + item.platform.title(),
                 "status": item.status, "version": item.version, "created_at": item.created_at,
                 "post_url": item.post_url, "error_message": item.error_message} for item in posts)
    ordered = sorted(rows, key=lambda row: (row["created_at"], row["id"]), reverse=True)
    return ordered[offset:offset + limit], len(ordered) > offset + limit
