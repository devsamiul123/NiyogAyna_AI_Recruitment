import asyncio
import json
from uuid import UUID
from pathlib import Path
import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker
from app.core.config import get_settings
from app.integrations.publishing import PostingPlatforms, PublishingError, bluesky_identifier, record_key
from app.modules.applications.models import ApplicationCV, CVFileCleanup, JobApplication
from app.modules.applications.service import cv_path
from app.modules.applications.worker import ApplicationWorker
from app.modules.auth.models import User
from app.modules.auth.security import hash_password
from app.modules.jobs.models import Job
from app.modules.publishing.models import JobPosting, PostingCleanup
from app.modules.publishing.worker import PostingWorker
from app.modules.publishing.service import blogger_content
from test_auth import login
from test_documents import pdf
from test_foundation import make_job

WEIGHTS = {"technical_skills": 50, "relevant_experience": 30, "qualifications": 20}


@pytest.fixture
def posting_settings(monkeypatch):
    for key, value in {"APPLICATION_BASE_URL": "https://careers.example.test", "BLUESKY_IDENTIFIER": "synthetic.bsky.social",
                       "BLUESKY_APP_PASSWORD": "synthetic-app-password", "BLOGGER_BLOG_ID": "123",
                       "BLOGGER_CLIENT_ID": "synthetic-client", "BLOGGER_CLIENT_SECRET": "synthetic-secret",
                       "BLOGGER_REFRESH_TOKEN": "synthetic-refresh"}.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    return get_settings()


def open_role(client):
    job = make_job(client)
    prefix = "/api/v1/jobs/" + job["id"]
    assert client.put(prefix + "/weights", json={"base_version": 1, "score_weights": WEIGHTS}).status_code == 200
    assert client.post(prefix + "/approve", json={"base_version": 2}).status_code == 200
    assert client.put(prefix + "/intake", json={"base_version": 2, "status": "open"}).status_code == 200
    return job["id"], prefix


def start_post(client, prefix, platform="blogger"):
    result = client.post(prefix + "/publish", json={"base_version": 2, "platform": platform})
    assert result.status_code == 202, result.text
    return result.json()


def sessions(db):
    return sessionmaker(bind=db.get_bind(), expire_on_commit=False)


def test_platform_previews_full_blogger_short_bluesky_and_canonical_link(client, db, posting_settings):
    job_id, prefix = open_role(client)
    target = db.get(Job, UUID(job_id))
    target.title = "বাংলা Developer " * 13
    target.description = "## Responsibilities\nFull duties.\n\n## Qualifications\nEvery qualification. <script>unsafe</script>"
    target.jd_details = {"missing_information": [{"message": "PRIVATE RECOMMENDATION"}], "sources": [{"text": "PRIVATE EVIDENCE"}]}
    db.commit()
    blogger = client.get(prefix + "/posting-preview?platform=blogger", headers={"Host": "untrusted.invalid"}).json()
    assert target.description in blogger["text"]
    assert blogger["text"].endswith("https://careers.example.test/apply?job=" + job_id)
    assert "PRIVATE" not in blogger["text"] and blogger["configured"]
    bluesky = client.get(prefix + "/posting-preview?platform=bluesky").json()
    assert len(bluesky["text"]) <= 300 and bluesky["text"].endswith(bluesky["application_url"])
    assert "Full duties" not in bluesky["text"]
    assert client.get(prefix + "/posting-preview?platform=unsupported").status_code == 422


