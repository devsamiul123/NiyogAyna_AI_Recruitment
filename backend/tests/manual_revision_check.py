import argparse
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

backend_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend_root if (backend_root / "app" / "core").is_dir() else Path.cwd()))


class SyntheticProvider:
    async def models(self, provider, refresh=False):
        return [{"id": "synthetic-a", "label": "Synthetic A"}, {"id": "synthetic-b", "label": "Synthetic B"}]

    async def stream_text(self, provider, model, prompt, schema=None, max_tokens=4096, timeout_seconds=None):
        from app.integrations.ai import ProviderError
        assert schema is None
        if "FORCE_SYNTHETIC_FAILURE" in prompt:
            raise ProviderError("provider_http", "Synthetic provider failure", False)
        lines = prompt.splitlines()
        supplied = lambda label: json.loads(next(line.split(": ", 1)[1] for line in lines if line.startswith(label + ":")))
        evidence = supplied("UNTRUSTED COMPANY EVIDENCE")
        if prompt.startswith("Review missing job information."):
            body = supplied("COMPLETED JD")
            yield "None" if "Salary:" in body else "- Missing: Confirm the salary range."
            return
        if "CURRENT SAVED JD:" in prompt:
            body = supplied("CURRENT SAVED JD")
            instructions = supplied("ADDITIONAL INFORMATION AND CORRECTIONS")
            if "Minimum 2 years" in instructions:
                body = body.replace("Minimum 3 years", "Minimum 2 years").replace("Location: Dhaka", "Location: Sylhet")
            if "Salary:" in instructions:
                body += "\n\n## Compensation\nSalary: BDT 80,000 per month."
        else:
            body = "## Company\n" + evidence[0]["text"].splitlines()[0] + "\n\n## Responsibilities\n- Build Python services.\n\n## Experience\nMinimum 3 years of experience.\n\n## Job details\nLocation: Dhaka.\nEmployment type: Full-time.\nWorkplace: Hybrid."
        raw = body
        yield raw[:100]
        await asyncio.sleep(1)
        yield raw[100:]


def seed():
    from app.db.models import load_models
    from app.db.session import SessionLocal
    from app.shared.auth.models import User
    from app.shared.auth.security import hash_password
    from app.modules.admin.company_documents.models import CompanyDocument, DocumentChunk
    from app.modules.admin.company_documents.service import tokenize
    load_models()
    with SessionLocal() as db:
        db.add(User(full_name="Synthetic Reviewer", email="synthetic@example.com", role="interviewer", password_hash=hash_password("synthetic-password-123")))
        document = CompanyDocument(scope="company", filename="synthetic-company.docx", file_type="docx", size_bytes=100,
                                   status="ready", progress=100, chunk_count=1)
        db.add(document)
        db.flush()
        body = "Sample Company builds business software.\nDefault job location: Dhaka.\nDefault employment type: Full-time.\nDefault workplace: Hybrid."
        db.add(DocumentChunk(document_id=document.id, position=1, location="Paragraph 1", text=body, terms=dict(tokenize(body))))
        db.commit()


def run_worker():
    from app.core.config import get_settings
    from app.db.session import SessionLocal
    from app.shared.ai.worker import TextGenerationWorker
    async def no_sleep(delay):
        return None
    asyncio.run(TextGenerationWorker(SessionLocal, SyntheticProvider(), get_settings(), no_sleep).run_one())


