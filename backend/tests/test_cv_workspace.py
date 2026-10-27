from app.shared.applications.models import ApplicationCV
from app.modules.cv_workspace.screening.models import ScoringBatch
from test_assessments import assessment_sources


def test_combined_workspace_orders_current_scores_before_unscored_and_includes_scoring_queue(client, db, assessment_sources):
    values = assessment_sources
    other = ApplicationCV(job_id=values["job"].id, filename="new-file.pdf", size_bytes=100)
    db.add(other)
    batch = db.get(ScoringBatch, values["item"].batch_id)
    batch.status = "queued"
    db.commit()
    path = f"/api/v1/cvs/jobs/{values['job'].id}"
    result = client.get(path + "?limit=1").json()
    assert result["file_count"] == 2
    assert result["files"][0]["id"] == str(values["cv"].id)
    assert result["files"][0]["screening"]["score"] == 80
    assert set(result["files"][0]["screening"]) == {"name", "email", "score", "rank", "stale"}
    assert len(result["scoring_batches"]) == 1
    second = client.get(path + "?limit=1&offset=1").json()
    assert second["files"][0]["id"] == str(other.id)
    assert second["files"][0]["screening"] is None
