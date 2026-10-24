import asyncio
import io
import json
import subprocess
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker
from PIL import Image
from app.core.config import get_settings
from app.db.base import Base
from app.integrations.ai import ProviderError, get_providers
from app.main import app
from app.shared.applications.models import ApplicationCV
from app.shared.applications.service import cv_path
from app.shared.applications.worker import ApplicationWorker
from app.shared.auth.models import User
from app.shared.auth.security import hash_password
from app.modules.cv_workspace.collection.extract import extract_cv
from app.modules.cv_workspace.collection.models import CVExtractionBatch, CVExtractionItem
from app.modules.cv_workspace.collection.profile import validate_profile
from app.modules.cv_workspace.collection.worker import CVWorker, read_cv
from app.modules.admin.company_documents.extract import DocumentError
from test_auth import login
from test_documents import docx, pdf
from test_foundation import make_job
from test_publishing_applications import open_role

PAYLOAD = {}
AI_PAYLOAD = {"provider": "ollama", "model": "synthetic-model"}


class Profiles:
    async def models(self, provider):
        return [{"id": "synthetic-model"}]

    async def stream_text(self, provider, model, prompt, **kwargs):
        sections = json.loads(prompt.split("CV evidence:\n", 1)[1])
        source = sections[0]
        facts = {key: None for key in ["personal_info", "education", "experience", "skills", "certifications", "projects", "extracurricular", "others"]}
        facts["personal_info"] = source["text"][:100]
        yield json.dumps(facts)



@pytest.fixture
def profiles():
    providers = Profiles()
    app.dependency_overrides[get_providers] = lambda: providers
    yield providers
    app.dependency_overrides.pop(get_providers, None)


def worker(db, profiles):
    return CVWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), profiles, get_settings().model_copy(update={"ai_retry_base_seconds": 0.01}))


def upload(client, job_id, files=None):
    return client.post(f"/api/v1/cv-workspace/jobs/{job_id}/upload", files=files or [("files", ("cv.pdf", pdf("Candidate Python engineer"), "application/pdf"))])


def queue_batch(client, job_id, **extra):
    operation = extra.pop("operation", "text")
    path = "analyze" if operation == "analysis" else "extract"
    response = client.post(f"/api/v1/cv-workspace/jobs/{job_id}/{path}", json={**(AI_PAYLOAD if operation == "analysis" else PAYLOAD), **extra})
    assert response.status_code == 202, response.text
    return response.json()


async def drain(processor):
    for _ in range(150):
        if not await processor.run_one():
            return
    raise AssertionError("Extraction queue did not drain")


def test_mixed_bulk_upload_stores_valid_files_without_starting_extraction(client, db, profiles):
    job = make_job(client)
    response = upload(client, job["id"], [("files", ("../../cv.pdf", pdf(), "application/pdf")),
                                          ("files", ("profile.docx", docx(), "application/octet-stream")),
                                          ("files", ("bad.pdf", b"wrong", "application/pdf"))])
    assert response.status_code == 201
    result = response.json()
    assert (result["stored"], result["rejected"]) == (2, 1)
    workspace = client.get(f"/api/v1/cvs/jobs/{job['id']}").json()
    assert workspace["stats"]["stored"] == 2 and workspace["active_batches"] == []
    assert all(row["status"] == "stored" and row["source"] == "interviewer" for row in workspace["files"])
    assert asyncio.run(worker(db, profiles).run_one()) is False
    assert len(list(cv_path(uuid4()).parent.iterdir())) == 2
    assert {row["filename"] for row in workspace["files"]} == {"cv.pdf", "profile.docx"}


def test_deduplication_is_scoped_to_jobs_and_preserves_stored_files(client, db):
    first, second = make_job(client), make_job(client, "Another role")
    initial = upload(client, first["id"]).json()
    duplicate = upload(client, first["id"]).json()
    assert duplicate["stored"] == 0 and duplicate["duplicates"] == 1
    assert duplicate["results"][0]["cv_id"] == initial["results"][0]["cv_id"]
    assert upload(client, second["id"]).json()["stored"] == 1
    assert len(list(cv_path(uuid4()).parent.iterdir())) == 2