def test_publication_requires_current_approval_open_intake_and_configuration(client, monkeypatch):
    job = make_job(client)
    prefix = "/api/v1/jobs/" + job["id"]
    assert client.post(prefix + "/publish", json={"base_version": 1, "platform": "blogger"}).status_code == 409
    assert client.put(prefix + "/weights", json={"base_version": 1, "score_weights": WEIGHTS}).status_code == 200
    assert client.post(prefix + "/approve", json={"base_version": 2}).status_code == 200
    assert client.post(prefix + "/publish", json={"base_version": 2, "platform": "blogger"}).status_code == 409
    assert client.put(prefix + "/intake", json={"base_version": 2, "status": "open"}).status_code == 200
    monkeypatch.setenv("BLOGGER_REFRESH_TOKEN", "")
    get_settings.cache_clear()
    assert client.post(prefix + "/publish", json={"base_version": 2, "platform": "blogger"}).status_code == 503
    assert client.put(prefix + "/intake", json={"base_version": 1, "status": "closed"}).status_code == 409


def test_queue_idempotency_success_history_and_stale_approval_close_intake(client, db, posting_settings):
    job_id, prefix = open_role(client)
    post = start_post(client, prefix)
    assert start_post(client, prefix)["id"] == post["id"]
    class Platform:
        async def publish(self, saved, mark_sent):
            await mark_sent()
            return {"remote_id": "remote-post", "post_url": "https://example.blogspot.com/job"}
    processor = PostingWorker(sessions(db), Platform(), posting_settings)
    assert asyncio.run(processor.run_one())
    history = client.get(prefix + "/postings").json()
    assert history[0]["status"] == "succeeded" and history[0]["attempts"] == 1
    assert client.post(prefix + "/publish", json={"base_version": 2, "platform": "blogger"}).status_code == 409
    assert "input_body" not in history[0] and not history[0]["outdated"]
    db.expire_all()
    saved = db.get(JobPosting, UUID(post["id"]))
    assert saved.input_body is None and saved.input_title is None
    assert client.patch(prefix, json={"title": "New title", "description": "Updated full body", "base_version": 2}).status_code == 200
    assert client.get(prefix).json()["intake_status"] == "closed"
    assert client.get(prefix + "/postings").json()[0]["outdated"]
    assert client.get("/api/v1/application-links/" + job_id).json()["available"] is False


def test_stale_or_closed_job_is_not_sent_to_platform(client, db, posting_settings):
    _, prefix = open_role(client)
    post = start_post(client, prefix)
    assert client.put(prefix + "/intake", json={"base_version": 2, "status": "closed"}).status_code == 200
    class Platform:
        async def publish(self, saved, mark_sent):
            await mark_sent()
            pytest.fail("Closed job reached remote publication")
    asyncio.run(PostingWorker(sessions(db), Platform(), posting_settings).run_one())
    assert client.get(prefix + "/postings").json()[0]["status"] == "failed"
    assert client.post(prefix + "/postings/" + post["id"] + "/retry").status_code == 409


def test_blogger_timeout_retry_reconciles_without_second_insert(client, db, posting_settings):
    _, prefix = open_role(client)
    post = start_post(client, prefix)
    requests, remote = [], {}
    def respond(request):
        requests.append((request.method, request.url.path))
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "private-access"})
        if request.method == "GET":
            return httpx.Response(200, json={"items": list(remote.values())})
        payload = json.loads(request.content)
        assert "description" not in payload and payload["content"].endswith('</a></p>')
        remote["post"] = {"id": "remote-1", "url": "https://example.blogspot.com/job", "labels": payload["labels"]}
        raise httpx.ReadTimeout("private token must not be logged")
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
            await PostingWorker(sessions(db), PostingPlatforms(transport, posting_settings), posting_settings).run_one()
    asyncio.run(run())
    assert client.get(prefix + "/postings").json()[0]["status"] == "uncertain"
    assert client.post(prefix + "/postings/" + post["id"] + "/retry").status_code == 202
    asyncio.run(run())
    assert client.get(prefix + "/postings").json()[0]["status"] == "succeeded"
    assert sum(method == "POST" and path.endswith("/posts") for method, path in requests) == 1


