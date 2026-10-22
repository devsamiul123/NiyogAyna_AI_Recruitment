import re
from urllib.parse import urlsplit
import httpx
from fastapi import HTTPException
from app.core.config import get_settings
from app.integrations.google_drive import DriveError, GoogleDrive, configured


def is_edit_link(value):
    return bool(re.fullmatch(r"https://docs\.google\.com/forms/(?:u/\d+/)?d/[A-Za-z0-9_-]+/edit/?(?:[?#][^\s\\]*)?", value.strip()))


def form_id(value):
    value = value.strip()
    try:
        parsed = urlsplit(value)
    except ValueError:
        raise HTTPException(422, "Use the Google Form edit link from docs.google.com/forms/d/<id>/edit") from None
    match = re.fullmatch(r"/forms/(?:u/\d+/)?d/([A-Za-z0-9_-]{1,200})/edit/?", parsed.path)
    if (parsed.scheme != "https" or parsed.netloc != "docs.google.com" or not match
        or any(ord(char) < 33 or ord(char) == 127 for char in value) or "\\" in value):
        raise HTTPException(422, "Use the Google Form edit link; a short or published responder link cannot identify the editable form")
    return match[1]


def read_form(drive, identity):
    value = drive.data("GET", "https://forms.googleapis.com/v1/forms/" + identity, headers=drive.headers)
    responder = value.get("responderUri", "")
    if not isinstance(responder, str) or len(responder) > 500 or not re.fullmatch(
        r"https://docs\.google\.com/forms/d/(?:e/)?[A-Za-z0-9_-]+/viewform(?:\?[^\s\\<>\"]*)?", responder):
        raise HTTPException(422, "Google did not provide a valid candidate-facing form link; check the form's publishing settings")
    published = value.get("publishSettings", {}).get("publishState", {})
    if published.get("isPublished") is False or published.get("isAcceptingResponses") is False:
        raise HTTPException(422, "Publish the Google Form and enable accepting responses before connecting it")
    questions = []
    for item in value.get("items", []):
        question = item.get("questionItem", {}).get("question", {})
        upload = question.get("fileUploadQuestion")
        if upload is None:
            continue
        question_identity, folder = question.get("questionId", ""), upload.get("folderId", "")
        if not isinstance(question_identity, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", question_identity):
            raise HTTPException(502, "Google returned an invalid upload question")
        available = isinstance(folder, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{1,200}", folder))
        questions.append({"question_id": question_identity, "title": str(item.get("title", "Upload CV"))[:200],
                          "folder_id": folder if available else None, "available": available})
    if not questions:
        raise HTTPException(422, "This form has no File upload question. Add an Upload CV question in Google Forms first")
    return {"form_id": identity, "title": str(value.get("info", {}).get("title", "Google Form"))[:200],
            "responder_url": responder, "questions": questions}


class Forms:
    def __init__(self, settings):
        self.settings = settings

    def inspect(self, url, question_id=None, connect=False):
        identity = form_id(url)
        if not configured(self.settings):
            raise HTTPException(503, "Configure the GOOGLE_DRIVE OAuth credentials on the server first")
        try:
            with httpx.Client(timeout=20, follow_redirects=False) as client:
                drive = GoogleDrive(client, self.settings)
                drive.authorize()
                result = read_form(drive, identity)
                if connect:
                    available = [question for question in result["questions"] if question["available"]]
                    selected = None
                    if question_id:
                        selected = next((question for question in available if question["question_id"] == question_id), None)
                    elif len(result["questions"]) == 1 and len(available) == 1:
                        selected = available[0]
                    if not selected:
                        raise HTTPException(422, "Select the CV upload question after detecting the form. Finish its storage setup in Google Forms if unavailable")
                    drive.check_folder(selected["folder_id"])
                    result["selected"] = selected
                return result
        except DriveError as exc:
            raise HTTPException(502, str(exc)) from None
        except httpx.TransportError:
            raise HTTPException(502, "Google Forms could not be reached; check connectivity and retry") from None


def get_forms():
    return Forms(get_settings())
