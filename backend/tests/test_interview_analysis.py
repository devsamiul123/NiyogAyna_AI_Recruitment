import asyncio
import json
from datetime import datetime, timezone
from uuid import UUID, uuid4
import pytest
from sqlalchemy.orm import sessionmaker
from app.main import app
from app.integrations.ai import get_providers
from app.modules.interviews.models import Interview, InterviewAudioChunk
from app.modules.jobs.models import Job
from app.modules.analysis_reports.analysis.analysis import validate_output
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.worker import AnalysisWorker
from test_interview_sessions import session_setup
from test_auth import login


@pytest.mark.parametrize("kind", ["qa", "claims", "scores", "quality"])
def test_wire_schema_omits_array_bounds_but_retains_server_limits(kind):
    from app.modules.analysis_reports.analysis.analysis import output_schema, OUTPUTS
    schema = json.dumps(output_schema(kind))
    assert '"maxItems"' not in schema and '"minItems"' not in schema
    assert '"maxItems"' in json.dumps(OUTPUTS[kind].model_json_schema())
    assert '"properties"' in schema
    if kind != "qa":
        assert '"required"' in schema
    else:
        assert "required" not in OUTPUTS[kind].model_json_schema()


class AnalysisProvider:
    output = None
    started = None
    finish = None
    closed = False

    async def models(self, provider, refresh=False):
        return [{"id": "text-model", "label": "Text model"}]

    async def stream_text(self, *args, **kwargs):
        try:
            if self.started:
                self.started.set()
                await self.finish.wait()
            yield json.dumps(self.output)
        finally:
            self.closed = True


@pytest.fixture
def analysis_provider():
    provider = AnalysisProvider()
    app.dependency_overrides[get_providers] = lambda: provider
    yield provider
    app.dependency_overrides.pop(get_providers, None)


def completed(client, db, mixed=True):
    value = session_setup(client, db)
    interview = db.get(Interview, UUID(value["id"]))
    interview.status, interview.ended_at = "completed", datetime.now(timezone.utc)
    db.get(Job, interview.job_id).description = "Build Python APIs and write automated tests."
    db.add(InterviewAudioChunk(interview_id=interview.id, client_id=uuid4(), speaker="mixed" if mixed else "interviewer",
        offset_ms=0, duration_ms=3000, status="ready", result=[{"text": "How do you build Python APIs?", "start_ms": 0, "end_ms": 1000},
        {"text": "I use FastAPI and automated tests.", "start_ms": 1000, "end_ms": 3000}]))
    db.commit()
    return "/api/v1/analysis-reports/interviews/" + value["id"], interview


def review(client, path):
    value = client.get(path).json()
    parts = [{"source_id": row["id"], "speaker": "interviewer" if index == 0 else "candidate", "text": row["text"]} for index, row in enumerate(value["turns"])]
    response = client.put(path + "/transcript-review", json={"transcript_hash": value["transcript_hash"], "segments": parts})
    assert response.status_code == 200, response.text
    return value


def queue(client, path, kind="qa"):
    response = client.post(path + "/" + kind, json={"provider": "ollama", "model": "text-model"})
    assert response.status_code == 202, response.text
    return UUID(response.json()["id"])


def qa_result(source):
    question, answer = source["turns"]
    q = {"turn_id": question["id"], "quote": question["text"]}
    a = {"turn_id": answer["id"], "quote": answer["text"]}
    rating = {"score": 80, "reason": "The candidate describes a relevant approach.", "evidence": [a]}
    return {"summary": "The API approach was explored.", "pairs": [{"question": question["text"], "question_evidence": [q],
        "answer": answer["text"], "answer_evidence": [a], "follow_ups": [], **{key: rating for key in ["relevance", "accuracy", "completeness", "clarity"]}}],
        "coverage": [{"requirement": "Build Python APIs", "status": "explored", "evidence": [a]},
                     {"requirement": "write automated tests", "status": "unexplored", "evidence": []}]}


def test_mixed_review_is_required_and_preserves_words_and_owner_access(client, db, analysis_provider):
    path, interview = completed(client, db)
    assert client.post(path + "/qa", json={"provider": "ollama", "model": "text-model"}).status_code == 409
    value = client.get(path).json()
    bad = [{"source_id": row["id"], "speaker": "candidate", "text": "invented words"} for row in value["turns"]]
    assert client.put(path + "/transcript-review", json={"transcript_hash": value["transcript_hash"], "segments": bad}).status_code == 422
    review(client, path)
    assert client.get(path).json()["review"]
    login(client, "candidate")
    assert client.get(path).status_code == 403
    assert client.get("/api/v1/analysis-reports/interviews").status_code == 403
    assert client.post(path + "/qa", json={"provider": "ollama", "model": "text-model"}).status_code == 403


