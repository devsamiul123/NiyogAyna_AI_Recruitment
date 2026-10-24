import asyncio
from copy import deepcopy
import json
import pytest
from sqlalchemy.orm import sessionmaker
from app.modules.analysis_reports.analysis.analysis import validate_output
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.worker import AnalysisWorker
from test_interview_analysis import analysis_provider, completed, qa_result, queue, review

DIMENSIONS = ["relevance", "accuracy", "completeness", "clarity"]


def source():
    return {"job": {"title": "Developer", "description": "Build APIs. Write automated tests.", "requirements": ""}, "turns": [
        {"id": "q1", "speaker": "interviewer", "text": "How do you build APIs?"},
        {"id": "a1", "speaker": "candidate", "text": "I use FastAPI with validation."},
        {"id": "q2", "speaker": "interviewer", "text": "How do you test?"},
        {"id": "a2", "speaker": "candidate", "text": "I write integration tests."}
    ]}


def output():
    turns = source()["turns"]
    pairs = []
    for index in [0, 2]:
        q, a = turns[index:index + 2]
        citation = {"turn_id": a["id"], "quote": a["text"]}
        pairs.append({"question": q["text"], "question_evidence": [{"turn_id": q["id"], "quote": q["text"]}],
                      "answer": a["text"], "answer_evidence": [citation],
                      **{key: {"score": 75, "reason": "A relevant answer.", "evidence": [dict(citation)]} for key in DIMENSIONS}})
    return {"summary": "API development and testing discussed.", "pairs": pairs, "coverage": []}


def validate(value, supplied=None):
    return validate_output("qa", json.dumps(value), supplied or source())


def test_partial_bad_citations_and_paraphrased_coverage_do_not_reject_valid_pairs():
    value = output()
    value["pairs"][0]["accuracy"]["evidence"] = [{"turn_id": "a1", "quote": "invented claim"}]
    value["coverage"] = [{"requirement": "Excellent database design", "status": "explored", "evidence": []}]
    result = validate(value)
    assert len(result["pairs"]) == 2
    assert result["pairs"][0]["accuracy"]["score"] is None
    assert result["pairs"][0]["clarity"]["score"] == 75
    assert all(item["status"] == "unexplored" for item in result["coverage"])
    assert result["warnings"]


def test_ratings_can_reuse_their_grounded_answer_without_repeating_quotes():
    value = output()
    for rating in value["pairs"][0].values():
        if isinstance(rating, dict) and "score" in rating:
            rating.pop("evidence")
    result = validate(value)
    for dimension in DIMENSIONS:
        assert result["pairs"][0][dimension]["score"] == 75
        assert result["pairs"][0][dimension]["evidence"] == result["pairs"][0]["answer_evidence"]


def test_other_answer_and_wrong_speaker_cannot_support_a_rating():
    value = output()
    value["pairs"][0]["accuracy"]["evidence"] = [{"turn_id": "a2", "quote": source()["turns"][3]["text"]}]
    value["pairs"][0]["clarity"]["evidence"] = value["pairs"][0]["question_evidence"]
    result = validate(value)
    assert result["pairs"][0]["accuracy"]["score"] is None
    assert result["pairs"][0]["clarity"]["score"] is None
    assert result["pairs"][1]["accuracy"]["score"] == 75


def test_reversed_pairs_and_coverage_status_are_repaired_locally():
    value = output()
    value["pairs"].reverse()
    value["coverage"] = [{"requirement": "Build APIs", "status": "unexplored", "evidence": value["pairs"][1]["answer_evidence"]},
                         {"requirement": "Write automated tests", "status": "explored", "evidence": []}]
    result = validate(value)
    assert [pair["question_evidence"][0]["turn_id"] for pair in result["pairs"]] == ["q1", "q2"]
    assert [row["status"] for row in result["coverage"]] == ["explored", "unexplored"]


def test_early_answers_are_omitted_and_returning_followups_can_interleave_pairs():
    value = output()
    early = deepcopy(value["pairs"][1])
    early["answer_evidence"] = value["pairs"][0]["answer_evidence"]
    value["pairs"][1] = early
    assert validate(value)["pairs"][1]["answer"] is None
    supplied = source()
    supplied["turns"] += [{"id": "q3", "speaker": "interviewer", "text": "How is API validation handled?"},
                          {"id": "a3", "speaker": "candidate", "text": "I validate request schemas."}]
    value = output()
    value["pairs"][0]["follow_ups"] = [{"question": "Validation?", "question_evidence": [{"turn_id": "q3", "quote": supplied["turns"][4]["text"]}],
                                       "answer_evidence": [{"turn_id": "a3", "quote": supplied["turns"][5]["text"]}]}]
    assert len(validate(value, supplied)["pairs"][0]["follow_ups"]) == 1


def test_ambiguous_references_are_omitted_and_all_fabricated_evidence_still_fails():
    value = output()
    supplied = source()
    supplied["turns"].append({"id": "a3", "speaker": "candidate", "text": supplied["turns"][1]["text"]})
    value["pairs"][0]["answer_evidence"][0]["turn_id"] = "missing"
    result = validate(value, supplied)
    assert result["pairs"][0]["answer"] is None
    with pytest.raises(ValueError):
        validate({"pairs": [{"question_evidence": [{"quote": "entirely fabricated"}]}]})


def test_worker_saves_partially_grounded_response_in_one_attempt(client, db, analysis_provider):
    path, interview = completed(client, db)
    review(client, path)
    identifier = queue(client, path)
    row = db.get(InterviewAnalysis, identifier)
    value = json.loads(json.dumps(qa_result(row.source)))
    value["pairs"][0]["accuracy"]["evidence"] = [{"turn_id": "missing", "quote": "not present"}]
    value["coverage"][0]["requirement"] = "Paraphrased API requirement"
    calls = []
    async def generate(*args, **kwargs):
        calls.append(True)
        yield json.dumps(value)
    analysis_provider.stream_text = generate
    asyncio.run(AnalysisWorker(sessionmaker(bind=db.get_bind()), analysis_provider).run_one())
    db.expire_all()
    saved = db.get(InterviewAnalysis, identifier)
    assert saved.status == "succeeded" and saved.attempts == 1 and len(calls) == 1
    assert saved.result["pairs"][0]["accuracy"]["score"] is None
    assert saved.result["pairs"][0]["clarity"]["score"] == 80
    assert saved.result["warnings"]
