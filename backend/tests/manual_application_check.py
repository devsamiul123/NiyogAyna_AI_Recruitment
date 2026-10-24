import argparse
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from uuid import UUID

sys.path.insert(0, str(Path.cwd()))


def seed():
    from app.db.session import SessionLocal
    from app.shared.auth.models import User
    from app.shared.auth.security import hash_password
    with SessionLocal() as db:
        for role in ["interviewer", "candidate"]:
            db.add(User(full_name="Synthetic " + role, email=role + "@example.com", role=role,
                        password_hash=hash_password("synthetic-password-123")))
        db.commit()


def pdf():
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 250 Td (Synthetic CV Python developer) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def worker(kind):
    import asyncio
    from app.core.config import get_settings
    from app.db.session import SessionLocal
    from app.shared.applications.worker import ApplicationWorker
    from app.modules.jobs.publishing.worker import PostingWorker
    class SyntheticPlatforms:
        async def publish(self, post, mark_sent):
            await mark_sent()
            return {"remote_id": post.id.hex, "post_url": "https://example.test/post/" + post.id.hex}
        async def remove(self, cleanup):
            return None
    if kind == "cv":
        from app.modules.cv_workspace.collection.worker import CVWorker
        from manual_cv_check import Profiles
        processor = CVWorker(SessionLocal, Profiles())
        async def drain():
            while await processor.run_one():
                pass
        asyncio.run(drain())
    else:
        assert asyncio.run(PostingWorker(SessionLocal, SyntheticPlatforms(), get_settings()).run_one())


def verify(url):
    import httpx
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import func, select
    from app.db.base import Base
    from app.db.session import SessionLocal, engine
    from app.shared.applications.models import JobApplication
    from app.shared.applications.service import cv_path
    from app.shared.applications.worker import ApplicationWorker
    from app.modules.jobs.publishing.models import JobPosting
    from app.modules.jobs.publishing.worker import PostingWorker
    with engine.connect() as db:
        assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
    headers = {"X-Requested-With": "NiyogAyna"}
    with httpx.Client(base_url=url + "/api/v1", headers=headers, timeout=20) as client:
        def request(method, path, status=200, **options):
            response = client.request(method, path, **options)
            assert response.status_code == status, (path, response.status_code, response.text)
            return response.json() if status != 204 else None
        request("POST", "/auth/login", json={"email": "interviewer@example.com", "password": "synthetic-password-123"})
        body = "## Responsibilities\nBuild Python services.\n\n## Experience\nMinimum two years.\n\n## Location\nDhaka."
        job = request("POST", "/jobs", 201, json={"title": "Synthetic Developer", "description": body})
        prefix = "/jobs/" + job["id"]
        weights = {"technical_skills": 50, "relevant_experience": 30, "qualifications": 20}
        request("PUT", prefix + "/weights", json={"base_version": 1, "score_weights": weights})
        request("POST", prefix + "/approve", json={"base_version": 2})
        request("PUT", prefix + "/intake", json={"base_version": 2, "status": "open"})
        blogger = request("GET", prefix + "/posting-preview?platform=blogger")
        bluesky = request("GET", prefix + "/posting-preview?platform=bluesky")
        assert body in blogger["text"] and blogger["text"].endswith(blogger["application_url"])
        assert len(bluesky["text"]) <= 300 and body not in bluesky["text"]
        for platform in ["blogger", "bluesky"]:
            post = request("POST", prefix + "/publish", 202, json={"base_version": 2, "platform": platform})
            duplicate = request("POST", prefix + "/publish", 202, json={"base_version": 2, "platform": platform})
            assert post["id"] == duplicate["id"]
            subprocess.run([sys.executable, __file__, "post"], check=True, stdout=subprocess.DEVNULL)
        assert all(post["status"] == "succeeded" for post in request("GET", prefix + "/postings"))
        request("POST", "/auth/logout", 204)
        assert request("GET", "/application-links/" + job["id"])["available"]
        request("GET", "/candidate/jobs", 401)
        request("POST", "/auth/login", json={"email": "candidate@example.com", "password": "synthetic-password-123"})
        cookies = dict(client.cookies)
        def concurrent_apply(_):
            with httpx.Client(base_url=url + "/api/v1", headers=headers, cookies=cookies, timeout=20) as other:
                response = other.post("/candidate/jobs/" + job["id"] + "/apply")
                assert response.status_code == 201, response.text
                return response.json()["id"]
        with ThreadPoolExecutor(max_workers=3) as executor:
            results = list(executor.map(concurrent_apply, range(3)))
        assert len(set(results)) == 1
        application_id = results[0]
        path = "/candidate/applications/" + application_id
        attached = request("POST", path + "/cv", 202, files={"file": ("synthetic.pdf", pdf(), "application/pdf")})
        file_path = cv_path(UUID(attached["id"]))
        assert file_path.stat().st_mode & 0o777 == 0o600
        assert request("GET", path)["status"] == "submitted" and attached["status"] == "stored"
        with SessionLocal() as db:
            from app.modules.cv_workspace.collection.service import queue_extraction
            from app.modules.jobs.service import owned_job
            from app.shared.auth.models import User
            owner = db.scalar(select(User).where(User.role == "interviewer"))
            queue_extraction(db, owned_job(db, UUID(job["id"]), owner.id), "ollama", "synthetic-model")
        subprocess.run([sys.executable, __file__, "cv"], check=True, stdout=subprocess.DEVNULL)
        saved = request("GET", path)
        assert saved["status"] == "submitted" and saved["cv"]["status"] == "text_ready" and saved["submitted_at"]
        assert "sections" not in saved["cv"] and "score" not in saved
        assert client.get(path + "/cv").status_code == 200
        request("POST", "/auth/login", json={"email": "interviewer@example.com", "password": "synthetic-password-123"})
        request("PUT", prefix + "/intake", json={"base_version": 2, "status": "closed"})
        assert not request("GET", "/application-links/" + job["id"])["available"]
        request("DELETE", prefix, 204, json={"base_version": 2})
        ApplicationWorker(SessionLocal).cleanup()
        assert not file_path.exists()
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(JobApplication)) == 0
            assert db.scalar(select(func.count()).select_from(JobPosting)) == 0
        print(json.dumps({"postgres_orm": "matched", "posting_formats": "passed", "synthetic_posting_workers": "passed",
                          "concurrent_application_uniqueness": "passed", "private_cv": "0600", "fresh_cv_worker": "passed",
                          "close_and_delete": "passed", "live_platforms": "not used"}))


if __name__ == "__main__":
    from app.core.config import get_settings
    parser = argparse.ArgumentParser(description="Isolated PostgreSQL Feature 2.4 check with synthetic platform output")
    parser.add_argument("mode", choices=["seed", "serve", "verify", "post", "cv"])
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    if get_settings().postgres_db != "niyogayna_feature24_check":
        raise RuntimeError("This checker requires an isolated niyogayna_feature24_check database")
    if args.mode == "seed":
        seed()
    elif args.mode == "serve":
        import uvicorn
        uvicorn.run("app.main:app", host="0.0.0.0", port=8000, log_level="warning")
    elif args.mode == "verify":
        verify(args.url)
    else:
        worker(args.mode)
