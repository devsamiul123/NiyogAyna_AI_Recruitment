import asyncio
import json
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import sessionmaker
from app.core.config import get_settings
from app.integrations.ai import get_providers
from app.main import app
from app.shared.applications.models import ApplicationCV
from app.modules.cv_workspace.screening.analysis import validate_score
from app.modules.cv_workspace.screening.models import (
    CVVectorDocument,
    CVVectorChunk,
    SemanticSearch,
    SemanticMatch,
    ScoringBatch,
    ScoringItem,
)
from app.modules.cv_workspace.screening.worker import ScreeningWorker
from test_cvs import upload
from test_documents import pdf
from test_foundation import make_job
from test_auth import login

WEIGHTS = {"technical_skills": 50, "relevant_experience": 30, "qualifications": 20}


class FakeEmbeddings:
    calls = 0

    async def signature(self):
        return "test-signature"

    async def embed(self, texts, query=False):
        self.calls += len(texts)

        def vector(text):
            values = [1, 0, 0] if query or "Python" in text else [0.6, 0.8, 0] if "Java" in text else [0, 0, 1]
            return values + [0] * 765

        return [vector(text) for text in texts]


class FakeScorer:
    async def models(self, provider, refresh=False):
        return [{"id": "test-model"}, {"id": "second-model"}]

    async def stream_text(self, provider, model, prompt, **kwargs):
        if "CONTACT EVIDENCE:\n" in prompt:
            text = prompt.split("CONTACT EVIDENCE:\n", 1)[1]
            name = "Alex Match" if "Alex Match" in text else "Morgan Close"
            yield json.dumps(
                {
                    "name": name,
                    "email": "alex@example.invalid" if name == "Alex Match" else "morgan@example.invalid",
                    "phone": None,
                    "address": None,
                }
            )
        elif "CV JOB EVIDENCE:\n" in prompt:
            sections = json.loads(prompt.split("CV JOB EVIDENCE:\n", 1)[1])
            quote = (
                "Python SQL engineering for five years. BSc Computer Science."
                if "Python" in str(sections)
                else "Java software engineering for two years. BSc Computer Science."
            )
            data = {}
            for key in WEIGHTS:
                data.update(
                    {
                        key + "_score": 80 if "Python" in quote else 60,
                        key + "_reason": "Evidence supports the approved job requirements.",
                        key + "_evidence": quote,
                    }
                )
            data.update(exceptional_highlight="Relevant software engineering experience.", exceptional_evidence=quote)
            yield json.dumps(data)
        else:
            yield json.dumps(
                {
                    "personal_info": None,
                    "skills": "Software engineering",
                    "education": "BSc Computer Science",
                    "experience": "Engineering experience",
                    "projects": None,
                    "certifications": None,
                    "extracurricular": None,
                    "others": None,
                }
            )


@pytest.fixture
def scoring_provider():
    scorer = FakeScorer()
    app.dependency_overrides[get_providers] = lambda: scorer
    yield scorer
    app.dependency_overrides.pop(get_providers, None)


def setup_job(client, db):
    job = make_job(client, "Python Engineer")
    path = "/api/v1/jobs/" + job["id"]
    assert (
        client.patch(
            path,
            json={
                "base_version": 1,
                "title": "Python Engineer",
                "description": "## Requirements\nPython and SQL software engineering experience.",
            },
        ).status_code
        == 200
    )
    assert client.put(path + "/weights", json={"base_version": 2, "score_weights": WEIGHTS}).status_code == 200
    assert client.post(path + "/approve", json={"base_version": 3}).status_code == 200
    sources = [
        ("match.pdf", "Alex Match\nalex@example.invalid\nPython SQL engineering for five years. BSc Computer Science."),
        (
            "close.pdf",
            "Morgan Close\nmorgan@example.invalid\nJava software engineering for two years. BSc Computer Science.",
        ),
        ("unmatched.pdf", "Fictional Bakery Applicant\nBaking food and preparing cakes at a local bakery."),
    ]
    ids = []
    for filename, text in sources:
        response = upload(client, job["id"], [("files", (filename, pdf(filename), "application/pdf"))])
        assert response.status_code == 201, response.text
        result = response.json()
        cv = db.get(ApplicationCV, UUID(result["results"][0]["cv_id"]))
        cv.sections = [{"location": "Page 1", "text": text, "method": "text"}]
        cv.text_status, cv.status, cv.stage, cv.screening_revision = "ready", "text_ready", "complete", 1
        ids.append(cv.id)
        db.commit()
    return job["id"], ids