def test_batches_snapshot_new_files_queue_during_extraction_and_continue_after_logout(client, db, profiles):
    job = make_job(client)
    first_cv = upload(client, job["id"]).json()["results"][0]["cv_id"]
    first = queue_batch(client, job["id"])
    processor = worker(db, profiles)
    assert processor.claim() == UUID(first["id"])
    state = processor.next_item(UUID(first["id"]))
    later = upload(client, job["id"], [("files", ("late.docx", docx("Late candidate Java"), "application/octet-stream"))]).json()
    workspace = client.get(f"/api/v1/cvs/jobs/{job['id']}").json()
    assert workspace["stats"]["stored"] == 1 and workspace["active_batches"][0]["total"] == 1
    second = queue_batch(client, job["id"])
    assert second["sequence"] == 2 and second["items"][0]["cv_id"] == later["results"][0]["cv_id"]
    assert client.post(f"/api/v1/cvs/jobs/{job['id']}/extract", json=PAYLOAD).status_code == 409
    assert client.post("/api/v1/auth/logout").status_code == 204
    asyncio.run(processor.process(state))
    assert asyncio.run(processor.run_one())
    db.expire_all()
    assert db.get(CVExtractionBatch, UUID(second["id"])).status == "queued"
    assert db.get(ApplicationCV, UUID(first_cv)).sections
    assert db.get(ApplicationCV, UUID(first_cv)).profile is None
    asyncio.run(drain(processor))
    login(client, "interviewer")
    workspace = client.get(f"/api/v1/cvs/jobs/{job['id']}").json()
    assert workspace["stats"]["text_ready"] == 2 and workspace["active_batches"] == []
    assert client.get(f"/api/v1/cvs/jobs/{job['id']}/batches").json()["total"] == 2


def test_failures_are_isolated_and_retry_reuses_saved_text(client, db, profiles):
    job = make_job(client)
    uploads = upload(client, job["id"], [("files", ("good.pdf", pdf("Python engineer"), "application/pdf")),
                                        ("files", ("broken.pdf", b"%PDF-broken", "application/pdf"))]).json()
    batch = queue_batch(client, job["id"])
    asyncio.run(drain(worker(db, profiles)))
    db.expire_all()
    saved = db.get(CVExtractionBatch, UUID(batch["id"]))
    assert saved.status == "completed_with_errors"
    good_id, bad_id = [UUID(row["cv_id"]) for row in uploads["results"]]
    assert db.get(ApplicationCV, good_id).status == "text_ready"
    assert db.get(ApplicationCV, bad_id).status == "failed"
    retry = queue_batch(client, job["id"], cv_ids=[str(bad_id)], retry_failed=True)
    assert retry["total"] == 1
    assert db.get(ApplicationCV, good_id).attempts == 1


@pytest.mark.parametrize("role", [None, "candidate"])
def test_workspace_requires_interviewer_and_mutation_protection(anonymous_client, role):
    if role:
        login(anonymous_client, role)
    assert anonymous_client.get("/api/v1/cv-workspace/jobs").status_code == (403 if role else 401)
    assert anonymous_client.post(f"/api/v1/cv-workspace/jobs/{uuid4()}/extract", json=PAYLOAD).status_code == (403 if role else 401)


def test_other_owners_cannot_access_cv_text_queue_or_files(client, db, profiles):
    job = make_job(client)
    cv_id = upload(client, job["id"]).json()["results"][0]["cv_id"]
    other = User(email="other@example.com", full_name="Other interviewer", role="interviewer", password_hash=hash_password("sample-password-123"))
    db.add(other)
    db.commit()
    client.post("/api/v1/auth/login", json={"email": other.email, "password": "sample-password-123"})
    prefix = f"/api/v1/cvs/jobs/{job['id']}"
    for path in [prefix, prefix + "/batches", prefix + f"/files/{cv_id}", prefix + f"/files/{cv_id}/download"]:
        assert client.get(path).status_code == 404
    assert client.post(prefix + "/extract", json=PAYLOAD).status_code == 404
    assert upload(client, job["id"]).status_code == 404
    assert client.get("/api/v1/cv-workspace/jobs").json() == []


