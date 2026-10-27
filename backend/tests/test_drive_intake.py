from uuid import UUID, uuid4
import asyncio
from datetime import datetime, timezone
import json
from types import SimpleNamespace
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.core.config import get_settings
from app.integrations.publishing import PostingPlatforms
from app.shared.applications.models import ApplicationCV
from app.shared.applications.service import cv_path
from app.integrations.google_drive import DriveError, GoogleDrive
from app.modules.cv_workspace.collection.drive_worker import DriveWorker
from app.modules.cv_workspace.collection.models import DriveImport, DriveSync
from app.modules.jobs.models import Job
from app.modules.jobs.publishing.models import JobPosting
from app.modules.jobs.publishing.service import blogger_content
from test_auth import login
from test_documents import pdf
from test_foundation import make_job
from test_publishing_applications import open_role, posting_settings


@pytest.fixture
def credentials(monkeypatch):
    for key in ["CLIENT_ID", "CLIENT_SECRET", "REFRESH_TOKEN"]:
        monkeypatch.setenv("GOOGLE_DRIVE_" + key, "fictional-" + key)
    get_settings.cache_clear()
    return get_settings()


class Files:
    def __init__(self, values):
        self.values, self.downloads = values, []

    def authorize(self):
        pass

    def files(self, folder):
        yield from ({"id": key, "name": key + ".pdf", "mimeType": "application/pdf", "size": len(content)} for key, content in self.values.items())

    def download(self, item):
        self.downloads.append(item["id"])
        return self.values[item["id"]]


def processor(db, files):
    return DriveWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), files)


def test_drive_import_reuses_collection_and_skips_ids_and_content(client, db, credentials):
    job = make_job(client)
    prefix = f"/api/v1/cvs/jobs/{job['id']}"
    content = pdf("Drive Python candidate")
    files = Files({"first": content, "copy": content, "invalid": b"bad"})
    assert client.post(prefix + "/drive", json={"folder": "https://drive.google.com/drive/folders/folder_1?usp=sharing"}).status_code == 202
    assert client.post(prefix + "/drive", json={"folder": "folder_1"}).status_code == 409
    worker = processor(db, files)
    assert worker.run_one()
    saved = client.get(prefix + "/drive").json()
    assert saved["folder_id"] == "folder_1" and saved["status"] == "completed_with_errors"
    assert (saved["result"]["stored"], saved["result"]["duplicates"], saved["result"]["rejected"]) == (1, 1, 1)
    workspace = client.get(prefix).json()
    assert workspace["stats"]["waiting_text"] == 1 and workspace["active_batches"] == []
    cv = workspace["files"][0]
    assert cv["source"] == "google_drive"
    assert client.get(prefix + f"/files/{cv['id']}/download").content == content
    assert len(list(cv_path(UUID(cv["id"]), "pdf").parent.iterdir())) == 1
    files.values["new"] = pdf("A new applicant")
    files.downloads.clear()
    assert client.post(prefix + "/drive", json={"folder": "folder_1"}).status_code == 202
    assert worker.run_one()
    saved = client.get(prefix + "/drive").json()["result"]
    assert saved["known"] == 3 and saved["stored"] == 1
    assert files.downloads == ["new"]
    assert client.post(prefix + "/extract", json={}).status_code == 202


def test_drive_batch_limit_continues_and_recovery_preserves_imports(client, db, credentials):
    job = make_job(client)
    prefix = f"/api/v1/cvs/jobs/{job['id']}"
    files = Files({f"cv{i}": pdf(f"Candidate {i}") for i in range(51)})
    worker = processor(db, files)
    client.post(prefix + "/drive", json={"folder": "folder"})
    assert worker.run_one()
    result = client.get(prefix + "/drive").json()["result"]
    assert result["stored"] == 50 and result["more_available"]
    client.post(prefix + "/drive", json={"folder": "folder"})
    assert worker.claim()
    worker.recover()
    assert client.get(prefix + "/drive").json()["status"] == "failed"
    assert client.get(prefix).json()["stats"]["total"] == 50
    client.post(prefix + "/drive", json={"folder": "folder"})
    assert worker.run_one()
    result = client.get(prefix + "/drive").json()["result"]
    assert result["stored"] == 1 and result["known"] == 50 and not result["more_available"]
    assert client.request("DELETE", "/api/v1/jobs/" + job["id"], json={"base_version": 1}).status_code == 204
    db.expire_all()
    assert not db.scalar(select(DriveSync)) and not db.scalar(select(DriveImport))


@pytest.mark.parametrize("folder", ["https://evil.test/folders/id", "x' or trashed=false", "https://drive.google.com@evil.test/drive/folders/id", "https://[bad"])
def test_drive_rejects_arbitrary_urls_and_query_injection(client, credentials, folder):
    job = make_job(client)
    assert client.post(f"/api/v1/cvs/jobs/{job['id']}/drive", json={"folder": folder}).status_code == 422


def test_drive_configuration_and_owner_and_role_guards(client, db, monkeypatch):
    monkeypatch.setenv("GOOGLE_DRIVE_CLIENT_ID", "")
    get_settings.cache_clear()
    job = make_job(client)
    prefix = f"/api/v1/cvs/jobs/{job['id']}/drive"
    assert client.get(prefix).json()["configured"] is False
    assert client.post(prefix, json={"folder": "folder"}).status_code == 503
    target = db.get(Job, UUID(job["id"]))
    target.owner_id = None
    db.commit()
    assert client.get(prefix).status_code == 404
    assert client.post(prefix, json={"folder": "folder"}).status_code == 404
    login(client, "candidate")
    assert client.get(prefix).status_code == 403


