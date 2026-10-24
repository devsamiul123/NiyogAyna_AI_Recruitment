import re
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import defer
from app.shared.processing.service import processing_limits
from app.modules.cv_workspace.workflow.guard import ensure_workflow_available
from app.core.config import get_settings
from app.shared.applications.models import ApplicationCV, JobApplication
from app.modules.jobs.schemas import ScoreWeights
from app.modules.cv_workspace.screening.models import SemanticSearch, SemanticMatch, ScoringBatch, ScoringItem
from app.modules.cv_workspace.screening.privacy import SENSITIVE

ACTIVE = {"queued", "running"}
TERMINAL_SEARCH = {"completed", "completed_with_errors"}
ELIGIBLE = {"matching", "close"}
DIMENSIONS = ["technical_skills", "relevant_experience", "qualifications"]


def approved_job(job):
    if job.approved_version != job.current_version or not job.description.strip():
        raise HTTPException(409, "Save weights and approve the latest job description before screening")
    try:
        ScoreWeights.model_validate(job.score_weights)
    except ValueError:
        raise HTTPException(409, "Save valid job score weights before screening") from None


def requirements(job):
    excluded = re.compile(
        r"\b(salary|benefits?|compensation|gender|religion|marital|nationality|date of birth|age limit|company overview|about us|equal opportunity)\b",
        re.I,
    )
    rows, skip = [], False
    for line in job.description.splitlines():
        line = line.strip()
        if line.startswith("#"):
            skip = bool(excluded.search(line)) or bool(re.search(r"\b(location|about|contact|apply)\b", line, re.I))
            continue
        if skip or excluded.search(line) or SENSITIVE.search(line):
            continue
        text = re.sub(r"^[\s*\-\d.)]+", "", line).replace("**", "").strip()
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            if len(sentence) >= 12:
                rows.append(sentence[:700])
    rows = list(dict.fromkeys(rows))[:11]
    if not rows:
        rows = [job.title]
    return rows


def latest_search(db, job_id):
    return db.scalar(
        select(SemanticSearch)
        .where(SemanticSearch.job_id == job_id, SemanticSearch.status.in_(TERMINAL_SEARCH))
        .order_by(SemanticSearch.created_at.desc(), SemanticSearch.id.desc())
        .limit(1)
    )


def current_matches(db, job, cv_ids=None):
    query = (
        select(SemanticMatch, ApplicationCV, SemanticSearch)
        .options(defer(ApplicationCV.sections), defer(ApplicationCV.profile), defer(SemanticSearch.query_vectors))
        .join(ApplicationCV, SemanticMatch.cv_id == ApplicationCV.id)
        .join(SemanticSearch, SemanticMatch.search_id == SemanticSearch.id)
        .where(
            SemanticSearch.job_id == job.id,
            SemanticSearch.job_version == job.current_version,
            SemanticSearch.focus == "",
            SemanticMatch.status != "cancelled",
        )
        .order_by(SemanticSearch.created_at.desc(), SemanticSearch.id.desc())
    )
    if cv_ids is not None:
        query = query.where(SemanticMatch.cv_id.in_(cv_ids))
    pairs = db.execute(query).all()
    latest = {}
    for match, cv, search in pairs:
        latest.setdefault(cv.id, (match, cv, search))
    return latest


def reserved_semantic_ids(db, job):
    return set(
        db.scalars(
            select(SemanticMatch.cv_id)
            .join(SemanticSearch)
            .where(
                SemanticSearch.job_id == job.id,
                SemanticSearch.job_version == job.current_version,
                SemanticSearch.status.in_(ACTIVE),
                SemanticMatch.status.in_(ACTIVE),
            )
        )
    )


def score_blocked_ids(db, job):
    return set(
        db.scalars(
            select(ScoringItem.cv_id)
            .join(ScoringBatch)
            .join(ApplicationCV)
            .where(
                ScoringBatch.job_id == job.id,
                ScoringBatch.job_version == job.current_version,
                ScoringItem.status.in_(["queued", "running", "ready"]),
                ScoringItem.cv_revision == ApplicationCV.screening_revision,
            )
        )
    )


