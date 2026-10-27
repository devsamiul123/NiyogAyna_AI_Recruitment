import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.integrations.ai import get_providers
from app.main import app
from app.shared.applications.models import ApplicationCV
from app.shared.auth.dependencies import COOKIE_NAME
from app.modules.cv_workspace.workflow.models import CVWorkflowRun
from app.modules.cv_workspace.collection.worker import CVWorker
from app.modules.cv_workspace.workflow.worker import CVWorkflowWorker
from app.modules.cv_workspace.screening.models import ScoringItem, SemanticMatch
from test_auth import login
from test_cvs import upload
from test_documents import docx, pdf
from test_foundation import make_job
from test_interview_sessions import session_setup
from test_screening import FakeScorer, WEIGHTS, worker as screening_worker


class DeliveryProvider(FakeScorer):
    async def stream_text(self, provider, model, prompt, **kwargs):
        if "CV evidence:\n" in prompt:
            yield json.dumps({key: None for key in ["personal_info", "skills", "education", "experience", "projects", "certifications", "extracurricular", "others"]})
        else:
            async for part in super().stream_text(provider, model, prompt, **kwargs):
                yield part


def process(db, provider, identifier):
    sessions = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    parser = CVWorker(sessions, provider)
    scorer = screening_worker(db, provider)
    parser.recover()
    scorer.recover()
    for _ in range(120):
        CVWorkflowWorker(sessions).run_one()
        asyncio.run(parser.run_one())
        asyncio.run(scorer.run_one())
        with sessions() as current:
            run = current.get(CVWorkflowRun, identifier)
            if run.status not in {"queued", "running"}:
                return run.status, run.steps
    raise AssertionError("Delivery workflow did not finish")


def test_twenty_native_cvs_progress_with_signaling_alive_and_survive_reopen(client, db):
    provider = DeliveryProvider()
    app.dependency_overrides[get_providers] = lambda: provider
    call = session_setup(client, db)
    call_path = "/api/v1/interviews/sessions/" + call["id"]
    client.post(call_path + "/join")
    host_token = client.cookies.get(COOKIE_NAME)
    job = make_job(client, "Python delivery verification")
    path = "/api/v1/jobs/" + job["id"]
    assert client.patch(path, json={"base_version": 1, "title": job["title"], "description": "## Requirements\nPython and SQL software engineering experience."}).status_code == 200
    assert client.put(path + "/weights", json={"base_version": 2, "score_weights": WEIGHTS}).status_code == 200
    assert client.post(path + "/approve", json={"base_version": 3}).status_code == 200
    started = perf_counter()
    files = []
    for index in range(20):
        text = ("Alex Match\nalex@example.invalid\nPython SQL engineering for five years. BSc Computer Science." if index < 10
            else "Morgan Close\nmorgan@example.invalid\nJava software engineering for two years. BSc Computer Science." if index < 15
            else "Fictional Bakery Applicant\nBaking food and preparing cakes at a local bakery.") + f"\nSynthetic fixture {index}"
        kind = "pdf" if index % 2 == 0 else "docx"
        files.append(("files", (f"fictional-{index}.{kind}", pdf(text) if kind == "pdf" else docx(text), "application/octet-stream")))
    response = upload(client, job["id"], files)
    assert response.status_code == 201 and response.json()["stored"] == 20, response.text
    workflow = "/api/v1/cv-workspace/workflows/jobs/" + job["id"]
    response = client.post(workflow, json={"provider": "ollama", "model": "test-model"})
    assert response.status_code == 202, response.text
    identifier = UUID(response.json()["id"])
    client.cookies.clear()
    login(client, "candidate")
    client.post(call_path + "/join")
    with client.websocket_connect(call_path + "/signal", headers={"Origin": "http://testserver", "Cookie": f"{COOKIE_NAME}={host_token}"}) as host:
        assert host.receive_json()["role"] == "interviewer"
        with client.websocket_connect(call_path + "/signal", headers={"Origin": "http://testserver"}) as guest:
            assert guest.receive_json()["role"] == "candidate"
            assert host.receive_json()["type"] == "peer-joined"
            with ThreadPoolExecutor(max_workers=1) as pool:
                task = pool.submit(process, db, provider, identifier)
                pings, max_latency = 0, 0
                while not task.done():
                    ping_started = perf_counter()
                    host.send_json({"type": "ping"})
                    assert host.receive_json()["type"] == "pong"
                    guest.send_json({"type": "ping"})
                    assert guest.receive_json()["type"] == "pong"
                    host.send_json({"type": "description", "data": {"type": "offer", "sdp": "v=0"}})
                    assert guest.receive_json()["data"]["type"] == "offer"
                    assert client.get("/health/ready").status_code == 200
                    max_latency = max(max_latency, perf_counter() - ping_started)
                    pings += 1
                    task_done = task.done()
                    if not task_done:
                        try:
                            task.result(timeout=1)
                        except TimeoutError:
                            pass
                status, steps = task.result()
    assert status == "completed", steps
    assert pings > 0
    assert [steps[step]["passed"] for step in ["text", "analysis", "semantic", "scoring"]] == [20, 20, 15, 15]
    db.expire_all()
    assert len(db.scalars(select(ScoringItem).where(ScoringItem.status == "ready")).all()) == 15
    assert len(db.scalars(select(SemanticMatch).where(SemanticMatch.label == "unmatched")).all()) == 5
    assert all(cv.sections and cv.text_status == "ready" for cv in db.scalars(select(ApplicationCV)))
    login(client)
    result = client.get(workflow).json()[0]
    assert result["status"] == "completed" and result["total"] == 20
    print("DELIVERY_METRICS " + json.dumps({"dataset": "20 fictional native CVs (10 PDF, 10 DOCX)", "database": "temporary SQLite", "providers": "deterministic test doubles",
        "seconds": round(perf_counter() - started, 3), "text_passed": 20, "analysis_passed": 20, "semantic_passed": 15, "scored": 15,
        "concurrent_signaling_checks": pings, "max_signaling_and_readiness_seconds": round(max_latency, 3)}))