def worker(db, scorer, embedder=None):
    return ScreeningWorker(
        sessionmaker(bind=db.get_bind(), expire_on_commit=False),
        embedder or FakeEmbeddings(),
        scorer,
        get_settings().model_copy(update={"ai_retry_base_seconds": 0.01}),
    )


async def drain(processor):
    for _ in range(50):
        if not await processor.run_one():
            return
    raise AssertionError("Screening queue did not drain")


def search(client, db, job_id, scorer, embedder=None):
    response = client.post(f"/api/v1/cv-workspace/screening/jobs/{job_id}/search", json={})
    assert response.status_code == 202, response.text
    asyncio.run(drain(worker(db, scorer, embedder)))
    return client.get(f"/api/v1/cv-workspace/screening/jobs/{job_id}").json()


def score_payload(search_id, ids, **extra):
    return {
        "search_id": search_id,
        "cv_ids": [str(id) for id in ids],
        "provider": "ollama",
        "model": "test-model",
        **extra,
    }


def test_semantic_search_has_evidence_and_excludes_unmatched_scoring(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    assert workspace["search"]["counts"] == {
        "matching": 1,
        "close": 1,
        "unmatched": 1,
        "queued": 0,
        "running": 0,
        "failed": 0,
        "cancelled": 0,
    }
    assert all(item["coverage"] for item in workspace["matches"])
    assert set(workspace["eligible_ids"]) == {str(ids[0]), str(ids[1])}
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    assert client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids)).status_code == 409
    assert db.scalar(select(func.count()).select_from(ScoringBatch)) == 0
    assert client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:2])).status_code == 202
    asyncio.run(drain(worker(db, scoring_provider)))
    ranking = client.get(prefix + "/ranking").json()
    assert ranking["scored_total"] == 2 and ranking["email_available"] == 2
    assert [row["rank"] for row in ranking["candidates"]] == [1, 2]
    assert [row["result"]["total_score"] for row in ranking["candidates"]] == [80, 60]
    assert all(row["contact"]["name"] and row["contact"]["email"] for row in ranking["candidates"])
    assert all("profile" not in row["result"] for row in ranking["candidates"])
    detail = client.get(prefix + "/results/" + ranking["candidates"][0]["id"]).json()
    assert detail["result"]["profile"]["skills"] and detail["sections"] and detail["result"]["exceptional_evidence"]
    assert client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:2])).status_code == 409


