import re

DEFAULT_BODY = (
    "Hello {{candidate_name}},\n\n"
    "You are invited to interview for {{job_title}}.\n\n"
    "Interview time: {{interview_time}}\nMeeting link: {{meeting_url}}\n\n"
    "Please use the meeting link at the scheduled time.\n\nRecruitment team"
)
FIELDS = {"candidate_name", "job_title", "interview_time", "meeting_url"}
PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


def validate_template(value):
    if value is None:
        return None
    value = value.strip()
    fields = PLACEHOLDER.findall(value)
    remainder = PLACEHOLDER.sub("", value)
    if not value or "{{" in remainder or "}}" in remainder or set(fields) - FIELDS:
        raise ValueError("Use only the supported invitation placeholders")
    if not {"candidate_name", "meeting_url"}.issubset(fields):
        raise ValueError("Keep {{candidate_name}} and {{meeting_url}} in the email body")
    if len(fields) > 32 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", value):
        raise ValueError("Email body contains too many placeholders or unsupported characters")
    return value


def render_body(template, values):
    return PLACEHOLDER.sub(lambda match: str(values[match.group(1)]), template)