def test_candidate_docx_submission_joins_collection_but_never_exposes_text_or_profiles(client, db, profiles):
    job_id, _ = open_role(client)
    login(client, "candidate")
    application = client.post(f"/api/v1/candidate/jobs/{job_id}/apply").json()
    path = f"/api/v1/candidate/applications/{application['id']}"
    attached = client.post(path + "/cv", files={"file": ("candidate.docx", docx("Candidate Python"), "application/octet-stream")})
    assert attached.status_code == 202 and attached.json()["status"] == "stored"
    assert client.get(path).json()["status"] == "submitted"
    assert client.get(path + "/cv").headers["content-type"].startswith("application/vnd.openxmlformats")
    login(client, "interviewer")
    prefix = f"/api/v1/cv-workspace/jobs/{job_id}"
    assert client.get(prefix).json()["files"][0]["source"] == "candidate"
    queue_batch(client, job_id)
    asyncio.run(drain(worker(db, profiles)))
    assert client.get(prefix + f"/files/{attached.json()['id']}").json()["profile"] is None
    queue_batch(client, job_id, operation="analysis")
    asyncio.run(drain(worker(db, profiles)))
    assert client.get(prefix + f"/files/{attached.json()['id']}").json()["profile"]
    login(client, "candidate")
    own = client.get(path).json()
    assert own["status"] == "submitted" and own["cv"]["status"] == "ready"
    assert not {"sections", "profile", "score", "rank", "uploaded_by"} & own["cv"].keys()
    assert client.get(prefix).status_code == 403


def test_recovery_preserves_successful_items_and_bounds_interrupted_attempts(client, db, profiles):
    job = make_job(client)
    upload(client, job["id"])
    batch = queue_batch(client, job["id"])
    processor = worker(db, profiles)
    state = processor.next_item(processor.claim())
    processor.progress(state, "reading", 20, attempt=True)
    processor.recover()
    db.expire_all()
    assert db.get(ApplicationCV, state["cv_id"]).status == "queued"
    state = processor.next_item(processor.claim())
    item = db.get(CVExtractionItem, state["item_id"])
    item.attempts = 3
    db.commit()
    processor.recover()
    db.expire_all()
    assert db.get(CVExtractionBatch, UUID(batch["id"])).status == "failed"
    assert db.get(ApplicationCV, state["cv_id"]).status == "failed"


def test_delete_job_during_extraction_discards_late_results_and_cleans_docx(client, db, profiles):
    job = make_job(client)
    cv_id = upload(client, job["id"], [("files", ("cv.docx", docx(), "application/octet-stream"))]).json()["results"][0]["cv_id"]
    queue_batch(client, job["id"])
    processor = worker(db, profiles)
    state = processor.next_item(processor.claim())
    path = cv_path(UUID(cv_id), "docx")
    assert client.request("DELETE", f"/api/v1/jobs/{job['id']}", json={"base_version": 1}).status_code == 204
    asyncio.run(processor.process(state))
    ApplicationWorker(processor.sessions).cleanup()
    db.expire_all()
    assert not path.exists() and db.get(ApplicationCV, UUID(cv_id)) is None
    assert db.scalar(select(CVExtractionBatch)) is None


def test_20_cv_batch_finishes_and_successes_are_never_reprocessed(client, db, profiles):
    job = make_job(client)
    response = upload(client, job["id"], [("files", (f"cv-{index}.pdf", pdf(f"Candidate {index} Python engineer"), "application/pdf")) for index in range(20)])
    assert response.json()["stored"] == 20
    batch = queue_batch(client, job["id"])
    asyncio.run(drain(worker(db, profiles)))
    saved = client.get(f"/api/v1/cvs/jobs/{job['id']}/batches").json()["batches"][0]
    assert saved["id"] == batch["id"] and saved["counts"]["ready"] == 20 and saved["progress"] == 100
    assert client.post(f"/api/v1/cvs/jobs/{job['id']}/extract", json={**PAYLOAD, "retry_failed": True}).status_code == 409