def test_queued_analysis_survives_logout_and_saves_grounded_pairs_and_gaps(client, db, analysis_provider):
    path, interview = completed(client, db)
    review(client, path)
    identifier = queue(client, path)
    assert client.post(path + "/qa", json={"provider": "ollama", "model": "text-model"}).status_code == 409
    source = db.get(InterviewAnalysis, identifier).source
    analysis_provider.output = qa_result(source)
    client.post("/api/v1/auth/logout")
    worker = AnalysisWorker(sessionmaker(bind=db.get_bind()), analysis_provider)
    assert asyncio.run(worker.run_one())
    db.expire_all()
    row = db.get(InterviewAnalysis, identifier)
    assert row.status == "succeeded" and row.progress == 100
    assert row.result["coverage"][1]["status"] == "unexplored"
    login(client)
    saved = client.get(path).json()["analyses"][0]
    assert not saved["stale"] and saved["source"]["turns"][1]["speaker"] == "candidate"
    assert client.request("DELETE", "/api/v1/jobs/" + str(interview.job_id), json={"base_version": db.get(Job, interview.job_id).current_version}).status_code == 204
    db.expire_all()
    assert db.get(InterviewAnalysis, identifier) is None


def test_qa_omits_invented_evidence_and_wrong_speaker_without_losing_valid_content(client, db, analysis_provider):
    path, _ = completed(client, db)
    review(client, path)
    source = db.get(InterviewAnalysis, queue(client, path)).source
    output = qa_result(source)
    output["pairs"][0]["accuracy"]["evidence"][0]["quote"] = "not in the transcript"
    result = validate_output("qa", json.dumps(output), source)
    assert result["pairs"][0]["answer"] is None
    assert result["pairs"][0]["accuracy"]["score"] is None
    assert result["warnings"]
    output = qa_result(source)
    output["pairs"][0]["question_evidence"][0] = {"turn_id": source["turns"][1]["id"], "quote": source["turns"][1]["text"]}
    result = validate_output("qa", json.dumps(output), source)
    assert result["pairs"] == [] and result["conversation_status"] == "uncertain"


def test_source_change_prevents_publishing_stale_analysis(client, db, analysis_provider):
    path, interview = completed(client, db)
    review(client, path)
    identifier = queue(client, path)
    analysis_provider.output = qa_result(db.get(InterviewAnalysis, identifier).source)
    db.get(Job, interview.job_id).description += " New requirement."
    db.commit()
    asyncio.run(AnalysisWorker(sessionmaker(bind=db.get_bind()), analysis_provider).run_one())
    db.expire_all()
    row = db.get(InterviewAnalysis, identifier)
    assert row.status == "failed" and row.result is None and "Source changed" in row.error_message


def test_cancelled_analysis_cannot_publish_late_output(client, db, analysis_provider):
    path, _ = completed(client, db)
    review(client, path)
    identifier = queue(client, path)
    analysis_provider.output = qa_result(db.get(InterviewAnalysis, identifier).source)
    async def execute():
        analysis_provider.started, analysis_provider.finish = asyncio.Event(), asyncio.Event()
        worker = AnalysisWorker(sessionmaker(bind=db.get_bind()), analysis_provider)
        task = asyncio.create_task(worker.run_one())
        await analysis_provider.started.wait()
        assert client.post(path + "/qa/cancel").status_code == 200
        assert queue(client, path) == identifier
        analysis_provider.finish.set()
        await task
    asyncio.run(execute())
    db.expire_all()
    assert db.get(InterviewAnalysis, identifier).status == "queued"
    assert db.get(InterviewAnalysis, identifier).result is None


def test_split_review_keeps_original_words_and_order(client, db):
    path, _ = completed(client, db)
    value = client.get(path).json()
    first, second = value["turns"]
    segments = [{"source_id": first["id"], "speaker": "interviewer", "text": "How do you"},
                {"source_id": first["id"], "speaker": "interviewer", "text": "build Python APIs?"},
                {"source_id": second["id"], "speaker": "candidate", "text": second["text"]}]
    assert client.put(path + "/transcript-review", json={"transcript_hash": value["transcript_hash"], "segments": segments}).status_code == 200
    segments.reverse()
    assert client.put(path + "/transcript-review", json={"transcript_hash": value["transcript_hash"], "segments": segments}).status_code == 422