def test_blogger_unconfirmed_insert_does_not_blindly_repost(client, db, posting_settings):
    _, prefix = open_role(client)
    post = start_post(client, prefix)
    calls = []
    def respond(request):
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "private-access"})
        if request.method == "GET":
            return httpx.Response(200, json={"items": []})
        calls.append(request)
        raise httpx.ReadTimeout("Unconfirmed insert")
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
            await PostingWorker(sessions(db), PostingPlatforms(transport, posting_settings), posting_settings).run_one()
    asyncio.run(run())
    assert client.post(prefix + "/postings/" + post["id"] + "/retry").status_code == 202
    asyncio.run(run())
    assert len(calls) == 1 and client.get(prefix + "/postings").json()[0]["status"] == "uncertain"


def test_bluesky_utf8_link_facets_and_stable_record_key_on_recovery(client, db, posting_settings):
    job_id, prefix = open_role(client)
    db.get(Job, UUID(job_id)).title = "বাংলা Developer"
    db.commit()
    post = start_post(client, prefix, "bluesky")
    remote, writes = {}, []
    def respond(request):
        if request.url.path.endswith("createSession"):
            return httpx.Response(200, json={"did": "did:plc:synthetic", "accessJwt": "private-access"})
        if request.url.path.endswith("getRecord"):
            return httpx.Response(200, json=remote) if remote else httpx.Response(400, json={"error": "RecordNotFound"})
        value = json.loads(request.content)
        writes.append(value)
        record = value["record"]
        assert len(record["text"]) <= 300
        facet = record["facets"][0]
        encoded = record["text"].encode("utf-8")
        assert encoded[facet["index"]["byteStart"]:facet["index"]["byteEnd"]].decode() == facet["features"][0]["uri"]
        assert value["rkey"] == record_key(UUID(post["id"]).hex)
        remote.update(uri="at://did:plc:synthetic/app.bsky.feed.post/" + value["rkey"], value=record)
        raise httpx.ReadTimeout("Lost response")
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
            await PostingWorker(sessions(db), PostingPlatforms(transport, posting_settings), posting_settings).run_one()
    asyncio.run(run())
    assert client.post(prefix + "/postings/" + post["id"] + "/retry").status_code == 202
    asyncio.run(run())
    assert len(writes) == 1 and client.get(prefix + "/postings").json()[0]["status"] == "succeeded"


def test_blogger_body_escapes_html_and_retains_complete_sections_and_trailing_link():
    body = "## Responsibilities\n- Build services.\n- **Test** every release.\n\n## Benefits\nConfirmed benefits.\n<script>unsafe</script>"
    result = blogger_content(body, "https://careers.example.test/apply?job=synthetic")
    assert "<h2>Responsibilities</h2>" in result and "<strong>Test</strong> every release." in result
    assert "Confirmed benefits." in result and "&lt;script&gt;unsafe&lt;/script&gt;" in result
    assert "<script>" not in result and result.endswith('https://careers.example.test/apply?job=synthetic</a></p>')


def test_rate_limit_retries_definite_rejection_without_marking_blogger_uncertain(client, db, posting_settings):
    _, prefix = open_role(client)
    post = start_post(client, prefix)
    writes = []
    def respond(request):
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "private-access"})
        if request.method == "GET":
            return httpx.Response(200, json={"items": []})
        writes.append(request)
        return httpx.Response(429, json={}) if len(writes) == 1 else httpx.Response(200, json={"id": "remote", "url": "https://example.blogspot.com/job"})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
            await PostingWorker(sessions(db), PostingPlatforms(transport, posting_settings), posting_settings).run_one()
    asyncio.run(run())
    db.expire_all()
    saved = db.get(JobPosting, UUID(post["id"]))
    assert saved.status == "retry_wait" and not saved.remote_sent
    saved.next_retry_at = None
    db.commit()
    asyncio.run(run())
    assert len(writes) == 2 and client.get(prefix + "/postings").json()[0]["status"] == "succeeded"


