import json
from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import select
from app.shared.applications.models import ApplicationCV
from app.modules.analysis_reports.assessments.models import CandidateAssessment
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.jobs.models import Job
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.service import KINDS, fingerprint, snapshot
from app.modules.cv_workspace.screening.models import ScoringBatch, ScoringItem
from app.modules.cv_workspace.screening.service import current_matches, match_read

QA_DIMENSIONS = ("relevance", "accuracy", "completeness", "clarity")
SCORE_DIMENSIONS = ("technical_skill", "communication", "problem_solving", "response_relevance", "demonstrated_experience", "job_alignment")


def build_assessment(db, interview):
    job = db.get(Job, interview.job_id)
    cv = db.get(ApplicationCV, interview.cv_id) if interview.cv_id else None
    if not cv or cv.job_id != job.id:
        raise HTTPException(409, "Link the interview CV before building an assessment")
    match = current_matches(db, job, [cv.id]).get(cv.id)
    if not match or not match_read(match[0], cv, match[2], job)["eligible"]:
        raise HTTPException(409, "Run current semantic matching for this interview CV first")
    score = db.execute(select(ScoringItem, ScoringBatch).join(ScoringBatch).where(
        ScoringItem.cv_id == cv.id, ScoringItem.status == "ready", ScoringItem.cv_revision == cv.screening_revision,
        ScoringBatch.job_id == job.id, ScoringBatch.job_version == job.current_version
    ).order_by(ScoringItem.created_at.desc(), ScoringItem.id.desc()).limit(1)).first()
    if not score or not score[0].result or score[1].weights != job.score_weights:
        raise HTTPException(409, "Score the current interview CV with this job's saved weights first")
    analyses, provenance, warnings = {}, {}, []
    for kind in KINDS:
        row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == interview.id, InterviewAnalysis.kind == kind))
        state = "missing"
        if row:
            state = row.status
            if row.status == "succeeded" and row.result:
                try:
                    state = "current" if row.source_hash == fingerprint(snapshot(db, interview, kind)) else "outdated"
                except HTTPException:
                    state = "outdated"
        provenance[kind] = {"status": state, "id": str(row.id) if row else None,
                            "run_id": str(row.run_id) if row else None, "source_hash": row.source_hash if row else None,
                            "provider": row.provider if row else None, "model": row.model if row else None}
        if state == "current":
            analyses[kind] = {"result": row.result, "source": row.source}
        elif kind != "qa":
            warnings.append(f"{KINDS[kind]}: {state}; not included in conclusions.")
    if "qa" not in analyses:
        raise HTTPException(409, "Complete current question and answer analysis before assessment")
    candidate = db.get(Candidate, interview.candidate_id)
    item, batch = score
    source = {"job": {"id": str(job.id), "title": job.title, "version": job.current_version,
                      "description": job.description, "weights": job.score_weights},
              "interview": {"id": str(interview.id), "candidate_id": str(candidate.id), "synthetic": interview.synthetic},
              "cv": {"id": str(cv.id), "revision": cv.screening_revision, "hash": cv.content_hash},
              "match": {"id": str(match[0].id), "label": match[0].label, "coverage": match[0].coverage},
              "score": {"id": str(item.id), "result": item.result, "provider": batch.provider, "model": batch.model},
              "analyses": provenance, "results": analyses}
    if len(json.dumps(source, ensure_ascii=False)) > 750000:
        raise HTTPException(422, "Assessment evidence exceeds the supported size; no content was truncated")
    strengths, gaps = [], []

    def finding(title, reason, evidence, value=None):
        return {"title": title, "reason": reason, "score": value, "evidence": evidence}

    def cv_evidence(evidence):
        return [{"type": "cv", "cv_id": str(cv.id), **evidence}] if evidence else []

    def transcript_evidence(evidence):
        turns = {row["id"]: row for row in analyses["qa"]["source"]["turns"]}
        return [{"type": "transcript", "interview_id": str(interview.id), **entry,
                 "turn": turns.get(entry["turn_id"])} for entry in evidence]

    for key, dimension in item.result["dimensions"].items():
        value = dimension["score"]
        entry = finding("CV: " + key.replace("_", " "), dimension["reason"], cv_evidence(dimension.get("evidence")), value)
        if value >= 75 and entry["evidence"]:
            strengths.append(entry)
        elif value < 60:
            gaps.append(entry)
    qa = analyses["qa"]["result"]
    warnings.extend(qa.get("warnings", []))
    if qa.get("conversation_status", "interview") != "interview":
        warnings.append(qa.get("conversation_reason") or "Insufficient evidence of an assessable interview.")
    averages = {}
    for key in QA_DIMENSIONS:
        values = [pair[key]["score"] for pair in qa["pairs"] if pair[key]["score"] is not None]
        averages[key] = round(sum(values) / len(values), 1) if values else None
    for pair in qa["pairs"]:
        for key in QA_DIMENSIONS:
            rating = pair[key]
            value = rating["score"]
            if value is None or value < 60 or value >= 75:
                entry = finding("Answer " + key, rating["reason"], transcript_evidence(rating["evidence"]), value)
                (strengths if value is not None and value >= 75 else gaps).append(entry)
    for coverage in qa["coverage"]:
        if coverage["status"] == "unexplored":
            gaps.append(finding("Unexplored requirement", coverage["requirement"],
                                [{"type": "job", "job_id": str(job.id), "quote": coverage["requirement"]}]))
    claims = analyses.get("claims", {}).get("result", {}).get("claims", [])
    for claim in claims:
        if claim["status"] != "supported":
            gaps.append(finding("CV claim: " + claim["status"], claim["reason"],
                                cv_evidence({"location": claim["cv_evidence"]["section_id"], "quote": claim["cv_evidence"]["quote"]})))
    scores = analyses.get("scores", {}).get("result")
    interview_scores = {key: scores[key] for key in SCORE_DIMENSIONS} if scores else None
    result = {"job": source["job"], "candidate": {"id": str(candidate.id), "name": candidate.full_name},
              "interview": {**source["interview"], "scheduled_at": interview.scheduled_at.isoformat()},
              "cv": {**source["cv"], "filename": cv.filename},
              "position": "Insufficient interview evidence" if qa.get("conversation_status", "interview") != "interview" else
                          "Further verification needed" if gaps else "Evidence ready for review",
              "position_reason": "Review the separate CV and interview components and cited gaps; no combined hiring score is calculated.",
              "cv_score": item.result, "cv_model": {"provider": batch.provider, "model": batch.model},
              "semantic": source["match"], "qa_summary": qa["summary"], "qa_dimensions": averages,
              "interview_scores": interview_scores, "coverage": qa["coverage"],
              "strengths": strengths, "gaps": gaps, "warnings": warnings,
              "analyses": analyses, "provenance": provenance,
              "method": "saved_evidence_v1; strengths >=75 and verification gaps <60 or unassessed; optional outdated results excluded"}
    return fingerprint(source), result


