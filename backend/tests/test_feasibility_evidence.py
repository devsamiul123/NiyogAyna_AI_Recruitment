import asyncio
import json
from uuid import UUID
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.modules.jobs.feasibility.evidence import evidence_source, fingerprint, normalize_evidence
from app.modules.jobs.feasibility.models import FeasibilityConfiguration, RequirementEvidence
from app.modules.jobs.feasibility.worker import FeasibilityEvidenceWorker
from app.shared.applications.models import ApplicationCV
from test_auth import login
from test_interview_analysis import analysis_provider


@pytest.fixture
def feasibility_setup(client, db):
    body = "Python backend development. AWS deployments. At least 5 years of backend experience."
    job = client.post('/api/v1/jobs', json={'title': 'Backend engineer', 'description': body}).json()
    criteria = [
        {'id': 'python', 'label': 'Python backend development', 'source_text': 'Python backend development.', 'locked': True},
        {'id': 'aws', 'label': 'AWS deployments', 'source_text': 'AWS deployments.'},
        {'id': 'years', 'label': 'Backend experience', 'source_text': 'At least 5 years of backend experience.', 'kind': 'experience', 'minimum_years': 5},
    ]
    path = '/api/v1/jobs/' + job['id'] + '/feasibility'
    response = client.put(path + '/requirements', json={'base_version': job['current_version'], 'revision': 0, 'criteria': criteria})
    assert response.status_code == 200, response.text
    cv = ApplicationCV(job_id=UUID(job['id']), filename='fictional.pdf', size_bytes=100, text_status='ready',
        sections=[{'location': 'Page 1', 'text': 'Python backend development. 3 years of backend experience.'}])
    db.add(cv); db.commit()
    return {'path': path, 'job': job, 'criteria': criteria, 'cv': cv}


def test_requirements_anchor_lock_and_version_guards(client, db, feasibility_setup):
    values = feasibility_setup
    payload = {'base_version': values['job']['current_version'], 'revision': 1, 'criteria': values['criteria']}
    assert client.put(values['path'] + '/requirements', json={**payload, 'revision': 0}).status_code == 409
    for change in [{'source_text': 'Invented requirement'}, {'locked': True, 'required': False}, {'label': 'Nationality requirement'},
            {'kind': 'experience', 'minimum_years': 8}]:
        criteria = [{**values['criteria'][0], **change}, *values['criteria'][1:]]
        assert client.put(values['path'] + '/requirements', json={**payload, 'criteria': criteria}).status_code == 422
    assert client.put(values['path'] + '/requirements', json=payload).status_code == 200


def test_grounding_numeric_evidence_and_missing_cells_become_unknown(client, db, feasibility_setup):
    configuration = db.scalar(select(FeasibilityConfiguration))
    source = evidence_source(configuration, feasibility_setup['cv'])
    output = {'cells': [
        {'criterion_id': 'python', 'state': 'supported', 'location': 'Page 1', 'quote': 'Python backend development.'},
        {'criterion_id': 'aws', 'state': 'supported', 'location': 'Page 1', 'quote': 'Invented AWS experience'},
        {'criterion_id': 'years', 'state': 'supported', 'location': 'Page 1', 'quote': '3 years of backend experience.', 'observed_years': 3},
    ]}
    result = normalize_evidence(output, source)
    assert [cell['state'] for cell in result['cells']] == ['supported', 'unknown', 'not_supported']
    assert result['warnings'] == ['aws: invalid evidence omitted']
    output['cells'][2]['observed_years'] = 9
    assert normalize_evidence(output, source)['cells'][2]['state'] == 'unknown'
    assert all(cell['state'] == 'unknown' for cell in normalize_evidence({'cells': []}, source)['cells'])
    with pytest.raises(ValueError):
        normalize_evidence({'cells': [{'criterion_id': 'another', 'state': 'unknown'}]}, source)


def test_background_worker_saves_reuses_and_invalidates_evidence(client, db, feasibility_setup, analysis_provider):
    values = feasibility_setup
    payload = {'provider': 'ollama', 'model': 'text-model'}
    response = client.post(values['path'] + '/evidence', json=payload)
    assert response.status_code == 202, response.text
    analysis_provider.output = {'cells': [{'criterion_id': 'python', 'state': 'supported', 'location': 'Page 1', 'quote': 'Python backend development.'}]}
    worker = FeasibilityEvidenceWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), analysis_provider)
    assert asyncio.run(worker.run_one())
    db.expire_all()
    row = db.scalar(select(RequirementEvidence))
    assert row.status == 'ready' and row.attempts == 1
    workspace = client.get(values['path']).json()
    assert workspace['readiness']['evidence_ready'] == 1
    assert client.post(values['path'] + '/evidence', json=payload).status_code == 409
    values['cv'].screening_revision += 1; db.commit()
    assert client.get(values['path']).json()['readiness']['outdated'] == 1
    assert client.get(values['path'] + '/context').json()['matrix'][0]['cells'] == []


