import pytest
from app.modules.interviews.schedule.invitations.templates import DEFAULT_BODY, render_body, validate_template


@pytest.mark.parametrize("value", ["No placeholders", "Hello {{candidate_name}}", "{{unknown}} {{candidate_name}} {{meeting_url}}", "{{candidate_name}} {{meeting_url}} {{broken"])
def test_invalid_invitation_templates_are_rejected(value):
    with pytest.raises(ValueError):
        validate_template(value)


def test_placeholders_are_personalized_once_without_interpreting_inserted_text():
    template = validate_template("Dear {{ candidate_name }},\n{{meeting_url}}")
    assert render_body(template, {"candidate_name": "Person {{meeting_url}}", "meeting_url": "https://example.com/room"}) == "Dear Person {{meeting_url}},\nhttps://example.com/room"
    assert validate_template(DEFAULT_BODY) == DEFAULT_BODY
