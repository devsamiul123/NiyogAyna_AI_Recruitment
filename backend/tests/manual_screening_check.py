import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import httpx
import uvicorn
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select, text, func
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
from app.integrations.ai import get_providers
from app.shared.auth.models import User
from app.shared.auth.security import hash_password
from app.modules.jobs.models import Job
from app.shared.applications.models import ApplicationCV
from app.shared.applications.service import cv_path
from app.modules.cv_workspace.collection.extract import extract_cv
from app.modules.cv_workspace.collection.synthetic import render_pdf, render_docx
from app.modules.cv_workspace.screening.embeddings import Embeddings
from app.modules.cv_workspace.screening.models import CVVectorChunk, ScoringItem
from app.modules.cv_workspace.screening.worker import ScreeningWorker
from app.modules.cv_workspace.screening.analysis import EMAIL

assert get_settings().postgres_db == "niyogayna_feature26_check", "Synthetic database only"
WEIGHTS = {"technical_skills": 50, "relevant_experience": 30, "qualifications": 20}
JD = """## Requirements
Python backend development with FastAPI and SQL databases.
Build REST APIs with automated tests and Docker deployments.
Bachelor degree in Computer Science or equivalent software engineering experience."""


class FictionalScorer:
    async def models(self, provider, refresh=False):
        return [{"id": "fictional-qa-model"}]

    async def stream_text(self, provider, model, prompt, **kwargs):
        await asyncio.sleep(1)
        if "CONTACT EVIDENCE:\n" in prompt:
            source = prompt.split("CONTACT EVIDENCE:\n", 1)[1]
            name = next(
                name
                for name in ["Alex Morgan", "Taylor Quinn", "Robin Casey", "Morgan Lee", "Casey Smith", "Jordan Avery"]
                if name in source
            )
            yield json.dumps({"name": name, "email": EMAIL.search(source).group(), "phone": None, "address": None})
        elif "CV JOB EVIDENCE:\n" in prompt:
            sections = json.loads(prompt.split("CV JOB EVIDENCE:\n", 1)[1])
            quote = next(
                line for section in sections for line in section["text"].splitlines() if "ENGINEERING:" in line
            )
            scores = [92, 85, 80] if "five years" in quote else [78, 68, 80] if "three years" in quote else [65, 55, 60]
            data = {}
            for key, score in zip(WEIGHTS, scores):
                data.update(
                    {
                        key + "_score": score,
                        key
                        + "_reason": "The CV explicitly documents relevant work. Review remaining requirement gaps in the original evidence.",
                        key + "_evidence": quote,
                    }
                )
            data.update(
                exceptional_highlight="Delivered API projects supported by documented engineering experience.",
                exceptional_evidence=quote,
            )
            yield json.dumps(data)
        else:
            yield json.dumps(
                {
                    "personal_info": None,
                    "skills": "Fictional engineering skills",
                    "education": None,
                    "experience": None,
                    "projects": None,
                    "certifications": None,
                    "extracurricular": None,
                    "others": None,
                }
            )