def linked_cv(db, interview):
    from app.shared.applications.models import ApplicationCV
    cv = ApplicationCV(job_id=interview.job_id, filename="fictional.pdf", file_type="pdf", size_bytes=100,
        sections=[{"location": "Page 1", "text": "Five years of Python API experience. AWS certification. I use FastAPI.\nEmail: private@example.com"}])
    db.add(cv)
    db.flush()
    interview.cv_id = cv.id
    db.commit()
    return cv


def claims_result(source):
    section = source["cv"]["sections"][0]
    answer = source["turns"][1]
    evidence = {"turn_id": answer["id"], "quote": answer["text"]}
    return {"summary": "Check unsubstantiated claims with the candidate.", "claims": [
        {"claim": "Five years of Python API experience.", "status": "unsupported", "reason": "The duration was not substantiated.",
         "cv_evidence": {"section_id": section["id"], "quote": "Five years of Python API experience."},
         "transcript_evidence": [evidence], "follow_up": "Could you describe the timeline of your API projects?"},
        {"claim": "AWS certification.", "status": "undiscussed", "reason": "Certification was not discussed.",
         "cv_evidence": {"section_id": section["id"], "quote": "AWS certification."}, "transcript_evidence": [],
         "follow_up": "Which certification did you complete?"}]}


def test_claims_require_linked_cv_and_keep_cv_and_candidate_evidence(client, db, analysis_provider):
    path, interview = completed(client, db)
    review(client, path)
    assert client.post(path + "/claims", json={"provider": "ollama", "model": "text-model"}).status_code == 409
    cv = linked_cv(db, interview)
    identifier = queue(client, path, "claims")
    source = db.get(InterviewAnalysis, identifier).source
    assert "private@example.com" not in json.dumps(source)
    analysis_provider.output = claims_result(source)
    asyncio.run(AnalysisWorker(sessionmaker(bind=db.get_bind()), analysis_provider).run_one())
    db.expire_all()
    result = db.get(InterviewAnalysis, identifier)
    assert result.status == "succeeded" and result.result["claims"][1]["status"] == "undiscussed"
    cv = db.get(type(cv), cv.id)
    cv.sections = [{"location": "Page 1", "text": "Changed CV content."}]
    db.commit()
    assert client.get(path).json()["analyses"][0]["stale"]


@pytest.mark.parametrize("invalid", ["cv-quote", "speaker", "undiscussed", "follow-up"])
def test_claim_flags_require_valid_sources_and_neutral_followups(client, db, analysis_provider, invalid):
    path, interview = completed(client, db)
    review(client, path)
    linked_cv(db, interview)
    source = db.get(InterviewAnalysis, queue(client, path, "claims")).source
    result = claims_result(source)
    item = result["claims"][0]
    if invalid == "cv-quote":
        item["cv_evidence"]["quote"] = "Invented certification"
    elif invalid == "speaker":
        item["transcript_evidence"] = [{"turn_id": source["turns"][0]["id"], "quote": source["turns"][0]["text"]}]
    elif invalid == "undiscussed":
        item["status"] = "undiscussed"
    else:
        item["follow_up"] = None
    with pytest.raises(ValueError):
        validate_output("claims", json.dumps(result), source)


def scores_result(source):
    from app.modules.analysis_reports.analysis.analysis import SCORE_DIMENSIONS
    answer = source["turns"][1]
    return {"summary": "Relevant API implementation approach.", **{key: {"score": 80, "reason": "The stated approach is relevant.",
        "evidence": [{"turn_id": answer["id"], "quote": answer["text"]}]} for key in SCORE_DIMENSIONS}}


def test_interview_scoring_has_independent_dimensions_and_transparent_overall(client, db, analysis_provider):
    path, _ = completed(client, db)
    review(client, path)
    identifier = queue(client, path, "scores")
    source = db.get(InterviewAnalysis, identifier).source
    assert "cv" not in source
    analysis_provider.output = scores_result(source)
    asyncio.run(AnalysisWorker(sessionmaker(bind=db.get_bind()), analysis_provider).run_one())
    db.expire_all()
    result = db.get(InterviewAnalysis, identifier).result
    assert result["overall_score"] == 80 and result["assessed_dimensions"] == 6 and result["score_basis"] == "interview"