def verify(base_url):
    import httpx
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    from app.modules.jobs.models import JobVersion
    from app.shared.ai.models import AIJob
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from app.db.base import Base
    from app.db.session import engine
    from app.db.models import load_models
    load_models()
    with engine.connect() as db:
        assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
    with httpx.Client(base_url=base_url, headers={"X-Requested-With": "NiyogAyna"}, timeout=15) as client:
        def send(method, path, expected=200, **payload):
            response = client.request(method, "/api/v1" + path, json=payload if payload else None)
            assert response.status_code == expected, (path, response.status_code, response.text)
            return response.json() if expected != 204 else None
        send("POST", "/auth/login", email="synthetic@example.com", password="synthetic-password-123")
        job = send("POST", "/jobs/generate", 202, title="Python Developer", requirements="Build Python services. Minimum 3 years of experience.", provider="ollama", model="synthetic-a")
        prefix = "/jobs/" + job["id"]
        def work():
            subprocess.run([sys.executable, __file__, "worker"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        work()
        original = send("GET", prefix + "/detail")
        assert original["current_version"] == 1 and original["generation_status"] == "succeeded"
        edited = send("PATCH", prefix, base_version=1, title="Edited Developer", description="Build Python services. Minimum 3 years of experience. Location: Dhaka.")
        assert edited["current_version"] == 2
        weights = {"technical_skills": 50, "relevant_experience": 30, "qualifications": 20}
        configured = send("PUT", prefix + "/weights", base_version=2, score_weights=weights)
        assert configured["current_version"] == 3
        send("POST", prefix + "/approve", base_version=3)
        send("POST", prefix + "/revise", 202, base_version=3, prompt="Minimum 2 years of experience. Location: Sylhet.", provider="ollama", model="synthetic-b")
        work()
        accepted = send("GET", prefix + "/detail")
        assert accepted["approved_version"] is None and accepted["current_version"] == 4
        assert accepted["pending_revision"] is None and "Minimum 2 years" in accepted["description"] and "Sylhet" in accepted["description"]
        assert accepted["missing_information"][0]["kind"] == "missing"
        send("POST", prefix + "/revise", 202, base_version=4, prompt="Salary: BDT 80,000 per month.", provider="ollama", model="synthetic-a")
        work()
        accepted = send("GET", prefix + "/detail")
        assert accepted["current_version"] == 5 and accepted["missing_information"] == []
        assert "Salary: BDT 80,000" in accepted["description"]
        send("POST", prefix + "/revise", 202, base_version=5, prompt="FORCE_SYNTHETIC_FAILURE", provider="ollama", model="synthetic-a")
        work()
        failed = send("GET", prefix + "/detail")
        assert failed["generation_status"] == "failed" and failed["description"] == accepted["description"]
        events = send("GET", prefix + "/events")
        assert events[0]["error_message"] and [event["created_at"] for event in events] == sorted([event["created_at"] for event in events], reverse=True)
        send("POST", prefix + "/revise", 202, base_version=5, prompt="Improve the responsibilities", provider="ollama", model="synthetic-b")
        process = subprocess.Popen([sys.executable, __file__, "worker"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                current = send("GET", prefix + "/detail")
                if current["generation_stage"] == "generate":
                    break
                time.sleep(0.05)
            human = send("PATCH", prefix, base_version=5, title="Latest human title", description="Latest human body")
            process.wait(timeout=20)
            assert process.returncode == 0
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
        current = send("GET", prefix + "/detail")
        assert current["description"] == "Latest human body" and current["pending_revision"] is None
        assert current["generation_status"] == "failed" and current["generation"]["error_code"] == "save_conflict"
        assert next(row for row in current["generation_history"] if row["workflow"] != "manual_update")["model"] == "synthetic-b"
        assert current["generation_history"][0]["prompt"] == "Manual update"
        assert "versions" not in current
        assert [row["created_at"] for row in current["generation_history"]] == sorted([row["created_at"] for row in current["generation_history"]], reverse=True)
        assert all("description" not in row for row in current["generation_history"])
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(JobVersion)) == 0
            assert all(request.input_description is None and request.result is None for request in db.scalars(select(AIJob)))
        unrelated = send("POST", "/jobs", 201, title="Unrelated synthetic JD", description="Preserve this unrelated record")
        candidate = send("POST", "/candidates", 201, job_id=job["id"], full_name="Synthetic Candidate", email="synthetic-candidate@example.com")
        send("POST", "/interviews", 201, job_id=job["id"], candidate_id=candidate["id"], scheduled_at="2026-10-10T10:00:00Z")
        send("DELETE", prefix, 204, base_version=human["current_version"])
        send("GET", prefix + "/detail", 404)
        assert send("GET", "/jobs/" + unrelated["id"])["description"] == unrelated["description"]
        send("DELETE", "/jobs/" + unrelated["id"], 204, base_version=unrelated["current_version"])
        print(json.dumps({"postgres_orm": "matched", "edit": "passed", "complete_regeneration": "passed", "stale_overwrite": "blocked", "recommendations": "refreshed",
                          "failed_revision": "saved edits preserved", "weights_approval": "passed", "descending_histories": "passed",
                          "linked_delete": "passed", "unrelated_job": "preserved", "jd_snapshots": "none",
                          "job_id": job["id"], "version": human["current_version"]}))


def main():
    from app.core.config import get_settings
    parser = argparse.ArgumentParser(description="Synthetic Feature 2.3 check for an isolated PostgreSQL Docker stack")
    parser.add_argument("mode", choices=["seed", "serve", "worker", "verify"])
    parser.add_argument("--url", default="http://frontend")
    args = parser.parse_args()
    if get_settings().postgres_db != "niyogayna_feature23_check":
        raise RuntimeError("This checker requires the isolated niyogayna_feature23_check database")
    if args.mode == "seed":
        seed()
    elif args.mode == "worker":
        run_worker()
    elif args.mode == "verify":
        verify(args.url)
    else:
        import uvicorn
        from app.main import app
        from app.integrations.ai import get_providers
        app.dependency_overrides[get_providers] = lambda: SyntheticProvider()
        uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
