import asyncio
import io
import json
import logging
from pathlib import Path
from uuid import UUID
from app.core.config import Settings
from app.core.logging import JsonFormatter, log_event, logger
from app.db.session import get_db
from app.main import app
from app.modules.cv_workspace.screening.analysis import score_cv, scoring_sections
from test_screening import FakeScorer, WEIGHTS


def test_unexpected_failure_has_safe_json_request_id_and_no_sensitive_log(client):
    original = app.dependency_overrides[get_db]
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    def broken():
        raise RuntimeError("PRIVATE-CV applicant@example.invalid gsk_private_api_key")
    app.dependency_overrides[get_db] = broken
    try:
        response = client.get("/api/v1/jobs?private=PRIVATE-QUERY")
        assert response.status_code == 500
        assert response.json()["detail"].startswith("Request could not be completed")
        assert UUID(response.headers["X-Request-ID"])
        assert response.headers["Cache-Control"] == "no-store"
        assert "PRIVATE" not in response.text + output.getvalue()
        assert "applicant@" not in output.getvalue()
        assert "RuntimeError" in output.getvalue()
    finally:
        app.dependency_overrides[get_db] = original
        logger.removeHandler(handler)


def test_structured_metadata_redacts_free_text_credentials_and_nonfinite_numbers():
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    try:
        log_event("PRIVATE CV CONTENT", "person@example.invalid", provider="gsk_credential", job_id="candidate name",
            model="private model prompt", route="/api/jobs?password=value", duration_ms=float("nan"))
        row = json.loads(output.getvalue())
        assert row["event"] == row["tag"] == row["provider"] == row["job_id"] == row["route"] == row["duration_ms"] == "redacted"
        assert "model" not in row
    finally:
        logger.removeHandler(handler)


def test_scoring_filters_protected_traits_in_both_cv_and_job():
    quote = "Python SQL engineering for five years. BSc Computer Science."
    sections = [{"location": "page 1", "text": "\n".join(["Fictional Alex", "Age: 32", "DOB: 1994-01-01", "I am female", "Nationality: fictional", quote])}]
    cleaned = scoring_sections(sections, {"name": "Fictional Alex"}, {})
    assert quote in str(cleaned)
    assert not any(word in str(cleaned) for word in ["32", "1994", "female", "Nationality", "Fictional Alex"])
    class Capture(FakeScorer):
        async def stream_text(self, provider, model, prompt, **kwargs):
            job_data = prompt.split("APPROVED JOB:\n")[1].split("CV JOB EVIDENCE:\n")[0]
            assert "Age" not in job_data and "female" not in job_data
            assert "Python engineering" in job_data
            async for part in super().stream_text(provider, model, prompt, **kwargs):
                yield part
    result = asyncio.run(score_cv(Capture(), "ollama", "test-model", {"title": "Engineer", "description": "Python engineering\nAge: 25\nGender: female"}, sections,
        {"name": "Fictional Alex"}, {}, WEIGHTS, 30))
    assert result["total_score"] == 80


def test_dependency_pins_secret_defaults_and_persistent_volumes():
    root = Path(__file__).resolve().parents[2]
    requirements = (root / "backend/requirements.txt").read_text()
    assert all("==" in line for line in requirements.splitlines() if line and not line.startswith(("#", "-")))
    package = json.loads((root / "frontend/package.json").read_text())
    lock = json.loads((root / "frontend/package-lock.json").read_text())
    for group in ["dependencies", "devDependencies"]:
        assert package[group] == lock["packages"][""][group]
        assert all(version[0].isdigit() for version in package[group].values())
    settings = Settings(_env_file=None)
    assert Settings.model_fields["cv_storage_dir"].default == "data/cvs"
    assert all(not getattr(settings, field).get_secret_value() for field in ["gemini_api_key", "groq_api_key", "assemblyai_api_key", "smtp_password", "postgres_password"])
    text = (root / "compose.yaml").read_text()
    assert "postgres_data:/var/lib/postgresql/data" in text
    assert "candidate_cvs:/app/data/cvs" in text
    assert "company_documents:/app/data/company_documents" in text
    assert "${POSTGRES_PASSWORD:?" in text