def test_outdated_uncertain_publication_can_be_reconciled_without_reposting(client, db, posting_settings):
    _, prefix = open_role(client)
    post = start_post(client, prefix)
    db.get(JobPosting, UUID(post["id"])).status = "uncertain"
    db.get(JobPosting, UUID(post["id"])).remote_sent = True
    db.commit()
    assert client.patch(prefix, json={"title": "New title", "description": "Updated body", "base_version": 2}).status_code == 200
    assert client.post(prefix + "/postings/" + post["id"] + "/retry").status_code == 202
    db.expire_all()
    saved = db.get(JobPosting, UUID(post["id"]))
    assert saved.input_title is None and saved.input_body is None
    writes = []
    def respond(request):
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "private-access"})
        if request.method == "GET":
            return httpx.Response(200, json={"items": [{"id": "remote", "url": "https://example.blogspot.com/job", "labels": ["niyogayna-" + UUID(post["id"]).hex]}]})
        writes.append(request)
        pytest.fail("Outdated job was reposted")
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
            await PostingWorker(sessions(db), PostingPlatforms(transport, posting_settings), posting_settings).run_one()
    asyncio.run(run())
    history = client.get(prefix + "/postings").json()
    assert history[0]["outdated"] and history[0]["status"] == "succeeded" and not writes


def test_candidate_journey_unique_application_private_cv_and_submission(client, db):
    job_id, prefix = open_role(client)
    login(client, "candidate")
    assert client.get("/api/v1/candidate/jobs").json()[0]["id"] == job_id
    assert client.get("/api/v1/candidate/jobs/" + job_id).json()["description"]
    response = client.post("/api/v1/candidate/jobs/" + job_id + "/apply")
    assert response.status_code == 201
    application = response.json()
    assert application["status"] == "awaiting_cv" and not application["submitted_at"]
    assert client.post("/api/v1/candidate/jobs/" + job_id + "/apply").json()["id"] == application["id"]
    assert db.scalar(select(func.count()).select_from(JobApplication)) == 1
    url = "/api/v1/candidate/applications/" + application["id"]
    attached = client.post(url + "/cv", files={"file": ("../synthetic.pdf", pdf("Synthetic CV Python experience"), "application/pdf")})
    assert attached.status_code == 202, attached.text
    assert attached.json()["filename"] == "synthetic.pdf" and "sections" not in attached.json()
    assert client.get(url).json()["status"] == "processing_cv"
    assert client.post(url + "/cv", files={"file": ("duplicate.pdf", pdf(), "application/pdf")}).status_code == 409
    assert asyncio.run(ApplicationWorker(sessions(db)).run_one())
    saved = client.get(url).json()
    assert saved["status"] == "submitted" and saved["submitted_at"] and saved["cv"]["status"] == "ready"
    assert not {"score", "rank", "sections", "user_id"} & saved.keys()
    assert client.get(url + "/cv").status_code == 200
    assert client.get(prefix).status_code == 403
    login(client, "interviewer")
    assert client.get(prefix + "/applications").json()[0]["candidate_name"] == "Sample candidate"
    assert client.get(prefix + "/applications/" + application["id"] + "/cv").status_code == 200


@pytest.mark.parametrize("filename, content, mime, status", [
    ("cv.exe", b"%PDF-file", "application/pdf", 422), ("cv.pdf", b"wrong", "application/pdf", 422),
    ("cv.pdf", b"", "application/pdf", 422), ("cv.pdf", b"%PDF-" + b"x" * (10 * 1024 * 1024), "application/pdf", 413),
    ("cv.pdf", b"%PDF-file", "text/plain", 422),
], ids=["extension", "signature", "empty", "oversize", "mime"])
def test_cv_upload_validation_does_not_submit_or_leave_files(client, db, filename, content, mime, status):
    job_id, _ = open_role(client)
    login(client, "candidate")
    application = client.post("/api/v1/candidate/jobs/" + job_id + "/apply").json()
    path = "/api/v1/candidate/applications/" + application["id"]
    assert client.post(path + "/cv", files={"file": (filename, content, mime)}).status_code == status
    assert client.get(path).json()["status"] == "awaiting_cv"
    assert db.scalar(select(ApplicationCV.id)) is None
    assert not list(Path(get_settings().cv_storage_dir).glob("*.pdf"))


