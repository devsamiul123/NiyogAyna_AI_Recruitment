from datetime import datetime, timedelta, timezone
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from app.modules.jobs.models import Job
from app.modules.jobs.service import check_version
from app.modules.jobs.feasibility.evidence import YEARS, evidence_source, fingerprint
from app.modules.jobs.feasibility.models import FeasibilityConfiguration, FeasibilityRun, RequirementEvidence
from app.shared.applications.models import ApplicationCV
from app.shared.processing.service import processing_limits

ACTIVE = {"queued", "running"}


def configuration_for(db, job):
    return db.scalar(select(FeasibilityConfiguration).where(FeasibilityConfiguration.job_id == job.id))


def current_configuration(db, job):
    configuration = configuration_for(db, job)
    if not configuration or configuration.job_version != job.current_version:
        raise HTTPException(409, "Confirm requirements for the current job description first")
    return configuration


def save_configuration(db, job, payload):
    check_version(job, payload.base_version)
    configuration = configuration_for(db, job)
    if payload.revision != (configuration.revision if configuration else 0):
        raise HTTPException(409, "Requirements changed; reload before saving")
    for row in payload.criteria:
        if row.source_text not in job.description:
            raise HTTPException(422, "Each requirement needs an exact excerpt from the saved JD")
        if row.kind == "experience" and row.minimum_years not in [float(number) for number in YEARS.findall(row.source_text)]:
            raise HTTPException(422, "The minimum years must be explicitly stated in the JD excerpt")
    if not configuration:
        configuration = FeasibilityConfiguration(job_id=job.id, revision=0)
        db.add(configuration)
    configuration.job_version, configuration.revision = job.current_version, configuration.revision + 1
    configuration.criteria = [row.model_dump() for row in payload.criteria]
    db.commit()
    return configuration


def job_cvs(db, job):
    query = select(ApplicationCV).where(ApplicationCV.job_id == job.id, ApplicationCV.text_status == "ready")
    return [cv for cv in db.scalars(query.order_by(ApplicationCV.created_at, ApplicationCV.id)).all()
            if any(isinstance(section.get("text"), str) and section["text"].strip() for section in cv.sections or [] if isinstance(section, dict))]


def evidence_current(row, configuration, cv, job):
    if not row or row.status != "ready" or not row.result or cv.text_status != "ready":
        return False
    try:
        return row.source_hash == fingerprint(evidence_source(configuration, cv, job.owner_id))
    except ValueError:
        return False


def evidence_rows(db, configuration):
    return {row.cv_id: row for row in db.scalars(select(RequirementEvidence).where(RequirementEvidence.configuration_id == configuration.id))}


def pool_context(db, job):
    configuration = current_configuration(db, job)
    rows, cvs = evidence_rows(db, configuration), job_cvs(db, job)
    matrix, identities = [], []
    readiness = {key: 0 for key in ["total", "text_ready", "evidence_ready", "active", "failed", "outdated"]}
    for index, cv in enumerate(cvs, 1):
        row = rows.get(cv.id)
        current = evidence_current(row, configuration, cv, job)
        readiness["total"] += 1
        readiness["text_ready"] += 1
        readiness["evidence_ready"] += current
        readiness["active"] += bool(row and row.status in ACTIVE)
        readiness["failed"] += bool(row and row.status == "failed")
        readiness["outdated"] += bool(row and row.status == "ready" and not current)
        cells = [{key: cell.get(key) for key in ["criterion_id", "state", "observed_years"]} for cell in row.result["cells"]] if current else []
        matrix.append({"record": index, "cells": cells})
        identities.append({"id": str(cv.id), "text_status": cv.text_status, "revision": cv.screening_revision,
            "sections_hash": fingerprint(cv.sections), "evidence_hash": row.source_hash if current else None,
            "result_hash": fingerprint(row.result) if current else None})
    snapshot_hash = fingerprint({"job": [str(job.id), job.current_version, fingerprint(job.description)],
        "requirements": configuration.criteria, "revision": configuration.revision, "scope": "job_applicants", "records": identities, "readiness": readiness})
    return {"job_id": str(job.id), "job_version": job.current_version, "requirement_revision": configuration.revision,
        "snapshot_hash": snapshot_hash, "criteria": configuration.criteria,
        "readiness": readiness, "matrix": matrix}


def check_snapshot(context, expected):
    if expected and expected != context["snapshot_hash"]:
        raise HTTPException(409, "The job, applicant pool or evidence changed; analyze the current snapshot again")


def prune_runs(db, job_id):
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=2)
    db.execute(update(FeasibilityRun).where(FeasibilityRun.job_id == job_id, FeasibilityRun.status == "running",
        FeasibilityRun.created_at < cutoff).values(status="failed", completed_at=datetime.now(timezone.utc),
            error_message="The advisor run was interrupted. Analyze again.").execution_options(synchronize_session="fetch"))
    old = select(FeasibilityRun.id).where(FeasibilityRun.job_id == job_id, FeasibilityRun.status != "running")
    old = old.order_by(FeasibilityRun.created_at.desc(), FeasibilityRun.id.desc()).offset(30)
    db.execute(delete(FeasibilityRun).where(FeasibilityRun.id.in_(old)))


