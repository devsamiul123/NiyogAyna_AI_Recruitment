import argparse
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from contextlib import ExitStack

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def main():
    parser = argparse.ArgumentParser(description="Verify an Ollama job through the API and a separate worker using a temporary database")
    parser.add_argument("--model", required=True)
    parser.add_argument("--url", default="http://localhost:11434")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="niyogayna-ai-check-") as directory, ExitStack() as cleanup:
        cleanup.callback(logging.shutdown)
        os.environ["DATABASE_URL"] = f"sqlite:///{Path(directory) / 'check.db'}"
        os.environ["LOG_DIR"] = str(Path(directory) / "logs")
        os.environ["OLLAMA_BASE_URL"] = args.url
        os.environ["AI_MAX_ATTEMPTS"] = "1"
        from alembic import command
        from alembic.config import Config
        from fastapi.testclient import TestClient
        from app.db.session import SessionLocal, engine
        cleanup.callback(engine.dispose)
        from app.main import app
        from app.shared.auth.models import User
        from app.shared.auth.security import hash_password

        command.upgrade(Config("alembic.ini"), "head")
        with SessionLocal() as db:
            db.add(User(email="check@example.com", full_name="Synthetic AI Check", role="interviewer", password_hash=hash_password("synthetic-check-password")))
            db.commit()
        script = """
import asyncio
import httpx
from app.core.logging import setup_logging
from app.db.session import SessionLocal, engine
from app.integrations.ai import Providers
from app.shared.ai.worker import TextGenerationWorker

async def check():
    setup_logging('worker')
    async with httpx.AsyncClient(timeout=120) as client:
        assert await TextGenerationWorker(SessionLocal, Providers(client)).run_one()
    engine.dispose()

asyncio.run(check())
"""
        with TestClient(app, headers={"X-Requested-With": "NiyogAyna"}) as client:
            assert client.post("/api/v1/auth/login", json={"email": "check@example.com", "password": "synthetic-check-password"}).status_code == 200
            response = client.post("/api/v1/ai/jobs", json={"provider": "ollama", "model": args.model, "prompt": "Reply with a short greeting for a software test."})
            assert response.status_code == 202, response.text
            job = response.json()
            process = subprocess.run([sys.executable, "-c", script], env=os.environ.copy(), capture_output=True, text=True, timeout=150)
            assert process.returncode == 0, process.stderr
            result = client.get(f"/api/v1/ai/jobs/{job['id']}").json()
            events = client.get(f"/api/v1/ai/jobs/{job['id']}/events").json()
            print(json.dumps({"status": result["status"], "progress": result["progress"], "attempts": result["attempts"], "stages": [event["stage"] for event in events], "response": result["result"], "error": result["error_message"]}))
            assert result["status"] == "succeeded" and result["progress"] == 100
        engine.dispose()

if __name__ == "__main__":
    main()