def assessment_read(db, row, interview):
    try:
        stale = row.source_hash != build_assessment(db, interview)[0]
    except HTTPException:
        stale = True
    return {"id": str(row.id), "source_hash": row.source_hash, "saved_at": row.saved_at,
            "stale": stale, "result": row.result}


def save_assessment(db, interview, expected_hash, commit=True, review_batch_id=None):
    from app.modules.analysis_reports.batches.models import ReviewBatch, ReviewItem
    reservation = select(ReviewItem.id).join(ReviewBatch).where(ReviewItem.interview_id == interview.id,
        ReviewBatch.kind.in_(["assessment", "interview"]), ReviewBatch.status.in_(["queued", "running"]),
        ReviewItem.status.in_(["queued", "running"]))
    if review_batch_id:
        reservation = reservation.where(ReviewBatch.id != review_batch_id)
    if db.scalar(reservation.limit(1)):
        raise HTTPException(409, "This interview is reserved by a background run")
    source_hash, result = build_assessment(db, interview)
    if expected_hash != source_hash:
        raise HTTPException(409, "Assessment sources changed; reload before saving")
    row = db.scalar(select(CandidateAssessment).where(CandidateAssessment.interview_id == interview.id).with_for_update())
    if row and row.source_hash == source_hash:
        return assessment_read(db, row, interview)
    if not row:
        row = CandidateAssessment(interview_id=interview.id)
        db.add(row)
    row.source_hash, row.result, row.saved_at = source_hash, result, datetime.now(timezone.utc)
    if commit:
        db.commit()
    else:
        db.flush()
    return assessment_read(db, row, interview)


def comparison_ready(value):
    return bool(value and not value["stale"] and all(
        value["result"].get("provenance", {}).get(kind, {}).get("status") == "current" for kind in KINDS))


def compare_assessments(db, job, interview_ids):
    if len(interview_ids) < 2 or len(set(interview_ids)) != len(interview_ids):
        raise HTTPException(422, "Choose at least two distinct completed rounds")
    rows = []
    for interview_id in interview_ids:
        interview = db.scalar(select(Interview).where(Interview.id == interview_id, Interview.job_id == job.id))
        if not interview:
            raise HTTPException(404, "Interview not found for this job")
        row = db.scalar(select(CandidateAssessment).where(CandidateAssessment.interview_id == interview.id))
        if not row:
            raise HTTPException(409, "Save every selected candidate assessment before comparing")
        value = assessment_read(db, row, interview)
        if value["stale"]:
            raise HTTPException(409, "Update outdated assessments before comparison")
        if not comparison_ready(value):
            raise HTTPException(409, "Complete all four analysis steps and save the current assessment before comparing")
        rows.append(value)
    models = {(row["result"]["cv_model"]["provider"], row["result"]["cv_model"]["model"],
               row["result"]["provenance"]["qa"]["provider"], row["result"]["provenance"]["qa"]["model"]) for row in rows}
    synthetic = {row["result"]["interview"]["synthetic"] for row in rows}
    return {"job_id": str(job.id), "job_version": job.current_version, "candidates": rows,
            "synthetic_warning": "This comparison includes fictional dummy interviews alongside real interviews; dummy results are test data." if len(synthetic) > 1 else None,
            "model_warning": "Different model cohorts: scores are not calibrated across models; compare the evidence." if len(models) > 1 else None,
            "note": "Separate component scores and evidence are shown in selection order; no automatic winner or blended score."}