def workspace_read(db, job):
    configuration = configuration_for(db, job)
    context = pool_context(db, job) if configuration and configuration.job_version == job.current_version else None
    history = db.scalars(select(FeasibilityRun).where(FeasibilityRun.job_id == job.id)
        .order_by(FeasibilityRun.created_at.desc(), FeasibilityRun.id.desc()).limit(10)).all()
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=2)
    interrupted = {row.id for row in history if row.status == "running" and row.created_at.replace(tzinfo=timezone.utc) < cutoff}
    readiness = context["readiness"] if context else {"total": len(job_cvs(db, job))}
    if not context:
        readiness["text_ready"] = readiness["total"]
    return {"job": {"id": job.id, "owner_id": job.owner_id, "title": job.title, "description": job.description, "current_version": job.current_version},
        "configuration": {"revision": configuration.revision, "job_version": configuration.job_version,
            "criteria": configuration.criteria, "stale": configuration.job_version != job.current_version} if configuration else None,
        "snapshot_hash": context["snapshot_hash"] if context else None,
        "readiness": readiness,
        "history": [{"id": row.id, "created_at": row.created_at, "status": "failed" if row.id in interrupted else row.status, "result": row.result,
            "trace": row.trace, "error_message": "The advisor run was interrupted. Analyze again." if row.id in interrupted else row.error_message,
            "stale": not context or row.source_hash != context["snapshot_hash"]} for row in history]}


def queue_evidence(db, job, payload):
    configuration = current_configuration(db, job)
    limits = processing_limits(db)
    rows = evidence_rows(db, configuration)
    capacity = 100 - db.scalar(select(func.count()).select_from(RequirementEvidence).where(RequirementEvidence.status.in_(ACTIVE)))
    if capacity <= 0:
        raise HTTPException(429, "Evidence queue is full; wait for current work")
    queued = 0
    for cv in job_cvs(db, job):
        if queued >= capacity:
            break
        row = rows.get(cv.id)
        if cv.text_status != "ready" or not cv.sections or (row and row.status in ACTIVE) or evidence_current(row, configuration, cv, job):
            continue
        if row and row.status == "failed" and not payload.retry_failed:
            continue
        try:
            source = evidence_source(configuration, cv, job.owner_id)
        except ValueError:
            continue
        if not row:
            row = RequirementEvidence(configuration_id=configuration.id, cv_id=cv.id)
            db.add(row)
        row.source, row.source_hash = source, fingerprint(source)
        row.provider, row.model = payload.provider, payload.model
        row.timeout_seconds, row.max_attempts = limits.timeout_seconds, limits.max_attempts
        row.run_id, row.status, row.attempts = uuid4(), "queued", 0
        row.result, row.error_message, row.completed_at = None, None, None
        queued += 1
    if not queued:
        raise HTTPException(409, "No eligible saved CV text needs evidence extraction; extract text first or enable failed retries")
    db.commit()
    return {"queued": queued}


def cancel_evidence(db, job):
    configuration = current_configuration(db, job)
    ids = db.scalars(select(ApplicationCV.id).where(ApplicationCV.job_id == job.id)).all()
    for row in db.scalars(select(RequirementEvidence).where(RequirementEvidence.configuration_id == configuration.id,
        RequirementEvidence.cv_id.in_(ids), RequirementEvidence.status.in_(ACTIVE)).with_for_update()):
        row.status, row.completed_at = "cancelled", datetime.now(timezone.utc)
    db.commit()
    return {"cancelled": True}


def requirement_evidence_page(db, job, criterion_id, expected, offset=0, limit=10):
    context = pool_context(db, job)
    check_snapshot(context, expected)
    if criterion_id not in {row["id"] for row in context["criteria"]}:
        raise HTTPException(404, "Requirement not found")
    configuration = current_configuration(db, job)
    rows, cvs = evidence_rows(db, configuration), job_cvs(db, job)
    entries = []
    for index, cv in enumerate(cvs[offset:offset + limit], offset + 1):
        row = rows.get(cv.id)
        current = evidence_current(row, configuration, cv, job)
        cell = next((cell for cell in row.result["cells"] if cell["criterion_id"] == criterion_id), None) if current else None
        cell = {key: value for key, value in cell.items() if key != "reviewed_by"} | {"reviewed": bool(cell.get("reviewed_by"))} if cell else None
        entries.append({"record": index, "cv_id": str(cv.id), "source_hash": row.source_hash if current else None,
            "cell": cell or {"criterion_id": criterion_id, "state": "unknown", "reason": "Current evidence has not been saved"},
            "warnings": row.result.get("warnings", []) if current else []})
    return {"snapshot_hash": context["snapshot_hash"], "entries": entries, "total": len(cvs), "offset": offset,
        "redact_names": [(cv.screening_contact or {}).get("name") for cv in cvs[offset:offset + limit] if (cv.screening_contact or {}).get("name")]}
