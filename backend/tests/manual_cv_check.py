import asyncio
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import time
from uuid import UUID
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile
import httpx
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import select
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.shared.auth.models import User
from app.shared.auth.security import hash_password
from app.modules.jobs.models import Job
from app.modules.cv_workspace.collection.worker import CVWorker

PASSWORD = "synthetic-password-123"


def guard():
    if get_settings().postgres_db != "niyogayna_feature25_check":
        raise RuntimeError("Use only the isolated niyogayna_feature25_check database")


class Profiles:
    async def models(self, provider, refresh=False):
        return [{"id": "synthetic-model", "name": "Synthetic profile model"}]

    async def stream_text(self, provider, model, prompt, **kwargs):
        await asyncio.sleep(0.2)
        sections = json.loads(prompt.split("CV evidence:\n", 1)[1])
        section = sections[0]
        value = section["text"][:100]
        result = {key: None for key in ["personal_info", "education", "experience", "skills", "certifications", "projects", "extracurricular", "others"]}
        result["personal_info"] = value
        yield json.dumps(result)


def native_pdf(label):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    content = DecodedStreamObject()
    content.set_data(f"BT /F1 12 Tf 20 250 Td ({label}) Tj ET".encode())
    page[NameObject("/Contents")] = writer._add_object(content)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def scanned_image():
    image = Image.new("RGB", (1000, 1100), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
    draw.multiline_text((70, 70), "SYNTHETIC CANDIDATE CV\nPython developer\nBachelor of Computer Science\nEngineering projects and AWS certification", font=font, fill="black", spacing=25)
    return image


def image_docx():
    buffer, image = io.BytesIO(), io.BytesIO()
    scanned_image().save(image, "PNG")
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Native contact information</w:t></w:r></w:p></w:body></w:document>')
        archive.writestr("word/media/image1.png", image.getvalue())
    return buffer.getvalue()


def seed():
    with SessionLocal() as db:
        for role in ["interviewer", "candidate"]:
            db.add(User(email=f"{role}@cv-check.example.com", full_name=f"Synthetic {role}", role=role, password_hash=hash_password(PASSWORD)))
        db.flush()
        owner = db.scalar(select(User).where(User.email == "interviewer@cv-check.example.com"))
        db.add(Job(owner_id=owner.id, title="Synthetic CV collection", description="Python engineer", current_version=1, approved_version=1,
                   score_weights={"technical_skills": 50, "relevant_experience": 30, "qualifications": 20}, intake_status="open"))
        db.commit()


def serve():
    from app.integrations.ai import get_providers
    from app.main import app
    import uvicorn
    app.dependency_overrides[get_providers] = lambda: Profiles()
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")


async def drain():
    processor = CVWorker(SessionLocal, Profiles())
    processor.recover()
    while await processor.run_one():
        pass


def verify():
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from app.db.base import Base
    from app.db.session import engine
    from app.shared.applications.service import cv_path
    from app.shared.applications.worker import ApplicationWorker
    from app.shared.applications.models import ApplicationCV
    with engine.connect() as db:
        assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
    with httpx.Client(base_url="http://127.0.0.1:8000", headers={"X-Requested-With": "NiyogAyna"}, timeout=30) as client:
        def login(role):
            response = client.post("/api/v1/auth/login", json={"email": f"{role}@cv-check.example.com", "password": PASSWORD})
            assert response.status_code == 200, response.text
        login("interviewer")
        job = client.get("/api/v1/cv-workspace/jobs").json()[0]
        prefix = "/api/v1/cv-workspace/jobs/" + job["id"]
        scan = io.BytesIO()
        scanned_image().save(scan, "PDF", resolution=150)
        files = [("files", ("scan.pdf", scan.getvalue(), "application/pdf")),
                 ("files", ("mixed.docx", image_docx(), "application/octet-stream")),
                 ("files", ("broken.pdf", b"%PDF-broken", "application/pdf"))]
        uploaded = client.post(prefix + "/upload", files=files)
        assert uploaded.status_code == 201 and uploaded.json()["stored"] == 3, uploaded.text
        assert client.get(prefix).json()["stats"]["stored"] == 3
        payload = {"provider": "ollama", "model": "synthetic-model"}
        def submit():
            return client.post(prefix + "/extract", json=payload)
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(result.status_code for result in pool.map(lambda _: submit(), range(2)))
        assert statuses == [202, 409], statuses
        first_worker = subprocess.Popen([sys.executable, __file__, "worker"], stdout=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if client.get(prefix).json()["stats"]["running"]:
                    break
                time.sleep(0.2)
            else:
                raise AssertionError("Separate worker did not start extraction")
            late = client.post(prefix + "/upload", files={"files": ("late.pdf", native_pdf("Late Python candidate"), "application/pdf")})
            assert late.json()["stored"] == 1
            queued = client.post(prefix + "/extract", json=payload)
            assert queued.status_code == 202 and queued.json()["sequence"] == 2
            assert client.post("/api/v1/auth/logout").status_code == 204
            assert first_worker.wait(timeout=90) == 0
        finally:
            if first_worker.poll() is None:
                first_worker.kill()
                first_worker.wait()
        login("interviewer")
        workspace = client.get(prefix).json()
        assert workspace["stats"]["text_ready"] == 3 and workspace["stats"]["failed"] == 1
        history = client.get(prefix + "/batches").json()["batches"]
        assert [row["sequence"] for row in history] == [2, 1]
        assert history[0]["status"] == "completed" and history[1]["status"] == "completed_with_errors"
        for row in uploaded.json()["results"][:2]:
            detail = client.get(prefix + "/files/" + row["cv_id"]).json()
            assert detail["profile"] is None and any(s["method"] == "ocr" and "python" in s["text"].casefold() for s in detail["sections"]), detail
            assert "application" not in detail
        assert client.post(prefix + "/analyze", json=payload).status_code == 202
        assert subprocess.run([sys.executable, __file__, "worker"], timeout=90).returncode == 0
        assert client.get(prefix).json()["stats"]["ready"] == 3
        for file_type in ["pdf", "docx"]:
            result = client.post(prefix + "/synthetic", json={"count": 3, "file_type": file_type, "matched_percent": 34, "close_percent": 33, "scanned_percent": 34, "relevant_skills": "Python, PostgreSQL, Vue"})
            assert result.status_code == 201, result.text
            generated = result.json()
            assert generated["distribution"] == {"matching": 1, "close": 1, "unrelated": 1}
            assert client.get(prefix + f"/synthetic/{generated['set_id']}/download").status_code == 200
            assert client.post(prefix + "/extract", json={}).status_code == 202
            assert subprocess.run([sys.executable, __file__, "worker"], timeout=90).returncode == 0
            for file in generated["files"]:
                detail = client.get(prefix + "/files/" + file["id"]).json()
                assert detail["text_status"] == "ready", detail["error_message"]
                assert any("fictional" in section["text"].lower() for section in detail["sections"])
                if file["synthetic_details"]["image_based"]:
                    assert any(section["method"] == "ocr" for section in detail["sections"])
        cancelled = client.post(prefix + "/analyze", json=payload).json()
        assert client.post(prefix + f"/batches/{cancelled['id']}/cancel").status_code == 200
        assert all(file["analysis_status"] == "cancelled" for file in client.get(prefix).json()["files"] if file["source"] == "synthetic")
        with SessionLocal() as db:
            for cv in db.scalars(select(ApplicationCV)):
                assert cv_path(cv.id, cv.file_type).stat().st_mode & 0o777 == 0o600
        login("candidate")
        application = client.post("/api/v1/candidate/jobs/" + job["id"] + "/apply").json()
        candidate_path = "/api/v1/candidate/applications/" + application["id"]
        attached = client.post(candidate_path + "/cv", files={"file": ("candidate.docx", image_docx(), "application/octet-stream")})
        assert attached.status_code == 202 and attached.json()["status"] == "stored"
        own = client.get(candidate_path).json()
        assert own["status"] == "submitted" and "profile" not in own["cv"] and "sections" not in own["cv"]
        assert client.get(prefix).status_code == 403
        login("interviewer")
        assert client.post(prefix + "/extract", json=payload).status_code == 202
        assert subprocess.run([sys.executable, __file__, "worker"], timeout=90).returncode == 0
        assert client.request("DELETE", "/api/v1/jobs/" + job["id"], json={"base_version": 1}).status_code == 204
        ApplicationWorker(SessionLocal).cleanup()
        with SessionLocal() as db:
            assert db.scalar(select(ApplicationCV)) is None
        assert not list(cv_path(UUID(job["id"])).parent.glob("*.pdf")) and not list(cv_path(UUID(job["id"])).parent.glob("*.docx"))
    print("PASS: PostgreSQL metadata, concurrent queue uniqueness, worker after logout, separate text/AI steps, PDF/DOCX OCR, synthetic native/image datasets and ZIP, batch cancellation, candidate privacy, 0600 files and cleanup")


if __name__ == "__main__":
    guard()
    {"seed": seed, "serve": serve, "worker": lambda: asyncio.run(drain()), "verify": verify}[sys.argv[1]]()