def seed():
    with SessionLocal() as db:
        if db.scalar(select(User.id)):
            return
        user = User(
            email="interviewer@example.com",
            full_name="Screening QA",
            role="interviewer",
            password_hash=hash_password("synthetic-screening-password"),
        )
        db.add(user)
        db.flush()
        job = Job(
            owner_id=user.id,
            title="Backend Software Engineer",
            description=JD,
            current_version=1,
            approved_version=1,
            approved_at=datetime.now(timezone.utc),
            score_weights=WEIGHTS,
        )
        db.add(job)
        db.flush()
        examples = [
            (
                "Alex Morgan",
                "ENGINEERING: Python backend engineer with five years delivering FastAPI REST APIs, SQL PostgreSQL, automated tests and Docker deployments. BSc Computer Science.",
            ),
            (
                "Taylor Quinn",
                "ENGINEERING: Python developer with three years creating FastAPI REST APIs, SQL databases, testing and Docker. Bachelor degree in Computer Science.",
            ),
            (
                "Robin Casey",
                "ENGINEERING: Java software developer with two years building REST APIs and SQL databases. Learning Python. Diploma in Software Engineering.",
            ),
            (
                "Morgan Lee",
                "ENGINEERING: Junior Python engineer, six months building small API projects and SQLite databases. Computer Science coursework.",
            ),
            (
                "Casey Smith",
                "Culinary baker with five years preparing breads, cakes and pastries. Food hygiene and inventory management. Certificate in Culinary Arts.",
            ),
            (
                "Jordan Avery",
                "Retail cashier serving customers, processing sales and restocking clothing. High school diploma. No software development work.",
            ),
        ]
        for index, (name, evidence) in enumerate(examples, 1):
            rows = [
                ("Personal information", name + "\nfictional-" + str(index) + "@example.invalid"),
                ("Experience and qualifications", evidence),
            ]
            kind = "pdf" if index % 2 else "docx"
            data = render_pdf(rows) if kind == "pdf" else render_docx(rows)
            cv = ApplicationCV(
                job_id=job.id,
                uploaded_by=user.id,
                source="synthetic",
                file_type=kind,
                filename=name.replace(" ", "-") + "." + kind,
                size_bytes=len(data),
            )
            db.add(cv)
            db.flush()
            path = cv_path(cv.id, kind)
            path.write_bytes(data)
            path.chmod(0o600)
            cv.sections = extract_cv(path, kind)
            cv.text_status, cv.status, cv.stage, cv.screening_revision = "ready", "text_ready", "complete", 1
            cv.profile = {
                "personal_info": rows[0][1],
                "skills": evidence,
                "education": "See original qualification evidence.",
                "experience": evidence,
                "projects": None,
                "certifications": None,
                "extracurricular": None,
                "others": None,
            }
            cv.analysis_status = "ready"
        db.commit()
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'")) == "0.8.7"
        difference = compare_metadata(MigrationContext.configure(connection), Base.metadata)
        assert not difference, difference
    print("Isolated PostgreSQL seed and migration metadata verified")


original_lifespan = app.router.lifespan_context


@asynccontextmanager
async def lifespan(application):
    async with original_lifespan(application):
        async with httpx.AsyncClient() as client:
            stop = asyncio.Event()
            worker = ScreeningWorker(SessionLocal, Embeddings(client), FictionalScorer())
            task = asyncio.create_task(worker.run(stop))
            try:
                yield
            finally:
                stop.set()
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


def serve():
    app.dependency_overrides[get_providers] = lambda: FictionalScorer()
    app.router.lifespan_context = lifespan
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")


def verify():
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(CVVectorChunk)) > 0
        scores = db.scalars(select(ScoringItem).where(ScoringItem.status == "ready")).all()
        assert scores
        for item in scores:
            cv = db.get(ApplicationCV, item.cv_id)
            assert item.match_snapshot["label"] in {"matching", "close"}
            assert cv.screening_contact["email"] and cv.screening_contact["name"]
            assert item.result["profile"]
        print(
            json.dumps(
                {
                    "actual_pgvector_chunks": db.scalar(select(func.count()).select_from(CVVectorChunk)),
                    "grounded_ranked_contacts": len(scores),
                }
            )
        )


