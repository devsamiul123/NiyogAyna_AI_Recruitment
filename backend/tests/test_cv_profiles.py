import json
import pytest
from app.modules.cv_workspace.collection.profile import CVProfile, generation_schema, validate_profile


def test_flat_schema_accepts_non_cv_with_all_null_categories():
    empty = {key: None for key in CVProfile.model_fields}
    assert validate_profile(json.dumps(empty)) == empty
    schema = generation_schema()
    assert set(schema["required"]) == set(empty) and "$defs" not in schema
    assert all(field == {"anyOf": [{"type": "string"}, {"type": "null"}]} for field in schema["properties"].values())


def test_partial_response_normalizes_missing_and_blank_categories():
    result = validate_profile(' {"personal_info":" Test Applicant, test@example.invalid ","skills":"  "} ')
    assert result["personal_info"] == "Test Applicant, test@example.invalid"
    assert result["skills"] is None and result["experience"] is None


@pytest.mark.parametrize("data", [{"skills": ["Python"]}, {"personal_info": {"name": "Test"}}, {"score": 98}, {"skills": 42}, {"skills": "x" * 8001}])
def test_rejects_nested_numeric_extra_and_oversized_fields(data):
    with pytest.raises(ValueError):
        validate_profile(json.dumps(data))


def test_markdown_json_wrapper_is_accepted():
    assert validate_profile("\x60\x60\x60json\n{\"education\":\"BSc\"}\n\x60\x60\x60")["education"] == "BSc"