def test_index_reuse_new_cvs_snapshot_and_changed_sources(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    embedder = FakeEmbeddings()
    search(client, db, job_id, scoring_provider, embedder)
    first_calls = embedder.calls
    assert client.post(f"/api/v1/cv-workspace/screening/jobs/{job_id}/search", json={}).status_code == 409
    assert (
        client.patch(
            "/api/v1/jobs/" + job_id,
            json={
                "base_version": 3,
                "title": "Updated Python Engineer",
                "description": "## Requirements\nPython and SQL software engineering experience.",
            },
        ).status_code
        == 200
    )
    assert client.post("/api/v1/jobs/" + job_id + "/approve", json={"base_version": 4}).status_code == 200
    second = search(client, db, job_id, scoring_provider, embedder)
    assert embedder.calls - first_calls == 1
    assert db.scalar(select(func.count()).select_from(CVVectorDocument)) == 3
    cv = db.get(ApplicationCV, ids[0])
    db.refresh(cv)
    cv.screening_revision += 1
    db.commit()
    workspace = client.get(f"/api/v1/cv-workspace/screening/jobs/{job_id}").json()
    assert next(item for item in workspace["matches"] if item["cv_id"] == str(ids[0]))["stale"]
    assert (
        client.post(
            f"/api/v1/cv-workspace/screening/jobs/{job_id}/score", json=score_payload(second["search"]["id"], [ids[0]])
        ).status_code
        == 409
    )


def test_job_changes_invalidate_results_and_keep_old_scores_private(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    assert client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:1])).status_code == 202
    asyncio.run(drain(worker(db, scoring_provider)))
    assert (
        client.patch(
            "/api/v1/jobs/" + job_id,
            json={
                "base_version": 3,
                "title": "Changed role",
                "description": "Different requirements for a different job.",
            },
        ).status_code
        == 200
    )
    assert client.get(prefix).json()["search"]["stale"]
    assert client.get(prefix + "/ranking").json()["scored_total"] == 0
    assert client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:1])).status_code == 409


def test_contact_review_export_and_cross_role_privacy(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:1]))
    asyncio.run(drain(worker(db, scoring_provider)))
    assert (
        client.patch(
            prefix + f"/files/{ids[0]}/contact",
            json={"name": "=Unsafe spreadsheet name", "email": "reviewed@example.invalid"},
        ).status_code
        == 200
    )
    exported = client.get(prefix + "/ranking/export")
    assert exported.status_code == 200 and "'=Unsafe" in exported.text and "reviewed@example.invalid" in exported.text
    for email in ["bad", "person@example.com\nBCC: other@example.com"]:
        assert client.patch(prefix + f"/files/{ids[0]}/contact", json={"email": email}).status_code == 422
    login(client, "candidate")
    assert client.get(prefix + "/ranking").status_code == 403
    assert client.get(prefix + "/ranking/export").status_code == 403
    assert client.patch(prefix + f"/files/{ids[0]}/contact", json={"email": "x@example.invalid"}).status_code == 403


def test_delete_job_cascades_vectors_matches_scores_and_late_work(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:1]))
    processor = worker(db, scoring_provider)
    state = processor.claim_score()
    assert client.request("DELETE", "/api/v1/jobs/" + job_id, json={"base_version": 3}).status_code == 204
    processor.finish_score(state, result={"late": True}, contact={})
    for model in [CVVectorDocument, CVVectorChunk, SemanticSearch, SemanticMatch, ScoringBatch, ScoringItem]:
        assert db.scalar(select(func.count()).select_from(model)) == 0


def test_unapproved_search_bad_thresholds_and_ownership(client, db, scoring_provider):
    job = make_job(client)
    prefix = "/api/v1/cv-workspace/screening/jobs/" + job["id"]
    assert client.post(prefix + "/search", json={}).status_code == 409
    assert client.post(prefix + "/search", json={"match_threshold": 0.4, "close_threshold": 0.6}).status_code == 422
    assert client.get(f"/api/v1/cv-workspace/screening/jobs/{uuid4()}").status_code == 404
    assert client.get(prefix + f"/ranking?cohort={uuid4()}").status_code == 404


def test_scoring_requires_original_evidence_and_weighted_math():
    data = {"exceptional_highlight": None, "exceptional_evidence": None}
    for key, score in zip(WEIGHTS, [90, 70, 50]):
        data.update(
            {key + "_score": score, key + "_reason": "Explicit requirement evidence.", key + "_evidence": "Python SQL"}
        )
    result = validate_score(json.dumps(data), [{"location": "Page 1", "text": "Python SQL"}], WEIGHTS)
    assert result["total_score"] == 76
    data["technical_skills_evidence"] = "Invented claim"
    with pytest.raises(ValueError):
        validate_score(json.dumps(data), [{"location": "Page 1", "text": "Python SQL"}], WEIGHTS)