def queue_search(db, job, payload, *, commit=True, workflow_id=None):
    ensure_workflow_available(db, job.id, workflow_id)
    approved_job(job)
    active = db.scalar(
        select(func.count())
        .select_from(SemanticSearch)
        .where(SemanticSearch.job_id == job.id, SemanticSearch.status.in_(ACTIVE))
    )
    if (
        active >= 10
        or db.scalar(select(func.count()).select_from(SemanticSearch).where(SemanticSearch.status.in_(ACTIVE))) >= 50
    ):
        raise HTTPException(429, "Semantic queue is full; wait for a batch to finish")
    selected = set(payload.cv_ids or [])
    current = current_matches(db, job)
    reserved = reserved_semantic_ids(db, job)
    query = select(ApplicationCV).where(ApplicationCV.job_id == job.id, ApplicationCV.text_status == "ready")
    if selected:
        query = query.where(ApplicationCV.id.in_(selected))
    candidates = db.scalars(query.order_by(ApplicationCV.created_at, ApplicationCV.id).with_for_update()).all()
    if selected and len(candidates) != len(selected):
        raise HTTPException(409, "Select extracted CVs belonging to this job")
    cvs = []
    for cv in candidates:
        previous = current.get(cv.id)
        match = previous[0] if previous else None
        done = match and match.status == "ready" and match.cv_revision == cv.screening_revision
        failed = match and match.status == "failed" and match.cv_revision == cv.screening_revision
        allowed = cv.id not in reserved and not done and (failed if payload.retry_failed else not failed)
        if selected and not allowed:
            raise HTTPException(409, "Some CVs are already matched, queued or require the retry action")
        if allowed:
            cvs.append(cv)
    cvs = cvs[:100]
    if not cvs:
        raise HTTPException(409, "No extracted CVs are waiting for semantic matching")
    search = SemanticSearch(
        created_at=datetime.now(timezone.utc),
        job_id=job.id,
        job_version=job.current_version,
        embedding_model=get_settings().cv_embedding_model,
        requirements=requirements(job),
        focus="",
        match_threshold=0.72,
        close_threshold=0.60,
    )
    db.add(search)
    db.flush()
    for cv in cvs:
        db.add(SemanticMatch(search_id=search.id, cv_id=cv.id, cv_revision=cv.screening_revision))
    if commit:
        db.commit()
    else:
        db.flush()
    return search_read(db, search, job)


def search_read(db, search, job):
    if not search:
        return None
    items = db.scalars(select(SemanticMatch).where(SemanticMatch.search_id == search.id)).all()
    counts = {
        key: sum(item.label == key and item.status == "ready" for item in items)
        for key in ["matching", "close", "unmatched"]
    }
    counts.update(
        {key: sum(item.status == key for item in items) for key in ["queued", "running", "failed", "cancelled"]}
    )
    return {
        "id": search.id,
        "status": search.status,
        "stage": search.stage,
        "progress": search.progress,
        "job_version": search.job_version,
        "stale": search.job_version != job.current_version or job.approved_version != job.current_version,
        "embedding_model": search.embedding_model,
        "match_threshold": search.match_threshold,
        "close_threshold": search.close_threshold,
        "requirements": search.requirements,
        "focus": search.focus,
        "total": len(items),
        "counts": counts,
        "created_at": search.created_at,
        "error_message": search.error_message,
    }


def match_read(match, cv, search, job):
    stale = (
        search.job_version != job.current_version
        or job.approved_version != job.current_version
        or match.cv_revision != cv.screening_revision
    )
    return {
        "id": match.id,
        "search_id": search.id,
        "cv_id": cv.id,
        "filename": cv.filename,
        "source": cv.source,
        "status": match.status,
        "label": match.label,
        "similarity": match.similarity,
        "coverage": match.coverage or [],
        "stale": stale,
        "eligible": match.status == "ready" and match.label in ELIGIBLE and not stale,
        "error_message": match.error_message,
    }


