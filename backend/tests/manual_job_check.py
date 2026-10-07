import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    parser = argparse.ArgumentParser(description="Check a real local Ollama RAG job with synthetic data")
    parser.add_argument("--model", required=True)
    parser.add_argument("--url", default="http://localhost:11434")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        temporary = Path(directory)
        os.environ["DATABASE_URL"] = "sqlite:///" + (temporary / "job.db").as_posix()
        os.environ["DOCUMENT_STORAGE_DIR"] = str(temporary / "documents")
        os.environ["LOG_DIR"] = str(temporary / "logs")
        os.environ["OLLAMA_BASE_URL"] = args.url
        os.environ["SESSION_COOKIE_SECURE"] = "false"
        os.environ["AI_TIMEOUT_SECONDS"] = "180"
        from alembic import command
        from alembic.config import Config
        from fastapi.testclient import TestClient
        from app.main import app
        from app.db.session import SessionLocal, engine
        from app.modules.auth.models import User
        from app.modules.auth.security import hash_password
        from app.modules.documents.models import CompanyDocument, DocumentChunk
        command.upgrade(Config("alembic.ini"), "head")
        with SessionLocal() as db:
            db.add(User(email="synthetic@example.com", full_name="Synthetic Interviewer", role="interviewer", password_hash=hash_password("synthetic-password-123")))
            document = CompanyDocument(scope="company", filename="synthetic-overview.docx", file_type="docx", size_bytes=100,
                                       status="ready", progress=100, chunk_count=1)
            db.add(document)
            db.flush()
            db.add(DocumentChunk(document_id=document.id, position=1, location="Paragraph 1", text="Sample Company builds web applications for business customers.\nDefault job location: Dhaka.\nDefault employment type: Full-time.\nDefault workplace: Hybrid.\nFrontend Developer salary: BDT 80,000-100,000 per month.",
                                 terms={"company": 1, "web": 1, "applications": 1, "business": 1, "customers": 1}))
            db.commit()
        process = None
        try:
            with TestClient(app, headers={"X-Requested-With": "NiyogAyna"}) as client:
                assert client.post("/api/v1/auth/login", json={"email": "synthetic@example.com", "password": "synthetic-password-123"}).status_code == 200
                response = client.post("/api/v1/jobs/generate", json={"title": "Frontend Developer", "requirements": "Build Vue applications. Required Vue and JavaScript skills. Minimum 3 years of experience. Use the provided company policy for job details. Relevant degree or equivalent experience.", "provider": "ollama", "model": args.model})
                if response.status_code != 202:
                    raise RuntimeError("Could not queue the synthetic draft: " + response.text)
                job_id = response.json()["id"]
                worker_code = """
import asyncio
import httpx
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.db.session import SessionLocal, engine
from app.integrations.ai import Providers
from app.workflows.worker import Worker
async def check():
    setup_logging("worker")
    settings = get_settings()
    async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
        await Worker(SessionLocal, Providers(client, settings, SessionLocal), settings).run_one()
    engine.dispose()
asyncio.run(check())
"""
                process = subprocess.Popen([sys.executable, "-c", worker_code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                deadline = time.monotonic() + 570
                while time.monotonic() < deadline:
                    detail = client.get("/api/v1/jobs/" + job_id + "/detail").json()
                    if detail["generation_status"] in {"succeeded", "failed"}:
                        break
                    if process.poll() is not None:
                        raise RuntimeError("Worker exited before completion")
                    time.sleep(0.5)
                expected_details = {"location": "Dhaka", "employment_type": "Full-time", "workplace": "Hybrid", "salary": "BDT 80,000-100,000 per month"}
                normalize = lambda value: " ".join(value.casefold().split()).rstrip(".") if value else None
                policy_details_verified = bool(detail.get("sections")) and {key: normalize(value) for key, value in detail["sections"]["job_details"].items()} == {key: normalize(value) for key, value in expected_details.items()}
                stages = [event["stage"] for event in client.get("/api/v1/jobs/" + job_id + "/events").json()]
                print({"status": detail["generation_status"], "progress": detail["generation_progress"], "attempts": detail["generation"]["attempts"],
                       "output_chars": detail["generation"]["output_chars"], "version": detail["current_version"], "stages": list(dict.fromkeys(stages)),
                       "error_code": detail["generation"]["error_code"], "policy_details_verified": policy_details_verified})
                if detail["generation_status"] != "succeeded" or not detail["sections"] or not detail["sources"] or not policy_details_verified:
                    print({"synthetic_policy_details": detail["sections"]["job_details"] if detail["sections"] else None})
                    raise RuntimeError("Structured draft verification failed")
        finally:
            if process:
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    process.wait(timeout=10)
            engine.dispose()
            from app.core.logging import logger
            for handler in logger.handlers[:]:
                logger.removeHandler(handler)
                handler.close()


if __name__ == "__main__":
    main()