def test_invalid_model_batch_count_and_upload_body_limits(client, profiles):
    job = make_job(client)
    assert upload(client, job["id"], [("files", (f"{i}.pdf", pdf(), "application/pdf")) for i in range(51)]).status_code == 422
    prefix = f"/api/v1/cvs/jobs/{job['id']}"
    assert client.post(prefix + "/upload", content=b"", headers={"Content-Length": str(102 * 1024 * 1024)}).status_code == 413
    assert client.post(prefix + "/analyze", json={**AI_PAYLOAD, "model": "unknown"}).status_code == 422
    assert client.post(prefix + "/extract", json={**PAYLOAD, "cv_ids": []}).status_code == 422


def test_profile_categories_are_nullable_text_and_reject_nested_data():
    profile = {"personal_info": "Fictional Test Applicant", "skills": "Python and SQL", "others": None}
    result = validate_profile(json.dumps(profile))
    assert result["personal_info"] == profile["personal_info"] and result["education"] is None
    profile["skills"] = {"name": "Python"}
    with pytest.raises(ValueError):
        validate_profile(json.dumps(profile))


def test_docx_ocr_reads_embedded_images_even_with_native_text(tmp_path, monkeypatch):
    path = tmp_path / "mixed.docx"
    image = io.BytesIO()
    Image.new("RGB", (300, 100), "white").save(image, format="PNG")
    path.write_bytes(docx("Native contact text"))
    with ZipFile(path, "a", ZIP_DEFLATED) as archive:
        archive.writestr("word/media/image1.png", image.getvalue())
    monkeypatch.setattr("app.modules.cv_workspace.collection.extract.ocr", lambda image: "Python engineer from image")
    sections = extract_cv(path, "docx")
    assert sections[0]["method"] == "text"
    assert sections[-1] == {"location": "Image 1", "text": "Python engineer from image", "method": "ocr"}


def test_pdf_scanned_and_native_extraction_sources(tmp_path, monkeypatch):
    text_path = tmp_path / "native.pdf"
    text_path.write_bytes(pdf("Native Python CV"))
    assert extract_cv(text_path, "pdf")[0]["text"] == "Native Python CV"
    scanned = tmp_path / "scanned.pdf"
    Image.new("RGB", (500, 500), "white").save(scanned, "PDF", resolution=150)
    monkeypatch.setattr("app.modules.cv_workspace.collection.extract.ocr", lambda image: "Scanned candidate Python")
    assert extract_cv(scanned, "pdf")[0]["method"] == "ocr"


def test_ocr_missing_engine_is_a_safe_actionable_error(monkeypatch):
    monkeypatch.setenv("CV_TESSERACT_COMMAND", "missing-synthetic-tesseract")
    from app.modules.cv_workspace.collection.extract import ocr
    with pytest.raises(DocumentError, match="OCR is unavailable"):
        ocr(Image.new("RGB", (100, 100)))


def test_profile_failure_saves_text_and_retry_does_not_read_original_again(client, db, profiles, monkeypatch):
    class Failing(Profiles):
        async def stream_text(self, *args, **kwargs):
            raise ProviderError("unavailable", "Private provider message", False)
            yield ""
    job = make_job(client)
    cv_id = upload(client, job["id"]).json()["results"][0]["cv_id"]
    queue_batch(client, job["id"])
    asyncio.run(drain(worker(db, profiles)))
    queue_batch(client, job["id"], operation="analysis")
    asyncio.run(drain(worker(db, Failing())))
    detail = client.get(f"/api/v1/cvs/jobs/{job['id']}/files/{cv_id}").json()
    assert detail["status"] == "failed" and detail["sections"] and detail["profile"] is None
    assert "Private" not in detail["error_message"]
    queue_batch(client, job["id"], operation="analysis", cv_ids=[cv_id], retry_failed=True)
    monkeypatch.setattr("app.modules.cv_workspace.collection.worker.read_cv", lambda *args: pytest.fail("Saved text must be reused"))
    asyncio.run(drain(worker(db, profiles)))
    assert client.get(f"/api/v1/cvs/jobs/{job['id']}/files/{cv_id}").json()["status"] == "ready"


