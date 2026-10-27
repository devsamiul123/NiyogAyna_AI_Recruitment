import pytest
from app.main import app
from test_auth import login


@pytest.mark.parametrize('canonical,legacy', [
    ('/cv-workspace/jobs', '/cvs/jobs'),
    ('/analysis-reports/interviews', '/post-interview'),
    ('/interviews/sessions', '/interview-sessions'),
])
def test_old_workspace_paths_keep_responses_and_role_guards(client, canonical, legacy):
    current = client.get('/api/v1' + canonical)
    previous = client.get('/api/v1' + legacy)
    assert current.status_code == previous.status_code == 200
    assert current.json() == previous.json()
    login(client, 'candidate')
    expected = 200 if canonical == '/interviews/sessions' else 403
    assert client.get('/api/v1' + canonical).status_code == expected
    assert client.get('/api/v1' + legacy).status_code == expected


def test_openapi_exposes_canonical_workspaces_without_duplicate_legacy_operations():
    schema = app.openapi()
    paths = schema['paths']
    for canonical, legacy in [
        ('/cv-workspace/jobs', '/cvs/jobs'),
        ('/cv-workspace/screening/jobs/{job_id}', '/screening/jobs/{job_id}'),
        ('/analysis-reports/interviews', '/post-interview'),
        ('/analysis-reports/jobs/{job_id}/reviews/{kind}', '/reviews/jobs/{job_id}/{kind}'),
        ('/analysis-reports/assessments/interviews/{interview_id}', '/assessments/interviews/{interview_id}'),
        ('/interviews/sessions', '/interview-sessions'),
        ('/admin/workflow-diagrams', '/admin/diagrams'),
    ]:
        assert '/api/v1' + canonical in paths
        assert '/api/v1' + legacy not in paths
    operations = [value['operationId'] for entry in paths.values() for value in entry.values() if 'operationId' in value]
    assert len(operations) == len(set(operations))


@pytest.mark.parametrize('path', ['/cv-workspace/jobs/job/upload', '/cvs/jobs/job/upload',
    '/interviews/sessions/session/audio', '/interview-sessions/session/audio'])
def test_upload_body_limits_apply_to_canonical_and_compatibility_paths(anonymous_client, path):
    response = anonymous_client.post('/api/v1' + path, content=b'', headers={'Content-Length': str(1024 * 1024 * 1024)})
    assert response.status_code == 413


def test_admin_workflow_alias_keeps_admin_only_access(admin_client):
    current = admin_client.get('/api/v1/admin/workflow-diagrams')
    previous = admin_client.get('/api/v1/admin/diagrams')
    assert current.status_code == previous.status_code == 200
    assert current.json() == previous.json()
    login(admin_client, 'candidate')
    assert admin_client.get('/api/v1/admin/diagrams').status_code == 403