def queue_scoring(db, job, payload, *, commit=True, limits=None, workflow_id=None):
    ensure_workflow_available(db, job.id, workflow_id)
    approved_job(job)
    search = latest_search(db, job.id)
    if not search or search.id != payload.search_id or search.job_version != job.current_version:
        raise HTTPException(409, "Semantic results changed; run or reload search before selecting CVs")
    ids = list(dict.fromkeys(payload.cv_ids))
    latest = current_matches(db, job)
    matches = [latest[id][0] for id in ids if id in latest]
    cvs = {
        cv.id: cv
        for cv in db.scalars(
            select(ApplicationCV).where(ApplicationCV.job_id == job.id, ApplicationCV.id.in_(ids)).with_for_update()
        )
    }
    if len(matches) != len(ids) or any(
        match.cv_id not in cvs or not match_read(match, cvs[match.cv_id], latest[match.cv_id][2], job)["eligible"]
        for match in matches
    ):
        raise HTTPException(
            409, "Only current matching and close-matching CVs can be scored; unmatched CVs are excluded"
        )
    active = db.scalar(
        select(func.count())
        .select_from(ScoringBatch)
        .where(ScoringBatch.job_id == job.id, ScoringBatch.status.in_(ACTIVE))
    )
    if (
        active >= 10
        or db.scalar(select(func.count()).select_from(ScoringBatch).where(ScoringBatch.status.in_(ACTIVE))) >= 50
    ):
        raise HTTPException(429, "Scoring queue is full; wait for a batch to finish")
    existing = db.scalars(
        select(ScoringItem)
        .join(ScoringBatch)
        .where(
            ScoringBatch.job_id == job.id,
            ScoringBatch.job_version == job.current_version,
            ScoringItem.cv_id.in_(ids),
            ScoringItem.status.in_(["queued", "running", "ready"]),
            ScoringBatch.provider == payload.provider,
            ScoringBatch.model == payload.model,
        )
    ).all()
    if any(item.cv_revision == cvs[item.cv_id].screening_revision for item in existing):
        raise HTTPException(
            409, "Some selected CVs are already queued or scored with this model; select only new or failed CVs"
        )
    batch = ScoringBatch(
        created_at=datetime.now(timezone.utc),
        job_id=job.id,
        search_id=search.id,
        job_version=job.current_version,
        weights=job.score_weights,
        job_snapshot={"title": job.title, "description": job.description},
        provider=payload.provider,
        model=payload.model,
        **(limits or processing_limits(db)).model_dump(),
    )
    db.add(batch)
    db.flush()
    for match in matches:
        db.add(
            ScoringItem(
                batch_id=batch.id,
                cv_id=match.cv_id,
                cv_revision=match.cv_revision,
                match_snapshot={
                    "match_id": str(match.id),
                    "label": match.label,
                    "similarity": match.similarity,
                    "coverage": match.coverage,
                },
            )
        )
    if commit:
        db.commit()
    else:
        db.flush()
    return batch_read(db, batch)


def weighted_score(scores, weights):
    return float(
        sum(Decimal(str(scores[key])) * Decimal(weights[key]) / 100 for key in DIMENSIONS).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    )


def batch_read(db, batch):
    items = db.scalars(
        select(ScoringItem).where(ScoringItem.batch_id == batch.id).order_by(ScoringItem.created_at, ScoringItem.id)
    ).all()
    cvs = {
        cv.id: cv
        for cv in db.scalars(select(ApplicationCV).where(ApplicationCV.id.in_([item.cv_id for item in items])))
    }
    counts = {
        key: sum(item.status == key for item in items) for key in ["queued", "running", "ready", "failed", "cancelled"]
    }
    total = len(items)
    done = counts["ready"] + counts["failed"] + counts["cancelled"]
    return {
        "id": batch.id,
        "job_version": batch.job_version,
        "provider": batch.provider,
        "model": batch.model,
        "weights": batch.weights,
        "status": batch.status,
        "total": total,
        "counts": counts,
        "progress": round(done / max(total, 1) * 100),
        "timeout_seconds": batch.timeout_seconds,
        "max_attempts": batch.max_attempts,
        "created_at": batch.created_at,
        "items": [
            {
                "id": item.id,
                "cv_id": item.cv_id,
                "filename": cvs[item.cv_id].filename if item.cv_id in cvs else "Removed CV",
                "status": item.status,
                "stage": item.stage,
                "attempts": item.attempts,
                "error_message": item.error_message,
                "stale": item.cv_id not in cvs or item.cv_revision != cvs[item.cv_id].screening_revision,
            }
            for item in items
        ],
    }