def test_unassessed_dimensions_are_not_zero_and_scores_need_candidate_evidence(client, db, analysis_provider):
    path, _ = completed(client, db)
    review(client, path)
    source = db.get(InterviewAnalysis, queue(client, path, "scores")).source
    output = scores_result(source)
    output["problem_solving"] = {"score": None, "reason": "No problem-solving exercise was captured.", "evidence": []}
    result = validate_output("scores", json.dumps(output), source)
    assert result["overall_score"] is None and result["assessed_dimensions"] == 5
    output["technical_skill"]["evidence"] = []
    with pytest.raises(ValueError):
        validate_output("scores", json.dumps(output), source)


def quality_result(source):
    question, answer = source["turns"]
    q = {"turn_id": question["id"], "quote": question["text"]}
    return {"summary": "The API question was relevant, but testing could be explored further.",
        "questions": [{"question": question["text"], "value": "high", "reason": "It asks about job-related API implementation.", "evidence": [q]}],
        "coverage": [{"requirement": "Build Python APIs", "status": "explored", "evidence": [q]},
                     {"requirement": "write automated tests", "status": "unexplored", "evidence": []}],
        "interaction": [{"finding": "The interviewer invited an implementation explanation.", "evidence": [q]}],
        "improvements": [{"recommendation": "Ask for a concrete automated testing example.", "reason": "The testing job need was not probed.", "evidence": [], "job_requirement": "write automated tests"}]}


def test_quality_uses_grounded_questions_and_computes_balance(client, db, analysis_provider):
    path, _ = completed(client, db)
    review(client, path)
    identifier = queue(client, path, "quality")
    source = db.get(InterviewAnalysis, identifier).source
    analysis_provider.output = quality_result(source)
    asyncio.run(AnalysisWorker(sessionmaker(bind=db.get_bind()), analysis_provider).run_one())
    db.expire_all()
    result = db.get(InterviewAnalysis, identifier).result
    assert result["speaking_balance"]["word_count"] == {"interviewer": 6, "candidate": 6}
    assert result["speaking_balance"]["word_share"]["candidate"] == 50
    assert result["speaking_balance"]["estimated_duration_ms"]["candidate"] == 2000


@pytest.mark.parametrize("greeting", ["Hello, wonderful!", ""])
def test_quality_completes_with_limited_evidence_without_interviewer_speech(client, db, analysis_provider, greeting):
    from sqlalchemy import select
    from app.modules.analysis_reports.batches.service import review_state
    path, interview = completed(client, db, mixed=False)
    chunk = db.scalar(select(InterviewAudioChunk).where(InterviewAudioChunk.interview_id == interview.id))
    chunk.speaker = "candidate"
    chunk.result = [{"text": greeting, "start_ms": 0, "end_ms": 1000}] if greeting else []
    db.commit()
    identifier = queue(client, path, "quality")
    asyncio.run(AnalysisWorker(sessionmaker(bind=db.get_bind()), analysis_provider).run_one())
    db.expire_all()
    row = db.get(InterviewAnalysis, identifier)
    assert row.status == "succeeded" and row.progress == 100
    assert row.result["assessment_status"] == "insufficient_evidence"
    assert row.result["questions"] == []
    assert all(item["status"] == "unexplored" for item in row.result["coverage"])
    assert "Low interview evidence" in row.result["summary"]
    assert review_state(db, interview, "quality")["status"] == "analyzed"
    assert not analysis_provider.closed


def test_quality_accepts_no_substantive_questions_without_fabricating_question_evidence(client, db):
    from app.modules.analysis_reports.analysis.service import snapshot
    path, interview = completed(client, db)
    review(client, path)
    source = snapshot(db, interview, "quality")
    output = quality_result(source)
    output["questions"] = []
    value = validate_output("quality", json.dumps(output), source)
    assert value["assessment_status"] == "insufficient_evidence"


def test_splitting_mixed_turns_does_not_fabricate_individual_speaking_time():
    from app.modules.analysis_reports.analysis.analysis import speaking_balance
    source = {"turns": [{"source_id": "mixed-one", "speaker": "interviewer", "text": "Explain API testing", "start_ms": 0, "end_ms": 3000},
                        {"source_id": "mixed-one", "speaker": "candidate", "text": "আমি পরীক্ষা করি", "start_ms": 0, "end_ms": 3000}]}
    balance = speaking_balance(source)
    assert balance["estimated_duration_ms"] is None
    assert balance["word_share"] == {"interviewer": 50, "candidate": 50}


