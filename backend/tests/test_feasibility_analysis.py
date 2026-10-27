import pytest
from app.modules.jobs.feasibility.analysis import describe_pool, find_bottlenecks, pool_counts, scenario
from app.modules.jobs.feasibility.schemas import AdvisorRequest


def context():
    criteria = [
        {'id': 'python', 'label': 'Python', 'kind': 'skill', 'required': True, 'locked': True},
        {'id': 'aws', 'label': 'AWS', 'kind': 'skill', 'required': True, 'locked': False},
        {'id': 'years', 'label': 'Backend experience', 'kind': 'experience', 'minimum_years': 5, 'required': True, 'locked': False},
    ]
    patterns = [('supported', 'supported', 6), ('supported', 'not_supported', 6),
        ('supported', 'supported', 3), ('supported', 'not_supported', 3), ('unknown', 'supported', 6)]
    matrix = []
    for index, (python, aws, years) in enumerate(patterns, 1):
        matrix.append({'record': index, 'cells': [
            {'criterion_id': 'python', 'state': python}, {'criterion_id': 'aws', 'state': aws},
            {'criterion_id': 'years', 'state': 'supported' if years >= 5 else 'not_supported', 'observed_years': years},
        ]})
    matrix.append({'record': 6, 'cells': []})
    return {'criteria': criteria, 'matrix': matrix, 'snapshot_hash': 'a' * 64, 'job_id': 'job', 'job_version': 1,
        'requirement_revision': 1, 'readiness': {'total': 6, 'evidence_ready': 5}}


def test_counts_unknowns_and_numeric_simulation_are_exact():
    source = context()
    assert pool_counts(source) == {'evidence_supported': 1, 'explicit_gap': 3, 'unresolved': 2, 'total': 6}
    result = scenario(source, [{'criterion_id': 'years', 'action': 'lower_experience', 'minimum_years': 3}])
    assert result['counts'] == {'evidence_supported': 2, 'explicit_gap': 2, 'unresolved': 2, 'total': 6}
    assert result['locked_retained'] == ['python']
    assert source['criteria'][2]['minimum_years'] == 5


def test_pair_bottleneck_exceeds_either_single_change():
    source = context()
    result = find_bottlenecks(source)
    pair = result['scenarios'][0]
    assert len(pair['changes']) == 2 and pair['counts']['evidence_supported'] == 4
    assert pair['additional_supported'] == 3 and pair['combination_gain'] == 2
    assert result['tested_scenarios'] == 3
    assert result['coverage'][1]['not_supported'] == 2
    assert all(row['locked_retained'] == ['python'] for row in result['scenarios'])


@pytest.mark.parametrize('changes', [
    [{'criterion_id': 'python', 'action': 'make_desirable'}],
    [{'criterion_id': 'unknown', 'action': 'make_desirable'}],
    [{'criterion_id': 'aws', 'action': 'lower_experience', 'minimum_years': 1}],
    [{'criterion_id': 'years', 'action': 'lower_experience', 'minimum_years': 8}],
    [{'criterion_id': 'aws', 'action': 'make_desirable'}, {'criterion_id': 'aws', 'action': 'make_desirable'}],
    [{'criterion_id': 'aws', 'action': 'make_desirable', 'minimum_years': 1}],
])
def test_invalid_or_locked_changes_fail(changes):
    with pytest.raises(ValueError):
        scenario(context(), changes)


def test_desirable_criteria_and_missing_numeric_evidence_do_not_invent_support():
    source = context()
    source['criteria'][1]['required'] = False
    source['matrix'][0]['cells'][2]['observed_years'] = None
    result = pool_counts(source)
    assert result['evidence_supported'] == 1 and result['unresolved'] == 3
    assert any('Incomplete' in item for item in describe_pool(source)['warnings'])
    source['criteria'] = source['criteria'][:1]
    assert find_bottlenecks(source)['scenarios'] == []


def test_cannot_remove_every_mandatory_requirement_or_accept_unbounded_changes():
    source = context()
    source['criteria'] = source['criteria'][1:]
    with pytest.raises(ValueError):
        scenario(source, [{'criterion_id': 'aws', 'action': 'make_desirable'}, {'criterion_id': 'years', 'action': 'make_desirable'}])
    with pytest.raises(ValueError):
        find_bottlenecks(context(), 100)


def test_custom_simulation_can_make_nine_of_ten_criteria_desirable_without_mutating_sources():
    source = context()
    source['criteria'].extend({'id': f'extra{index}', 'label': f'Additional skill {index}', 'kind': 'skill',
        'required': True, 'locked': False} for index in range(7))
    changes = [{'criterion_id': row['id'], 'action': 'make_desirable'} for row in source['criteria'][1:]]
    result = scenario(source, changes)
    assert len(result['changes']) == 9
    assert result['mandatory_retained'] == result['locked_retained'] == ['python']
    assert result['counts'] == {'evidence_supported': 4, 'explicit_gap': 0, 'unresolved': 2, 'total': 6}
    assert all(row['required'] for row in source['criteria'])


def test_request_accepts_ten_changes_but_rejects_more_than_the_job_criteria_limit():
    changes = [{'criterion_id': f'r{index}', 'action': 'lower_experience', 'minimum_years': 1} for index in range(10)]
    assert len(AdvisorRequest(changes=changes).changes) == 10
    with pytest.raises(ValueError):
        AdvisorRequest(changes=[*changes, {'criterion_id': 'extra', 'action': 'make_desirable'}])