def test_cv_failure_retry_and_deletion_discard_late_output(client, db):
    job_id, prefix = open_role(client)
    login(client, "candidate")
    application = client.post("/api/v1/candidate/jobs/" + job_id + "/apply").json()
    path = "/api/v1/candidate/applications/" + application["id"]
    attached = client.post(path + "/cv", files={"file": ("broken.pdf", b"%PDF-broken", "application/pdf")}).json()
    processor = ApplicationWorker(sessions(db))
    asyncio.run(processor.run_one())
    assert client.get(path).json()["status"] == "cv_failed"
    assert client.post(path + "/cv/retry").status_code == 202
    state = processor.claim()
    file_path = cv_path(UUID(attached["id"]))
    login(client, "interviewer")
    assert client.request("DELETE", prefix, json={"base_version": 2}).status_code == 204
    processor.process(state)
    processor.cleanup()
    db.expire_all()
    assert db.get(ApplicationCV, UUID(attached["id"])) is None and db.scalar(select(JobApplication)) is None
    assert not file_path.exists() and db.scalar(select(CVFileCleanup)) is None


def test_candidate_and_interviewer_ownership_closed_jobs_and_public_link(client, db, posting_settings):
    job_id, prefix = open_role(client)
    assert client.get("/api/v1/candidate/jobs").status_code == 403
    login(client, "candidate")
    application = client.post("/api/v1/candidate/jobs/" + job_id + "/apply").json()
    db.add(User(full_name="Other candidate", email="other-candidate@example.com", role="candidate", password_hash=hash_password("sample-password-123")))
    db.add(User(full_name="Other owner", email="other-owner@example.com", role="interviewer", password_hash=hash_password("sample-password-123")))
    db.commit()
    login(client, email="other-candidate@example.com")
    assert client.get("/api/v1/candidate/applications").json() == []
    assert client.get("/api/v1/candidate/applications/" + application["id"]).status_code == 404
    login(client, email="other-owner@example.com")
    assert client.get(prefix + "/postings").status_code == 404
    assert client.get(prefix + "/applications").status_code == 404
    assert client.get("/api/v1/candidates").json() == []
    login(client, "interviewer")
    assert client.put(prefix + "/intake", json={"base_version": 2, "status": "closed"}).status_code == 200
    login(client, "candidate")
    assert client.get("/api/v1/candidate/jobs").json() == []
    assert client.post("/api/v1/candidate/jobs/" + job_id + "/apply").status_code == 404
    path = "/api/v1/candidate/applications/" + application["id"]
    assert client.post(path + "/cv", files={"file": ("cv.pdf", pdf(), "application/pdf")}).status_code == 404
    assert client.get(path).json()["intake_status"] == "closed"
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/application-links/" + job_id).json() == {"job_id": job_id, "available": False}
    assert client.get("/api/v1/candidate/jobs").status_code == 401


def test_candidate_account_deletion_schedules_private_cv_cleanup(client, db):
    job_id, _ = open_role(client)
    login(client, "candidate")
    application = client.post("/api/v1/candidate/jobs/" + job_id + "/apply").json()
    path = "/api/v1/candidate/applications/" + application["id"]
    cv = client.post(path + "/cv", files={"file": ("cv.pdf", pdf(), "application/pdf")}).json()
    stored = cv_path(UUID(cv["id"]))
    assert client.request("DELETE", "/api/v1/auth/me", json={"password": "sample-password-123"}).status_code == 204
    ApplicationWorker(sessions(db)).cleanup()
    db.expire_all()
    assert not stored.exists() and db.get(Job, UUID(job_id))
    assert db.scalar(select(JobApplication)) is None