def cancel_scoring(db, batch, *, commit=True):
    if batch.status not in ACTIVE:
        raise HTTPException(409, "This scoring batch has finished")
    for item in db.scalars(
        select(ScoringItem).where(ScoringItem.batch_id == batch.id, ScoringItem.status.in_(ACTIVE)).with_for_update()
    ):
        item.status, item.stage = "cancelled", "cancelled"
    batch.status, batch.completed_at = "cancelled", datetime.now(timezone.utc)
    if commit:
        db.commit()
    return batch_read(db, batch)


def ranking(db, job, cohort_id=None):
    batch = (
        db.scalar(select(ScoringBatch).where(ScoringBatch.job_id == job.id, ScoringBatch.id == cohort_id))
        if cohort_id
        else db.scalar(
            select(ScoringBatch)
            .join(ScoringItem)
            .where(
                ScoringBatch.job_id == job.id,
                ScoringBatch.job_version == job.current_version,
                ScoringItem.status == "ready",
            )
            .order_by(ScoringBatch.created_at.desc(), ScoringBatch.id.desc())
            .limit(1)
        )
    )
    if not batch:
        return {"cohort": None, "candidates": []}
    items = db.scalars(
        select(ScoringItem)
        .join(ScoringBatch)
        .where(
            ScoringBatch.job_id == job.id,
            ScoringBatch.job_version == batch.job_version,
            ScoringBatch.provider == batch.provider,
            ScoringBatch.model == batch.model,
            ScoringItem.status == "ready",
        )
        .order_by(ScoringItem.created_at.desc(), ScoringItem.id.desc())
    ).all()
    matches = current_matches(db, job)
    cv_rows = db.execute(select(ApplicationCV, JobApplication.candidate_id)
        .outerjoin(JobApplication, ApplicationCV.application_id == JobApplication.id)
        .where(ApplicationCV.job_id == job.id)).all()
    cvs = {cv.id: cv for cv, _ in cv_rows}
    candidate_ids = {cv.id: identifier for cv, identifier in cv_rows}
    rows, seen = [], set()
    for item in items:
        cv = cvs.get(item.cv_id)
        if not cv or item.cv_id in seen or not item.result:
            continue
        seen.add(item.cv_id)
        current = batch.job_version == job.current_version and job.approved_version == job.current_version
        eligible = (
            current
            and item.cv_id in matches
            and match_read(matches[item.cv_id][0], cv, matches[item.cv_id][2], job)["eligible"]
        )
        if current and (not eligible or item.cv_revision != cv.screening_revision):
            continue
        rows.append(
            {
                "id": item.id,
                "cv_id": cv.id,
                "candidate_id": candidate_ids.get(cv.id),
                "filename": cv.filename,
                "source": cv.source,
                "contact": cv.screening_contact or {},
                "match": item.match_snapshot,
                "result": item.result,
                "created_at": item.created_at,
                "stale": not current or item.cv_revision != cv.screening_revision,
            }
        )
    rows.sort(key=lambda row: (-row["result"]["total_score"], str(row["cv_id"])))
    rank, last = 0, None
    for row in rows:
        if row["result"]["total_score"] != last:
            rank += 1
            last = row["result"]["total_score"]
        row["rank"] = rank
    return {
        "cohort": {
            "id": batch.id,
            "job_version": batch.job_version,
            "provider": batch.provider,
            "model": batch.model,
            "weights": batch.weights,
            "job_title": batch.job_snapshot["title"],
            "stale": batch.job_version != job.current_version or job.approved_version != job.current_version,
        },
        "candidates": rows,
    }