def test_cancel_search_and_score_batch_preserve_completed_data(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    run = client.post(prefix + "/search", json={}).json()
    assert client.post(prefix + "/search/" + run["id"] + "/cancel").status_code == 200
    assert asyncio.run(worker(db, scoring_provider).run_one()) is False
    workspace = search(client, db, job_id, scoring_provider)
    batch = client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:2])).json()
    processor = worker(db, scoring_provider)
    asyncio.run(processor.score_one())
    assert client.post(prefix + "/batches/" + batch["id"] + "/cancel").status_code == 200
    assert client.get(prefix + "/ranking").json()["scored_total"] == 1


def test_scoring_failure_budget_recovery_and_private_errors(client, db, scoring_provider, processing_policy):
    processing_policy(max_attempts=2)
    from app.integrations.ai import ProviderError

    job_id, ids = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"

    class Failing(FakeScorer):
        calls = 0

        async def stream_text(self, *args, **kwargs):
            self.calls += 1
            raise ProviderError("rate_limit", "PRIVATE CV BODY", True, 0.1)
            yield ""

    batch = client.post(
        prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:1])
    ).json()
    provider = Failing()
    processor = worker(db, provider)
    asyncio.run(drain(processor))
    row = client.get(prefix + "/batches").json()[0]
    assert row["status"] == "failed" and row["items"][0]["attempts"] == 2
    assert provider.calls == 2 and "PRIVATE" not in row["items"][0]["error_message"]
    retry = client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:1]))
    assert retry.status_code == 202
    state = processor.claim_score()
    processor.score_progress(state, "scoring", True)
    processor.recover()
    row = next(row for row in client.get(prefix + "/batches").json() if row["id"] == retry.json()["id"])
    assert row["items"][0]["attempts"] == 1 and row["items"][0]["status"] == "queued"
    asyncio.run(drain(worker(db, scoring_provider)))
    assert client.get(prefix + "/ranking").json()["scored_total"] == 1


def test_models_have_separate_cohorts_and_equal_scores_share_rank(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    first = client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:2])).json()
    asyncio.run(drain(worker(db, scoring_provider)))
    second = client.post(
        prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:1], model="second-model")
    ).json()
    asyncio.run(drain(worker(db, scoring_provider)))
    assert client.get(prefix + "/ranking").json()["scored_total"] == 1
    rows = client.get(prefix + "/ranking?cohort=" + first["id"]).json()
    assert rows["scored_total"] == 2 and rows["cohort"]["model"] == "test-model"
    items = db.scalars(select(ScoringItem).where(ScoringItem.batch_id == UUID(first["id"]))).all()
    for item in items:
        item.result = {**item.result, "total_score": 80}
    db.commit()
    assert [row["rank"] for row in client.get(prefix + "/ranking?cohort=" + first["id"]).json()["candidates"]] == [1, 1]


def test_late_model_completion_cannot_overwrite_cancelled_batch(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    batch = client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:1])).json()
    processor = worker(db, scoring_provider)
    state = processor.claim_score()
    result, contact = asyncio.run(processor.analyze_score(state))
    assert client.post(prefix + "/batches/" + batch["id"] + "/cancel").status_code == 200
    processor.finish_score(state, result=result, contact=contact)
    assert client.get(prefix + "/ranking").json()["scored_total"] == 0
    db.expire_all()
    assert db.get(ApplicationCV, ids[0]).screening_contact is None


