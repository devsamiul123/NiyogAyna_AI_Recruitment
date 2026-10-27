from uuid import UUID
import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from app.modules.cv_workspace.collection.models import DriveSync
from app.modules.jobs.models import Job
from app.modules.jobs.publishing.forms import form_id
from test_auth import login
from test_drive_intake import credentials
from test_foundation import make_job

EDIT = "https://docs.google.com/forms/d/editable-form/edit"
PUBLIC = "https://docs.google.com/forms/d/e/public-form/viewform"


@pytest.fixture
def google(monkeypatch):
    content = {"info": {"title": "Applications"}, "responderUri": PUBLIC,
               "items": [{"title": "Upload CV", "questionItem": {"question": {"questionId": "cv-question", "fileUploadQuestion": {"folderId": "cv-folder"}}}},
                         {"title": "Cover letter", "questionItem": {"question": {"questionId": "cover-question", "fileUploadQuestion": {"folderId": "cover-folder"}}}}]}
    calls = []
    def respond(request):
        calls.append(request)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "fictional-access"})
        assert request.headers["Authorization"] == "Bearer fictional-access"
        if request.url.host == "forms.googleapis.com":
            assert request.url.path == "/v1/forms/editable-form"
            return httpx.Response(200, json=content)
        assert request.url.host == "www.googleapis.com"
        return httpx.Response(200, json={"mimeType": "application/vnd.google-apps.folder", "trashed": False})
    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs))
    return content, calls


def test_form_selection_saves_public_link_and_hidden_cv_storage(client, db, credentials, google):
    job = make_job(client)
    prefix = f"/api/v1/jobs/{job['id']}"
    response = client.post(prefix + "/google-form/discover", json={"base_version": 1, "form_url": EDIT})
    assert response.status_code == 200, response.text
    assert len(response.json()["questions"]) == 2 and db.scalar(select(DriveSync)) is None
    payload = {"base_version": 1, "google_form_url": EDIT, "cv_upload_question_id": "cv-question"}
    assert client.put(prefix + "/application-links", json=payload).status_code == 200
    preview = client.get(prefix + "/posting-preview?platform=blogger").json()
    assert preview["google_form_url"] == PUBLIC and EDIT not in preview["text"] and preview["form_connected"]
    cv_prefix = f"/api/v1/cvs/jobs/{job['id']}/drive"
    saved = client.get(cv_prefix).json()
    assert saved["folder_id"] == "cv-folder" and saved["form"]["question_id"] == "cv-question" and saved["status"] == "idle"
    assert client.post(cv_prefix, json={"folder": "other-folder"}).status_code == 409
    assert client.post(cv_prefix, json={}).status_code == 202
    assert client.put(prefix + "/application-links", json=payload).status_code == 409
    assert client.put(prefix + "/application-links", json={"base_version": 1, "google_form_url": ""}).status_code == 409
    db.expire_all()
    db.scalar(select(DriveSync)).status = "completed"
    db.commit()
    assert client.put(prefix + "/application-links", json={"base_version": 1, "google_form_url": ""}).status_code == 200
    saved = client.get(cv_prefix).json()
    assert saved["form"] is None and saved["folder_id"] == ""


def test_form_requires_valid_selection_and_rechecks_metadata(client, credentials, google):
    job = make_job(client)
    prefix = f"/api/v1/jobs/{job['id']}"
    payload = {"base_version": 1, "google_form_url": EDIT}
    assert client.put(prefix + "/application-links", json=payload).status_code == 422
    assert client.put(prefix + "/application-links", json={**payload, "cv_upload_question_id": "forged"}).status_code == 422
    content, calls = google
    content["items"][0]["questionItem"]["question"]["fileUploadQuestion"] = {}
    assert client.put(prefix + "/application-links", json={**payload, "cv_upload_question_id": "cv-question"}).status_code == 422
    content["items"] = []
    response = client.post(prefix + "/google-form/discover", json={"base_version": 1, "form_url": EDIT})
    assert response.status_code == 422 and "no File upload" in response.json()["detail"]


def test_single_upload_question_is_connected_automatically(client, credentials, google):
    google[0]["items"] = google[0]["items"][:1]
    job = make_job(client)
    response = client.put(f"/api/v1/jobs/{job['id']}/application-links", json={"base_version": 1, "google_form_url": EDIT})
    assert response.status_code == 200
    saved = client.get(f"/api/v1/cvs/jobs/{job['id']}/drive").json()
    assert saved["folder_id"] == "cv-folder"


@pytest.mark.parametrize("change", ["unpublished", "closed", "bad-responder"])
def test_unavailable_forms_are_not_connected(client, credentials, google, change):
    content, calls = google
    if change == "bad-responder":
        content["responderUri"] = "https://evil.test/form"
    else:
        content["publishSettings"] = {"publishState": {"isPublished": change != "unpublished", "isAcceptingResponses": change != "closed"}}
    job = make_job(client)
    response = client.put(f"/api/v1/jobs/{job['id']}/application-links", json={"base_version": 1, "google_form_url": EDIT, "cv_upload_question_id": "cv-question"})
    assert response.status_code == 422


def test_form_owner_role_and_version_guards_precede_google_calls(client, db, credentials, google):
    job = make_job(client)
    prefix = f"/api/v1/jobs/{job['id']}"
    assert client.post(prefix + "/google-form/discover", json={"base_version": 0, "form_url": EDIT}).status_code == 409
    db.get(Job, UUID(job["id"])).owner_id = None
    db.commit()
    assert client.post(prefix + "/google-form/discover", json={"base_version": 1, "form_url": EDIT}).status_code == 404
    assert client.put(prefix + "/application-links", json={"base_version": 1, "google_form_url": EDIT}).status_code == 404
    login(client, "candidate")
    assert client.post(prefix + "/google-form/discover", json={"base_version": 1, "form_url": EDIT}).status_code == 403
    assert not google[1]


@pytest.mark.parametrize("url", ["https://forms.gle/short", "https://docs.google.com/forms/d/e/public/viewform", "https://evil.test/forms/d/id/edit",
    "https://docs.google.com@evil.test/forms/d/id/edit", "https://[bad", "https://docs.google.com/forms/d/id%2Fother/edit"])
def test_edit_links_reject_responder_urls_and_untrusted_targets(url):
    with pytest.raises(HTTPException) as error:
        form_id(url)
    assert error.value.status_code == 422


def test_google_permission_failure_does_not_change_saved_links(client, db, credentials, monkeypatch):
    job = make_job(client)
    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(
        lambda request: httpx.Response(403, json={"secret": "DO_NOT_EXPOSE"})), **kwargs))
    response = client.put(f"/api/v1/jobs/{job['id']}/application-links", json={"base_version": 1, "google_form_url": EDIT, "cv_upload_question_id": "cv-question"})
    assert response.status_code == 502 and "DO_NOT_EXPOSE" not in response.text
    db.expire_all()
    assert db.get(Job, UUID(job["id"])).google_form_url is None and db.scalar(select(DriveSync)) is None