def exercise():
    import time
    from concurrent.futures import ThreadPoolExecutor
    from uuid import UUID
    from app.modules.cv_workspace.screening.models import CVVectorDocument, SemanticSearch, SemanticMatch, ScoringBatch

    headers = {"X-Requested-With": "NiyogAyna"}
    with httpx.Client(base_url="http://127.0.0.1:8000", headers=headers, timeout=30) as client:
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "interviewer@example.com", "password": "synthetic-screening-password"},
            ).status_code
            == 200
        )
        job = client.post("/api/v1/jobs", json={"title": "Isolated screening concurrency", "description": JD}).json()
        job_id = job["id"]
        path = "/api/v1/jobs/" + job_id
        assert client.put(path + "/weights", json={"base_version": 1, "score_weights": WEIGHTS}).status_code == 200
        assert client.post(path + "/approve", json={"base_version": 2}).status_code == 200
        prefix = "/api/v1/cv-workspace/screening/jobs/" + job_id
        with SessionLocal() as db:
            originals = db.scalars(select(ApplicationCV).where(ApplicationCV.job_id != UUID(job_id))).all()
            templates = [cv for cv in originals if cv.filename.startswith(("Alex-", "Robin-", "Casey-"))]
        ids = []
        for original in templates:
            data = cv_path(original.id, original.file_type).read_bytes()
            response = client.post(
                "/api/v1/cv-workspace/jobs/" + job_id + "/upload",
                files={"files": (original.filename.replace(". ", "."), data, "application/octet-stream")},
            )
            assert response.status_code == 201, response.text
            cv_id = response.json()["results"][0]["cv_id"]
            with SessionLocal() as db:
                cv = db.get(ApplicationCV, UUID(cv_id))
                cv.sections, cv.profile = original.sections, original.profile
                cv.text_status, cv.status, cv.stage, cv.screening_revision = "ready", "text_ready", "complete", 1
                db.commit()
            ids.append(cv_id)
        cookies = dict(client.cookies)

        def submit(suffix, body):
            with httpx.Client(
                base_url="http://127.0.0.1:8000", headers=headers, cookies=cookies, timeout=30
            ) as concurrent:
                return concurrent.post(prefix + suffix, json=body)

        with ThreadPoolExecutor(max_workers=3) as pool:
            responses = list(pool.map(lambda _: submit("/search", {}), range(3)))
        assert sorted(response.status_code for response in responses) == [202, 409, 409]
        client.post("/api/v1/auth/logout")

        def await_finished(model):
            for _ in range(120):
                with SessionLocal() as db:
                    rows = db.scalars(select(model).where(model.job_id == UUID(job_id))).all()
                    if rows and all(row.status not in {"queued", "running"} for row in rows):
                        return
                time.sleep(0.5)
            raise AssertionError("Persistent screening did not complete after logout")

        await_finished(SemanticSearch)
        assert client.get(prefix).status_code == 401
        client.post(
            "/api/v1/auth/login", json={"email": "interviewer@example.com", "password": "synthetic-screening-password"}
        )
        workspace = client.get(prefix).json()
        assert (
            workspace["search"]["counts"]["matching"] == 1
            and workspace["search"]["counts"]["close"] == 1
            and workspace["search"]["counts"]["unmatched"] == 1
        )
        assert (
            client.post(
                prefix + "/score",
                json={
                    "search_id": workspace["search"]["id"],
                    "cv_ids": ids,
                    "provider": "ollama",
                    "model": "fictional-qa-model",
                },
            ).status_code
            == 409
        )
        payload = {
            "search_id": workspace["search"]["id"],
            "cv_ids": workspace["eligible_ids"],
            "provider": "ollama",
            "model": "fictional-qa-model",
        }
        cookies = dict(client.cookies)
        with ThreadPoolExecutor(max_workers=3) as pool:
            responses = list(pool.map(lambda _: submit("/score", payload), range(3)))
        assert sorted(response.status_code for response in responses) == [202, 409, 409]
        client.post("/api/v1/auth/logout")
        await_finished(ScoringBatch)
        client.post(
            "/api/v1/auth/login", json={"email": "interviewer@example.com", "password": "synthetic-screening-password"}
        )
        ranking = client.get(prefix + "/ranking").json()
        assert ranking["scored_total"] == 2 and ranking["email_available"] == 2
        assert client.get(prefix + "/ranking/export").status_code == 200
        assert client.request("DELETE", path, json={"base_version": 2}).status_code == 204
        with SessionLocal() as db:
            for model in [CVVectorDocument, SemanticSearch, ScoringBatch, ApplicationCV]:
                assert db.scalar(select(func.count()).select_from(model).where(model.job_id == UUID(job_id))) == 0
            assert db.scalar(select(func.count()).select_from(ApplicationCV)) == 6
        print(
            json.dumps(
                {
                    "pg_concurrent_search": [202, 409, 409],
                    "pg_concurrent_scoring": [202, 409, 409],
                    "logout_completion": True,
                    "unmatched_rejected": True,
                    "job_cascade": True,
                }
            )
        )


{"seed": seed, "serve": serve, "verify": verify, "exercise": exercise}[sys.argv[1]]()