def test_oversized_cv_does_not_block_next_semantic_candidate(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    cv = db.get(ApplicationCV, ids[0])
    cv.sections = [{"location": "Page 1", "text": "Python " * 12000, "method": "text"}]
    db.commit()
    workspace = search(client, db, job_id, scoring_provider)
    assert workspace["search"]["status"] == "completed_with_errors"
    assert workspace["search"]["counts"]["failed"] == 1 and workspace["search"]["counts"]["close"] == 1
    assert str(ids[0]) not in workspace["eligible_ids"]


def test_contact_output_never_invents_identity_and_scoring_omits_contacts():
    from app.modules.cv_workspace.screening.analysis import extract_contact, scoring_sections

    class Invented(FakeScorer):
        async def stream_text(self, *args, **kwargs):
            yield json.dumps(
                {
                    "name": "Invented Person",
                    "email": "wrong@example.invalid",
                    "phone": "12345",
                    "address": "Invented Address",
                }
            )

    sections = [
        {
            "location": "Page 1",
            "text": "Actual Person\nactual@example.invalid\nGender: protected value\nPython SQL engineering.",
            "method": "text",
        }
    ]
    contact = asyncio.run(extract_contact(Invented(), "ollama", "test-model", sections, {}, 30))
    assert contact["name"] is None and contact["email"] == "actual@example.invalid" and contact["phone"] is None
    filtered = scoring_sections(sections, {"name": "Actual Person"}, {})
    assert (
        "Actual Person" not in str(filtered)
        and "actual@" not in str(filtered)
        and "protected value" not in str(filtered)
    )
    assert "Python SQL" in str(filtered)


def test_another_interviewer_cannot_access_screening_contacts_or_scores(client, db, scoring_provider):
    from app.shared.auth.models import User
    from app.shared.auth.security import hash_password

    job_id, ids = setup_job(client, db)
    db.add(
        User(
            email="another@example.com",
            full_name="Other interviewer",
            role="interviewer",
            password_hash=hash_password("sample-password-123"),
        )
    )
    db.commit()
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": "another@example.com", "password": "sample-password-123"}
        ).status_code
        == 200
    )
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    assert client.get(prefix).status_code == 404
    assert client.get(prefix + "/ranking").status_code == 404
    assert client.post(prefix + "/search", json={}).status_code == 404
    assert client.patch(prefix + f"/files/{ids[0]}/contact", json={"name": "Other"}).status_code == 404


def test_new_cv_analysis_invalidates_semantic_matches(client, db, scoring_provider):
    from app.modules.cv_workspace.collection.worker import CVWorker

    job_id, ids = setup_job(client, db)
    search(client, db, job_id, scoring_provider)
    response = client.post(
        f"/api/v1/cv-workspace/jobs/{job_id}/analyze",
        json={"provider": "ollama", "model": "test-model", "cv_ids": [str(ids[0])]},
    )
    assert response.status_code == 202, response.text
    processor = CVWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), scoring_provider, get_settings())
    asyncio.run(drain(processor))
    db.expire_all()
    assert db.get(ApplicationCV, ids[0]).screening_revision == 2
    workspace = client.get(f"/api/v1/cv-workspace/screening/jobs/{job_id}").json()
    assert str(ids[0]) not in workspace["eligible_ids"]


def test_populated_screening_migration_blocks_destructive_downgrade(client, db, scoring_provider):
    from alembic import command
    from alembic.config import Config

    job_id, ids = setup_job(client, db)
    search(client, db, job_id, scoring_provider)
    with pytest.raises(RuntimeError, match="screening data"):
        command.downgrade(Config("alembic.ini"), "0014_cv_processing_phases")
    command.upgrade(Config("alembic.ini"), "head")
    response = client.get(f"/api/v1/cv-workspace/screening/jobs/{job_id}")
    assert response.status_code == 200, response.text
    assert response.json()["search"]["status"] == "completed"


