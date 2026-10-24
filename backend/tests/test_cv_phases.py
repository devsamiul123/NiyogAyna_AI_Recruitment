import asyncio
import io
from uuid import UUID, uuid4
from zipfile import ZipFile
import pytest
from sqlalchemy import select
from app.shared.applications.models import ApplicationCV
from app.modules.cv_workspace.collection.models import CVExtractionBatch, CVExtractionItem
from app.modules.cv_workspace.collection.worker import CVRemoved
from test_cvs import Profiles, profiles, queue_batch, upload, worker, drain, AI_PAYLOAD
from test_documents import pdf
from test_foundation import make_job


def prefix(job):
    return f"/api/v1/cvs/jobs/{job['id']}"


def test_text_completes_without_calling_a_model_then_analysis_is_explicit(client, db, profiles):
    class Never(Profiles):
        async def stream_text(self, *args, **kwargs):
            pytest.fail("Text extraction must not call an LLM")
            yield ""
    job = make_job(client)
    cv_id = upload(client, job["id"]).json()["results"][0]["cv_id"]
    assert client.post(prefix(job) + "/analyze", json=AI_PAYLOAD).status_code == 409
    queue_batch(client, job["id"])
    asyncio.run(drain(worker(db, Never())))
    detail = client.get(prefix(job) + f"/files/{cv_id}").json()
    assert detail["text_status"] == "ready" and detail["analysis_status"] == "pending" and detail["profile"] is None
    assert client.post(prefix(job) + "/extract", json={"cv_ids": [cv_id]}).status_code == 409
    queue_batch(client, job["id"], operation="analysis")
    asyncio.run(drain(worker(db, profiles)))
    detail = client.get(prefix(job) + f"/files/{cv_id}").json()
    assert detail["analysis_status"] == "ready" and isinstance(detail["profile"]["personal_info"], str)
    assert client.post(prefix(job) + "/analyze", json={**AI_PAYLOAD, "cv_ids": [cv_id]}).status_code == 409


def test_retry_all_failed_excludes_new_and_successful_files(client, db, profiles):
    job = make_job(client)
    upload(client, job["id"], [("files", ("bad1.pdf", b"%PDF-broken1", "application/pdf")), ("files", ("bad2.pdf", b"%PDF-broken2", "application/pdf")), ("files", ("good.pdf", pdf(), "application/pdf"))])
    queue_batch(client, job["id"])
    asyncio.run(drain(worker(db, profiles)))
    upload(client, job["id"], [("files", ("new.pdf", pdf("New late CV"), "application/pdf"))])
    retry = queue_batch(client, job["id"], retry_failed=True)
    assert retry["total"] == 2 and all(item["filename"].startswith("bad") for item in retry["items"])
    assert client.get(prefix(job)).json()["stats"]["stored"] == 1


def test_cancel_one_keeps_other_items_and_discards_late_results(client, db, profiles):
    job = make_job(client)
    upload(client, job["id"], [("files", ("one.pdf", pdf("One CV"), "application/pdf")), ("files", ("two.pdf", pdf("Two CV"), "application/pdf"))])
    batch = queue_batch(client, job["id"])
    processor = worker(db, profiles)
    state = processor.next_item(processor.claim())
    path = prefix(job) + f"/batches/{batch['id']}/items/{state['item_id']}/cancel"
    assert client.post(path).status_code == 200
    with pytest.raises(CVRemoved):
        processor.progress(state, "saving", 95)
    processor.finish(state, sections=[{"text": "late result"}])
    asyncio.run(drain(processor))
    db.expire_all()
    assert db.get(ApplicationCV, state["cv_id"]).sections is None
    result = client.get(prefix(job) + "/batches").json()["batches"][0]
    assert result["counts"]["cancelled"] == 1 and result["counts"]["ready"] == 1


def test_cancel_batch_preserves_successes_and_advances_to_next_batch(client, db, profiles):
    job = make_job(client)
    upload(client, job["id"], [("files", ("one.pdf", pdf("First CV"), "application/pdf")), ("files", ("two.pdf", pdf("Second CV"), "application/pdf"))])
    first = queue_batch(client, job["id"])
    processor = worker(db, profiles)
    asyncio.run(processor.run_one())
    upload(client, job["id"], [("files", ("late.pdf", pdf("Late CV"), "application/pdf"))])
    second = queue_batch(client, job["id"])
    response = client.post(prefix(job) + f"/batches/{first['id']}/cancel")
    assert response.status_code == 200 and response.json()["counts"]["ready"] == 1
    assert processor.claim() == UUID(second["id"])
    asyncio.run(drain(processor))
    assert client.get(prefix(job)).json()["stats"]["text_ready"] == 2


def test_running_llm_cancellation_interrupts_stream_and_next_cv_can_run(client, db, profiles):
    class Slow(Profiles):
        cancelled = False
        async def stream_text(self, *args, **kwargs):
            try:
                await asyncio.sleep(30)
                yield "{}"
            finally:
                self.cancelled = True
    job = make_job(client)
    upload(client, job["id"])
    queue_batch(client, job["id"])
    asyncio.run(drain(worker(db, profiles)))
    batch = queue_batch(client, job["id"], operation="analysis")
    slow = Slow()
    processor = worker(db, slow)
    async def run():
        task = asyncio.create_task(processor.run_one())
        await asyncio.sleep(0.2)
        response = await asyncio.to_thread(client.post, prefix(job) + f"/batches/{batch['id']}/cancel")
        assert response.status_code == 200
        await asyncio.wait_for(task, 3)
    asyncio.run(run())
    assert slow.cancelled
    row = client.get(prefix(job)).json()["files"][0]
    assert row["text_status"] == "ready" and row["analysis_status"] == "cancelled"
    queue_batch(client, job["id"], operation="analysis")
    asyncio.run(drain(worker(db, profiles)))
    assert client.get(prefix(job)).json()["stats"]["ready"] == 1