def test_source_changes_and_cancellation_discard_late_results(client, db, feasibility_setup, analysis_provider):
    values = feasibility_setup
    client.post(values['path'] + '/evidence', json={'provider': 'ollama', 'model': 'text-model'})
    worker = FeasibilityEvidenceWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), analysis_provider)
    state = worker.claim()
    values['cv'].sections = [{'location': 'Page 1', 'text': 'Changed CV'}]; db.commit()
    worker.finish(state, {'cells': []})
    db.expire_all()
    assert db.scalar(select(RequirementEvidence)).status == 'failed'
    client.post(values['path'] + '/evidence', json={'provider': 'ollama', 'model': 'text-model', 'retry_failed': True})
    state = worker.claim()
    assert client.post(values['path'] + '/evidence/cancel').status_code == 200
    worker.finish(state, {'cells': []})
    db.expire_all()
    assert db.scalar(select(RequirementEvidence)).status == 'cancelled'


def test_all_job_cvs_share_evidence_review_and_cancellation(client, db, feasibility_setup, analysis_provider):
    values = feasibility_setup
    db.add(ApplicationCV(job_id=UUID(values['job']['id']), filename='dummy.pdf', size_bytes=100, source='synthetic', text_status='ready',
        sections=[{'location': 'Page 1', 'text': 'Python backend development. 6 years of backend experience.'}]))
    db.commit()
    workspace = client.get(values['path']).json()
    assert workspace['readiness']['total'] == 2 and 'pool' not in workspace
    assert client.post(values['path'] + '/evidence', json={'provider': 'ollama', 'model': 'text-model'}).json()['queued'] == 2
    analysis_provider.output = {'cells': []}
    worker = FeasibilityEvidenceWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), analysis_provider)
    for _ in range(2):
        assert asyncio.run(worker.run_one())
    context = client.get(values['path'] + '/context').json()
    assert context['readiness']['evidence_ready'] == 2 and len(context['matrix']) == 2
    page = client.get(values['path'] + '/evidence/python?snapshot_hash=' + context['snapshot_hash']).json()
    entry = next(row for row in page['entries'] if row['cv_id'] == str(values['cv'].id))
    correction = {'criterion_id': 'python', 'state': 'supported', 'location': 'Page 1', 'quote': 'Python backend development.', 'source_hash': entry['source_hash'], 'snapshot_hash': context['snapshot_hash']}
    assert client.patch(values['path'] + '/evidence/' + str(values['cv'].id), json=correction).status_code == 200
    assert client.get(values['path'] + '/evidence/python?snapshot_hash=' + context['snapshot_hash']).status_code == 409
    assert client.patch(values['path'] + '/evidence/' + str(values['cv'].id), json=correction).status_code == 409
    correction['quote'] = 'Fabricated evidence'
    correction['snapshot_hash'] = client.get(values['path'] + '/context').json()['snapshot_hash']
    assert client.patch(values['path'] + '/evidence/' + str(values['cv'].id), json=correction).status_code == 422
    assert client.put(values['path'] + '/requirements', json={'base_version': values['job']['current_version'], 'revision': 1, 'criteria': values['criteria']}).status_code == 200
    assert client.post(values['path'] + '/evidence', json={'provider': 'ollama', 'model': 'text-model'}).json()['queued'] == 2
    assert client.post(values['path'] + '/evidence/cancel').status_code == 200
    db.expire_all()
    assert {row.status for row in db.scalars(select(RequirementEvidence))} == {'cancelled'}


def test_role_ownership_and_schema_match(client, db, feasibility_setup):
    values = feasibility_setup
    assert client.get(values['path'].replace(values['job']['id'], '00000000-0000-0000-0000-000000000000')).status_code == 404
    command.check(Config('alembic.ini'))
    login(client, 'candidate')
    assert client.get(values['path']).status_code == 403
    assert client.get(values['path'] + '/context').status_code == 403