@pytest.mark.parametrize("invalid", ["interviewer", "improvement", "requirement"])
def test_quality_rejects_unsupported_recommendations_and_wrong_question_sources(client, db, analysis_provider, invalid):
    path, _ = completed(client, db)
    review(client, path)
    source = db.get(InterviewAnalysis, queue(client, path, "quality")).source
    output = quality_result(source)
    if invalid == "interviewer":
        output["questions"][0]["evidence"] = [{"turn_id": source["turns"][1]["id"], "quote": source["turns"][1]["text"]}]
    elif invalid == "improvement":
        output["improvements"][0]["job_requirement"] = None
    else:
        output["improvements"][0]["job_requirement"] = "A made-up job requirement"
    with pytest.raises(ValueError):
        validate_output("quality", json.dumps(output), source)


def test_cancel_closes_active_provider_stream(client, db, analysis_provider):
    path, _ = completed(client, db)
    review(client, path)
    identifier = queue(client, path)
    async def execute():
        analysis_provider.started, analysis_provider.finish = asyncio.Event(), asyncio.Event()
        task = asyncio.create_task(AnalysisWorker(sessionmaker(bind=db.get_bind()), analysis_provider).run_one())
        await analysis_provider.started.wait()
        assert client.post(path + "/qa/cancel").status_code == 200
        await asyncio.wait_for(task, timeout=3)
        assert analysis_provider.closed
    asyncio.run(execute())
    db.expire_all()
    assert db.get(InterviewAnalysis, identifier).status == "cancelled"


def test_analysis_sources_are_private_to_the_job_owner(client, db, analysis_provider):
    from app.shared.auth.models import User
    from app.shared.auth.security import hash_password
    path, _ = completed(client, db)
    value = review(client, path)
    queue(client, path)
    db.add(User(email="another-interviewer@example.com", full_name="Another interviewer", role="interviewer",
                password_hash=hash_password("sample-password-123")))
    db.commit()
    login(client, email="another-interviewer@example.com")
    assert client.get("/api/v1/analysis-reports/interviews").json() == []
    assert client.get(path).status_code == 404
    assert client.post(path + "/qa", json={"provider": "ollama", "model": "text-model"}).status_code == 404
    assert client.post(path + "/qa/cancel").status_code == 404
    payload = {"transcript_hash": value["transcript_hash"], "segments": [{"source_id": row["id"], "speaker": "interviewer", "text": row["text"]} for row in value["turns"]]}
    assert client.put(path + "/transcript-review", json=payload).status_code == 404


def test_graph_passes_provider_cooldown_to_retry():
    from app.integrations.ai import ProviderError
    from app.modules.analysis_reports.analysis.workflow import build_interview_analysis_graph
    class Context:
        attempts = 0
        saved = None
        retries = []
        async def progress(self, *args):
            pass
        async def generate(self):
            self.attempts += 1
            if self.attempts == 1:
                raise ProviderError("rate_limit", "Synthetic cooldown", retryable=True, retry_after=3)
            return "result"
        def validate(self, output):
            return {"validated": True}
        async def retry(self, attempt, retry_after):
            self.retries.append((attempt, retry_after))
        async def save(self, result):
            self.saved = result
        async def fail(self, error):
            raise AssertionError(error)
    context = Context()
    asyncio.run(build_interview_analysis_graph(context).ainvoke({"attempt": 0, "max_attempts": 2}))
    assert context.attempts == 2 and context.retries == [(1, 3)] and context.saved == {"validated": True}


def test_excessive_provider_cooldown_does_not_retry_early(client, db, analysis_provider):
    from app.modules.analysis_reports.analysis.worker import AnalysisContext, AnalysisStopped
    path, _ = completed(client, db)
    review(client, path)
    identifier = queue(client, path)
    row = db.get(InterviewAnalysis, identifier)
    context = AnalysisContext(sessionmaker(bind=db.get_bind()), analysis_provider, {"id": identifier, "run_id": row.run_id})
    with pytest.raises(AnalysisStopped):
        asyncio.run(context.retry(1, 10000))
    db.expire_all()
    assert db.get(InterviewAnalysis, identifier).status == "failed"
    assert "cooldown" in db.get(InterviewAnalysis, identifier).error_message


def test_changed_labelled_transcript_uses_current_turns_without_manual_review(client, db):
    path, interview = completed(client, db, mixed=False)
    review(client, path)
    assert not client.get(path).json()["review_required"]
    from sqlalchemy import select
    chunk = db.scalar(select(InterviewAudioChunk).where(InterviewAudioChunk.interview_id == interview.id))
    chunk.result = [{"text": "Updated saved transcript.", "start_ms": 0, "end_ms": 1000}]
    db.commit()
    value = client.get(path).json()
    assert not value["review_required"] and value["review"] is None