@pytest.mark.parametrize("settings", [{"timeout_seconds": 4}, {"timeout_seconds": 601}, {"timeout_seconds": 12.5}, {"max_attempts": 0}, {"max_attempts": 6}])
def test_processing_settings_are_bounded(client, settings):
    job = make_job(client)
    assert client.post(prefix(job) + "/extract", json=settings).status_code == 422


@pytest.mark.parametrize("file_type", ["pdf", "docx"])
def test_synthetic_dataset_has_requested_mix_and_private_job_linked_files(client, db, profiles, file_type):
    job = make_job(client)
    response = client.post(prefix(job) + "/synthetic", json={"count": 6, "file_type": file_type, "matched_percent": 50, "close_percent": 33, "relevant_skills": "Python, SQL, Vue"})
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["distribution"] == {"matching": 3, "close": 2, "unrelated": 1}
    assert all(file["source"] == "synthetic" and file["status"] == "stored" for file in result["files"])
    downloaded = client.get(prefix(job) + f"/synthetic/{result['set_id']}/download")
    assert downloaded.status_code == 200
    with ZipFile(io.BytesIO(downloaded.content)) as archive:
        assert len(archive.namelist()) == 7 and "test-manifest.json" in archive.namelist()
    queue_batch(client, job["id"])
    asyncio.run(drain(worker(db, profiles)))
    cvs = db.scalars(select(ApplicationCV)).all()
    db.expire_all()
    for cv in cvs:
        assert cv.text_status == "ready" and "Fictional" in str(cv.sections)
        assert cv.profile is None
        assert "@example.invalid" in str(cv.sections)


def test_synthetic_input_validation_and_cancel_ownership(client, profiles):
    job = make_job(client)
    for settings in [{"count": 51}, {"matched_percent": 80, "close_percent": 40}, {"min_years": 9, "max_years": 1}, {"sections": ["score"]}, {"email": "wrong"}, {"email": "demo@example.com\nBCC:other@example.com"}]:
        assert client.post(prefix(job) + "/synthetic", json=settings).status_code == 422
    assert client.post(f"/api/v1/cv-workspace/jobs/{uuid4()}/synthetic", json={}).status_code == 404
    assert client.post(prefix(job) + f"/batches/{uuid4()}/cancel").status_code == 404
    assert client.get(prefix(job) + f"/synthetic/{uuid4()}/download").status_code == 404


@pytest.mark.parametrize("file_type", ["pdf", "docx"])
def test_synthetic_image_files_reach_ocr_and_preserve_image_text(client, db, profiles, file_type, monkeypatch):
    from app.modules.cv_workspace.collection.extract import extract_cv
    from app.shared.applications.service import cv_path
    job = make_job(client)
    response = client.post(prefix(job) + "/synthetic", json={"count": 1, "file_type": file_type, "scanned_percent": 100})
    assert response.status_code == 201, response.text
    file = response.json()["files"][0]
    monkeypatch.setattr("app.modules.cv_workspace.collection.extract.ocr", lambda image: "Fictional synthetic image CV Python")
    sections = extract_cv(cv_path(UUID(file["id"]), file_type), file_type)
    assert any(section["method"] == "ocr" and "Python" in section["text"] for section in sections)



def test_cancelled_parser_is_stopped_while_waiting_for_output(tmp_path, monkeypatch):
    import subprocess
    import sys
    import time
    from app.modules.cv_workspace.collection.worker import read_cv
    original = subprocess.Popen
    children = []
    def start(command, **options):
        if "app.modules.cv_workspace.collection.extract" in command:
            command = [sys.executable, "-c", "import time; time.sleep(30)"]
            child = original(command, **options)
            children.append(child)
            return child
        return original(command, **options)
    monkeypatch.setattr("app.modules.cv_workspace.collection.worker.subprocess.Popen", start)
    started = time.monotonic()
    def check():
        if time.monotonic() - started > 0.2:
            raise CVRemoved()
    with pytest.raises(CVRemoved):
        read_cv(tmp_path / "unused.pdf", "pdf", lambda *args: None, 10, check)
    assert time.monotonic() - started < 4 and children[0].poll() is not None


@pytest.mark.parametrize("file_type", ["pdf", "docx"])
@pytest.mark.parametrize("sections", [["personal_info", "skills"], ["skills"]])
def test_shared_email_occurs_in_every_generated_cv_even_without_personal_info(client, db, profiles, file_type, sections):
    job = make_job(client)
    response = client.post(prefix(job) + "/synthetic", json={"count": 2, "file_type": file_type, "email": " demo@example.com ", "sections": sections})
    assert response.status_code == 201, response.text
    queue_batch(client, job["id"])
    asyncio.run(drain(worker(db, profiles)))
    db.expire_all()
    cvs = db.scalars(select(ApplicationCV)).all()
    assert len(cvs) == 2
    for cv in cvs:
        assert cv.text_status == "ready"
        assert "demo@example.com" in str(cv.sections)
        assert "@example.invalid" not in str(cv.sections)