def test_job_deletion_schedules_remote_cleanup_and_late_confirmation(client, db, posting_settings):
    _, prefix = open_role(client)
    start_post(client, prefix)
    processor = PostingWorker(sessions(db), None, posting_settings)
    post = processor.claim()
    processor.mark_sent(post.id)
    assert client.request("DELETE", prefix, json={"base_version": 2}).status_code == 204
    processor.finish(post, result={"remote_id": "remote", "post_url": "https://example.blogspot.com/job"})
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(PostingCleanup)) == 1
    assert db.scalar(select(JobPosting)) is None


def test_late_uncertain_response_retains_cleanup_after_initial_cleanup_was_consumed(client, db, posting_settings):
    _, prefix = open_role(client)
    start_post(client, prefix)
    processor = PostingWorker(sessions(db), None, posting_settings)
    post = processor.claim()
    processor.mark_sent(post.id)
    assert client.request("DELETE", prefix, json={"base_version": 2}).status_code == 204
    db.expire_all()
    db.delete(db.scalar(select(PostingCleanup)))
    db.commit()
    processor.finish(post, error=PublishingError("Lost remote confirmation", uncertain=True))
    assert db.scalar(select(func.count()).select_from(PostingCleanup)) == 1


def test_interrupted_workers_recover_with_bounded_attempts(client, db, posting_settings):
    job_id, prefix = open_role(client)
    queued = start_post(client, prefix)
    processor = PostingWorker(sessions(db), None, posting_settings)
    processor.claim()
    processor.recover()
    db.expire_all()
    post = db.get(JobPosting, UUID(queued["id"]))
    assert post.status == "queued"
    post.status, post.attempts = "running", post.max_attempts
    db.commit()
    processor.recover()
    db.expire_all()
    assert db.get(JobPosting, post.id).status == "uncertain"
    login(client, "candidate")
    application = client.post("/api/v1/candidate/jobs/" + job_id + "/apply").json()
    path = "/api/v1/candidate/applications/" + application["id"]
    attached = client.post(path + "/cv", files={"file": ("cv.pdf", pdf(), "application/pdf")}).json()
    cv_worker = ApplicationWorker(sessions(db))
    cv_worker.claim()
    cv_worker.recover()
    db.expire_all()
    cv = db.get(ApplicationCV, UUID(attached["id"]))
    assert cv.status == "queued"
    cv.status, cv.attempts = "running", 3
    db.commit()
    cv_worker.recover()
    assert client.get(path).json()["status"] == "cv_failed"
    assert client.post(path + "/cv/retry").status_code == 409


def test_bluesky_login_normalizes_at_handles_and_keeps_email_identifiers(posting_settings):
    assert bluesky_identifier(' @synthetic.bsky.social ') == 'synthetic.bsky.social'
    assert bluesky_identifier('synthetic@example.com') == 'synthetic@example.com'
    assert bluesky_identifier('did:plc:synthetic') == 'did:plc:synthetic'
    for value in ['https://bsky.app/profile/synthetic.bsky.social', '@broken', '']:
        with pytest.raises(PublishingError, match='BLUESKY_IDENTIFIER'):
            bluesky_identifier(value)
    posting_settings.bluesky_identifier = '@synthetic.bsky.social'
    def respond(request):
        assert json.loads(request.content)['identifier'] == 'synthetic.bsky.social'
        return httpx.Response(200, json={'did': 'did:plc:synthetic', 'accessJwt': 'private-access'})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            did, _ = await PostingPlatforms(client, posting_settings).bluesky_session('synthetic.bsky.social', posting_settings.bluesky_service_url)
            assert did == 'did:plc:synthetic'
    asyncio.run(run())


def test_bluesky_invalid_email_error_is_actionable_and_does_not_expose_provider_message(posting_settings):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(400, json={'error': 'InvalidEmail', 'message': 'Private account details'}))) as client:
            with pytest.raises(PublishingError, match='handle without @') as failure:
                await PostingPlatforms(client, posting_settings).bluesky_session(posting_settings.bluesky_identifier, posting_settings.bluesky_service_url)
            assert 'Private account' not in str(failure.value)
    asyncio.run(run())