def test_embedding_model_signature_prefix_dimensions_and_private_errors():
    import httpx
    from app.modules.cv_workspace.screening.embeddings import Embeddings, EmbeddingError

    requests = []
    vector = [1.0] + [0.0] * 767

    def respond(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "nomic-embed-text:latest", "digest": "digest-a"}]})
        body = json.loads(request.content)
        requests.append(body)
        return httpx.Response(200, json={"embeddings": [vector for _ in body["input"]]})

    async def verify():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            embeddings = Embeddings(client)
            assert len(await embeddings.signature()) == 64
            assert await embeddings.embed(["Python"], query=True) == [vector]
            await embeddings.embed(["CV content"])
        assert requests[0]["input"] == ["search_query: Python"] and requests[1]["input"] == [
            "search_document: CV content"
        ]
        assert requests[0]["truncate"] is False
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"embeddings": [[1, 2, 3]]}))
        ) as client:
            with pytest.raises(EmbeddingError, match="768-dimensional"):
                await Embeddings(client).embed(["CV content"])
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: httpx.Response(500, text="PRIVATE PROVIDER BODY"))
        ) as client:
            with pytest.raises(EmbeddingError) as error:
                await Embeddings(client).embed(["CV content"])
            assert "PRIVATE" not in str(error.value)

    asyncio.run(verify())


def test_admin_account_cleanup_removes_screening_and_preserves_other_users(client, db, scoring_provider):
    from app.shared.auth.models import User
    from app.shared.auth.security import hash_password

    job_id, ids = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    client.post(f"/api/v1/cv-workspace/screening/jobs/{job_id}/score", json=score_payload(workspace["search"]["id"], ids[:1]))
    asyncio.run(drain(worker(db, scoring_provider)))
    owner_id = db.scalar(select(User.id).where(User.role == "interviewer"))
    candidate_id = db.scalar(select(User.id).where(User.role == "candidate"))
    db.add(
        User(
            email="admin@example.com",
            full_name="Admin",
            role="admin",
            password_hash=hash_password("sample-password-123"),
        )
    )
    db.commit()
    assert login(client, "admin").status_code == 200
    assert client.delete(f"/api/v1/admin/users/{owner_id}").status_code == 204
    db.expire_all()
    for model in [CVVectorDocument, CVVectorChunk, SemanticSearch, SemanticMatch, ScoringBatch, ScoringItem]:
        assert db.scalar(select(func.count()).select_from(model)) == 0
    assert db.get(User, candidate_id)


def test_cancellation_closes_active_model_stream_and_next_batch_runs(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    first = client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:1])).json()
    assert client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[1:2])).status_code == 202

    class Slow(FakeScorer):
        closed = False

        async def stream_text(self, *args, **kwargs):
            self.started.set()
            try:
                await asyncio.Event().wait()
                yield ""
            finally:
                self.closed = True

    async def verify():
        provider = Slow()
        provider.started = asyncio.Event()
        processor = worker(db, provider)
        task = asyncio.create_task(processor.score_one())
        await asyncio.wait_for(provider.started.wait(), 3)
        response = await asyncio.to_thread(client.post, prefix + "/batches/" + first["id"] + "/cancel")
        assert response.status_code == 200
        await asyncio.wait_for(task, 3)
        assert provider.closed
        await drain(worker(db, scoring_provider))

    asyncio.run(verify())
    assert client.get(prefix + "/ranking").json()["scored_total"] == 1