def test_google_client_oauth_pagination_and_download_are_bounded(credentials):
    calls = []
    def respond(request):
        calls.append(request)
        if request.url.host == "oauth2.googleapis.com":
            assert b"grant_type=refresh_token" in request.content
            return httpx.Response(200, json={"access_token": "private-access"})
        assert request.headers["Authorization"] == "Bearer private-access"
        if request.url.path.endswith("/folder"):
            return httpx.Response(200, json={"mimeType": "application/vnd.google-apps.folder"})
        if request.url.params.get("alt") == "media":
            return httpx.Response(200, content=b"%PDF-content")
        if not request.url.params.get("pageToken"):
            return httpx.Response(200, json={"files": [], "nextPageToken": "page-2"})
        assert "'folder' in parents" in request.url.params["q"]
        return httpx.Response(200, json={"files": [{"id": "file", "name": "cv.pdf", "mimeType": "application/pdf"}]})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        drive = GoogleDrive(client, credentials)
        drive.authorize()
        items = list(drive.files("folder"))
        assert drive.download(items[0]) == b"%PDF-content" and len(calls) == 5
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(302, headers={"Location": "https://evil.test"}))) as client:
        with pytest.raises(DriveError):
            GoogleDrive(client, credentials).authorize()
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"oversized"))) as client:
        with pytest.raises(DriveError):
            GoogleDrive(client, credentials).request("GET", "https://www.googleapis.com/drive/v3/files/file", limit=3)


def test_google_form_and_manual_origin_are_saved_and_snapshotted(client, db, posting_settings):
    job_id, prefix = open_role(client)
    payload = {"base_version": 2, "google_form_url": "https://forms.gle/fictionalForm", "application_base_url": "http://192.168.2.15:8080"}
    assert client.put(prefix + "/application-links", json=payload).status_code == 200
    for platform in ["blogger", "bluesky"]:
        value = client.get(prefix + "/posting-preview?platform=" + platform).json()
        assert payload["google_form_url"] in value["text"]
        assert value["application_url"] == f"http://192.168.2.15:8080/apply?job={job_id}"
        assert not value["character_limit"] or value["character_count"] <= 300
    post = client.post(prefix + "/publish", json={"base_version": 2, "platform": "blogger"}).json()
    assert client.put(prefix + "/application-links", json={**payload, "google_form_url": "", "application_base_url": ""}).status_code == 200
    db.expire_all()
    saved = db.get(JobPosting, UUID(post["id"]))
    assert saved.google_form_url == payload["google_form_url"]
    assert saved.application_url.startswith(payload["application_base_url"])
    html = blogger_content("Job body", saved.application_url, saved.google_form_url)
    assert 'href="https://forms.gle/fictionalForm"' in html
    assert client.get(prefix + "/posting-preview?platform=blogger").json()["application_url"].startswith("https://careers.example.test")
    assert client.put(prefix + "/application-links", json={**payload, "base_version": 1}).status_code == 409


@pytest.mark.parametrize("field,value", [("google_form_url", "javascript:alert(1)"), ("google_form_url", "https://forms.gle.evil.test/test"),
    ("google_form_url", "https://docs.google.com/document/test"), ("google_form_url", "https://[bad"),
    ("application_base_url", "http://public.example.test"), ("application_base_url", "https://user:password@example.test"),
    ("application_base_url", "http://192.168.1.1:8080/path"), ("application_base_url", "https://[bad")])
def test_posting_links_reject_unsafe_values(client, posting_settings, field, value):
    job = make_job(client)
    response = client.put(f"/api/v1/jobs/{job['id']}/application-links", json={"base_version": 1, field: value})
    assert response.status_code == 422


@pytest.mark.parametrize("platform", ["blogger", "bluesky"])
def test_external_post_requests_include_both_saved_links(posting_settings, platform):
    post = SimpleNamespace(id=uuid4(), platform=platform, application_url="https://careers.example.test/apply?job=fictional",
        google_form_url="https://forms.gle/fictional", input_title="বাংলা Developer", input_body="Saved description",
        remote_sent=False, created_at=datetime.now(timezone.utc),
        destination=posting_settings.blogger_blog_id if platform == "blogger" else posting_settings.bluesky_identifier,
        service_url=posting_settings.bluesky_service_url)
    writes = []
    def respond(request):
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "fictional"})
        if request.url.path.endswith("createSession"):
            return httpx.Response(200, json={"did": "did:plc:fictional", "accessJwt": "fictional"})
        if request.method == "GET":
            return httpx.Response(200, json={"items": []})
        value = json.loads(request.content)
        writes.append(value)
        if platform == "blogger":
            assert post.application_url in value["content"] and post.google_form_url in value["content"]
            return httpx.Response(200, json={"id": "fictional", "url": "https://example.blogspot.com/job"})
        record = value["record"]
        assert len(record["text"]) <= 300 and len(record["facets"]) == 2
        for facet, url in zip(record["facets"], [post.application_url, post.google_form_url]):
            positions = facet["index"]
            assert record["text"].encode()[positions["byteStart"]:positions["byteEnd"]].decode() == url
            assert facet["features"][0]["uri"] == url
        return httpx.Response(200, json={"uri": "at://fictional"})
    async def run():
        async def sent():
            pass
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await PostingPlatforms(client, posting_settings).publish(post, sent)
    asyncio.run(run())
    assert len(writes) == 1