def test_migration_preserves_old_cv_text_and_waits_for_manual_extraction(tmp_path, monkeypatch):
    database = "sqlite:///" + (tmp_path / "cv-migration.db").as_posix()
    monkeypatch.setenv("DATABASE_URL", database)
    get_settings.cache_clear()
    config = Config("alembic.ini")
    engine = create_engine(database)
    user, job, candidate, application, cv = [uuid4().hex for _ in range(5)]
    try:
        command.upgrade(config, "0012_posting_applications")
        with engine.begin() as db:
            db.execute(text("INSERT INTO users (id, email, full_name, role, password_hash) VALUES (:id, 'test@example.com', 'Test', 'candidate', 'unused')"), {"id": user})
            db.execute(text("INSERT INTO jobs (id, title, description, current_version, intake_status) VALUES (:id, 'Role', 'Description', 1, 'draft')"), {"id": job})
            db.execute(text("INSERT INTO candidates (id, job_id, user_id, full_name, email) VALUES (:id, :job, :user, 'Test', 'test@example.com')"), {"id": candidate, "job": job, "user": user})
            db.execute(text("INSERT INTO job_applications (id, job_id, user_id, candidate_id, job_version, status) VALUES (:id, :job, :user, :candidate, 1, 'processing_cv')"), {"id": application, "job": job, "user": user, "candidate": candidate})
            db.execute(text("INSERT INTO application_cvs (id, application_id, filename, size_bytes, status, progress, attempts, sections) VALUES (:id, :application, 'cv.pdf', 10, 'ready', 100, 1, :sections)"), {"id": cv, "application": application, "sections": json.dumps([{"location": "Page 1", "text": "Existing CV"}])})
        command.upgrade(config, "head")
        with engine.connect() as db:
            assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
            row = db.execute(text("SELECT job_id, status, sections FROM application_cvs WHERE id=:id"), {"id": cv}).one()
            assert row[0] == job and row[1] == "text_ready" and "Existing CV" in row[2]
            assert db.scalar(text("SELECT status FROM job_applications")) == "submitted"
        with pytest.raises(RuntimeError, match="workspace data"):
            command.downgrade(config, "0012_posting_applications")
    finally:
        engine.dispose()
        get_settings.cache_clear()


@pytest.mark.parametrize("name, content, mime", [
    ("empty.docx", b"", "application/octet-stream"),
    ("bad.docx", b"PK\x03\x04not-a-zip", "application/octet-stream"),
    ("wrong.pdf", pdf(), "text/plain"),
    ("large.pdf", b"%PDF-" + b"x" * (10 * 1024 * 1024), "application/pdf"),
], ids=["empty", "archive", "mime", "oversize"])
def test_rejected_bulk_cv_files_leave_no_private_file_or_record(client, db, name, content, mime):
    job = make_job(client)
    response = upload(client, job["id"], [("files", (name, content, mime))])
    assert response.status_code == 201 and response.json()["rejected"] == 1
    assert db.scalar(select(ApplicationCV)) is None
    assert not list(cv_path(uuid4()).parent.iterdir())


def test_bulk_upload_requires_mutation_header(client):
    job = make_job(client)
    response = client.post(f"/api/v1/cvs/jobs/{job['id']}/upload", files={"files": ("cv.pdf", pdf(), "application/pdf")},
                           headers={"X-Requested-With": ""})
    assert response.status_code == 403