def test_single_semantic_batches_preserve_other_cvs_and_use_only_job_query(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    assert client.post(prefix + "/search", json={"focus": "custom query"}).status_code == 422
    first = client.post(prefix + "/search", json={"cv_ids": [str(ids[0])]}).json()
    assert first["total"] == 1 and first["focus"] == ""
    assert first["requirements"] == ["Python and SQL software engineering experience."]
    assert client.post(prefix + "/search", json={"cv_ids": [str(ids[0])]}).status_code == 409
    second = client.post(prefix + "/search", json={}).json()
    assert second["total"] == 2
    assert len(client.get(prefix).json()["active_searches"]) == 2
    asyncio.run(drain(worker(db, scoring_provider)))
    workspace = client.get(prefix).json()
    assert len(workspace["matches"]) == 3 and len(workspace["eligible_ids"]) == 2
    assert workspace["waiting_semantic"] == 0
    assert client.post(prefix + "/search", json={"cv_ids": [str(ids[0])]}).status_code == 409
    assert client.get(prefix + f"/files/{ids[0]}/match").json()["coverage"]


def test_single_semantic_cancel_skips_cv_and_completes_rest(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    run = client.post(prefix + "/search", json={}).json()
    item = db.scalar(
        select(SemanticMatch).where(SemanticMatch.search_id == UUID(run["id"]), SemanticMatch.cv_id == ids[0])
    )
    assert client.post(prefix + f"/search/{run['id']}/items/{item.id}/cancel").status_code == 200
    asyncio.run(drain(worker(db, scoring_provider)))
    workspace = client.get(prefix).json()
    assert workspace["search"]["counts"]["cancelled"] == 1
    assert workspace["waiting_semantic"] == 1 and len(workspace["matches"]) == 2
    assert client.post(prefix + "/search", json={"cv_ids": [str(ids[0])]}).status_code == 202
    asyncio.run(drain(worker(db, scoring_provider)))
    assert len(client.get(prefix).json()["matches"]) == 3


def test_shortlist_contains_only_eligible_unscored_cvs_and_completed_scores_move(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    workspace = search(client, db, job_id, scoring_provider)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    assert {row["cv_id"] for row in client.get(prefix + "/shortlist").json()["candidates"]} == {
        str(ids[0]),
        str(ids[1]),
    }
    assert client.post(prefix + "/score", json=score_payload(workspace["search"]["id"], ids[:1])).status_code == 202
    assert client.get(prefix + "/shortlist").json()["total"] == 1
    asyncio.run(drain(worker(db, scoring_provider)))
    assert client.get(prefix + "/ranking").json()["scored_total"] == 1
    assert client.get(prefix + "/shortlist").json()["candidates"][0]["cv_id"] == str(ids[1])
    assert str(ids[0]) not in client.get(prefix).json()["scorable_ids"]
    assert client.get(prefix + "/shortlist?offset=1&limit=1").json()["candidates"] == []


def test_later_semantic_batch_does_not_invalidate_another_cv_scoring(client, db, scoring_provider):
    job_id, ids = setup_job(client, db)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"
    first = client.post(prefix + "/search", json={"cv_ids": [str(ids[0])]}).json()
    asyncio.run(drain(worker(db, scoring_provider)))
    assert client.post(prefix + "/score", json=score_payload(first["id"], ids[:1])).status_code == 202
    assert client.post(prefix + "/search", json={"cv_ids": [str(ids[1])]}).status_code == 202
    processor = worker(db, scoring_provider)
    asyncio.run(processor.search_one())
    asyncio.run(processor.search_one())
    asyncio.run(processor.score_one())
    assert client.get(prefix + "/ranking").json()["scored_total"] == 1
    assert client.get(prefix + "/shortlist").json()["total"] == 1


def test_semantic_failed_batch_retry_preserves_completed_matches(client, db, scoring_provider):
    from app.modules.cv_workspace.screening.embeddings import EmbeddingError

    job_id, ids = setup_job(client, db)
    prefix = f"/api/v1/cv-workspace/screening/jobs/{job_id}"

    class Failing(FakeEmbeddings):
        async def embed(self, texts, query=False):
            if not query and any("Python" in text for text in texts):
                raise EmbeddingError("Embedding service could not process this CV")
            return await super().embed(texts, query=query)

    workspace = search(client, db, job_id, scoring_provider, Failing())
    assert workspace["semantic_failed"] == 1
    assert client.post(prefix + "/search", json={}).status_code == 409
    response = client.post(prefix + "/search", json={"retry_failed": True})
    assert response.status_code == 202 and response.json()["total"] == 1
    asyncio.run(drain(worker(db, scoring_provider)))
    workspace = client.get(prefix).json()
    assert workspace["semantic_failed"] == 0 and len(workspace["matches"]) == 3
