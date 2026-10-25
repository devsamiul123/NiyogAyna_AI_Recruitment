from app.modules.admin.workflow_diagrams import router as diagrams
from test_auth import login


def test_diagrams_are_admin_only(anonymous_client):
    path = "/api/v1/admin/workflow-diagrams"
    assert anonymous_client.get(path).status_code == 401
    for role in ["interviewer", "candidate"]:
        login(anonymous_client, role)
        assert anonymous_client.get(path).status_code == 403


def test_mermaid_uses_existing_workflows_without_execution(admin_client, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Workflow execution is forbidden during diagram generation")
    from langgraph.pregel import Pregel
    monkeypatch.setattr(Pregel, "invoke", forbidden)
    monkeypatch.setattr(Pregel, "ainvoke", forbidden)
    response = admin_client.get("/api/v1/admin/workflow-diagrams")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert {row["id"] for row in response.json()} == {"text_request", "job_description", "interview_analysis", "cv_processing", "interview_review", "requirement_feasibility"}
    for row in response.json():
        factory = diagrams.REGISTRY[row["id"]][1]
        if factory is None:
            assert row["mermaid"].startswith("flowchart LR")
            continue
        if factory is diagrams.build_feasibility_graph:
            graph = factory(None, None, "live", [])
        elif factory is diagrams.build_job_description_graph:
            graph = factory(None, None, None, None)
        elif factory is diagrams.build_interview_analysis_graph:
            graph = factory(None)
        else:
            graph = factory(None, None, None)
        assert row["mermaid"] == graph.get_graph().draw_mermaid()
        assert set(row) == {"id", "title", "mermaid"}
        assert "http://" not in row["mermaid"] and "https://" not in row["mermaid"]
    assert admin_client.get("/api/v1/admin/workflow-diagrams/ai_request/image.svg").status_code == 404


def test_mermaid_includes_real_conditional_routes(admin_client):
    source = diagrams.workflow_diagram("job_description")["mermaid"]
    assert "validate -.-> recommend;" in source and "generate -.-> retry;" in source
    assert "generate -.-> prepare;" not in source
    assert source == diagrams.workflow_diagram("job_description")["mermaid"]


def test_pipeline_diagrams_follow_current_coordinator_stages():
    from app.modules.cv_workspace.workflow.service import STAGES
    from app.modules.analysis_reports.batches.service import INTERVIEW_STEPS
    for key, stages in [("cv_processing", STAGES), ("interview_review", INTERVIEW_STEPS)]:
        source = diagrams.workflow_diagram(key)["mermaid"]
        assert [source.index(stage + '[') for stage in stages] == sorted(source.index(stage + '[') for stage in stages)


def test_definition_failures_return_safe_message(admin_client, monkeypatch):
    def broken(key):
        raise RuntimeError("PRIVATE DETAILS")
    monkeypatch.setattr(diagrams, "workflow_diagram", broken)
    response = admin_client.get("/api/v1/admin/workflow-diagrams")
    assert response.status_code == 503 and "PRIVATE" not in response.text
