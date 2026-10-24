import asyncio
import io
import subprocess
import sys
from contextlib import contextmanager
from uuid import UUID, uuid4
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import func, select
from app.shared.auth.models import User
from app.shared.auth.security import hash_password
from app.modules.admin.company_documents.extract import DocumentError, extract_sections
from app.modules.admin.company_documents.models import CompanyDocument, DocumentChunk
from app.modules.admin.company_documents.service import make_chunks, retrieve_sources
from app.core.files import MAX_FILE_BYTES
from app.modules.admin.company_documents.storage import storage_path
from app.modules.admin.company_documents.worker import DocumentWorker
from test_auth import login

URL = "/api/v1/admin/documents"


def docx(text="Company builds secure recruitment software."):
    stream = io.BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>' + escape(text) + '</w:t></w:r></w:p></w:body></w:document>')
    return stream.getvalue()


def pdf(text="Company provides engineering services"):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    content = DecodedStreamObject()
    content.set_data(f"BT /F1 12 Tf 20 250 Td ({text}) Tj ET".encode())
    page[NameObject("/Contents")] = writer._add_object(content)
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


def upload(client, name="company.docx", content=None, mime="application/octet-stream"):
    return client.post(URL, files={"file": (name, content if content is not None else docx(), mime)})


def worker(db):
    @contextmanager
    def sessions():
        yield db
    return DocumentWorker(sessions)


def test_admin_upload_process_search_delete(admin_client, db):
    response = upload(admin_client, name="../../company.docx")
    assert response.status_code == 202
    document = response.json()
    assert document["filename"] == "company.docx" and document["status"] == "queued"
    assert document["uploaded_by"] == admin_client.get("/api/v1/auth/me").json()["id"]
    assert "scope" not in document and "path" not in document
    path = storage_path(UUID(document["id"]), "docx")
    assert path.exists() and path.name == document["id"] + ".docx"
    assert asyncio.run(worker(db).run_one())
    ready = admin_client.get(URL + "/" + document["id"]).json()
    assert ready["status"] == "ready" and ready["progress"] == 100 and ready["chunk_count"] == 1
    matches = admin_client.post(URL + "/retrieve", json={"query": "recruitment"}).json()
    assert len(matches) == 1 and matches[0]["document_id"] == document["id"]
    assert matches[0]["location"] == "Paragraph 1" and "secure" in matches[0]["text"]
    assert admin_client.delete(URL + "/" + document["id"]).status_code == 204
    assert not path.exists()
    assert admin_client.get(URL + "/" + document["id"]).status_code == 404
    assert db.scalar(select(func.count()).select_from(DocumentChunk)) == 0
    assert admin_client.post(URL + "/retrieve", json={"query": "recruitment"}).json() == []


@pytest.mark.parametrize("role", [None, "candidate", "interviewer"])
def test_non_admin_access_denied(anonymous_client, role):
    if role:
        login(anonymous_client, role)
    expected = 403 if role else 401
    document_id = str(uuid4())
    assert anonymous_client.get(URL).status_code == expected
    assert upload(anonymous_client).status_code == expected
    assert anonymous_client.get(URL + "/" + document_id).status_code == expected
    assert anonymous_client.delete(URL + "/" + document_id).status_code == expected
    assert anonymous_client.post(URL + "/" + document_id + "/retry").status_code == expected
    assert anonymous_client.post(URL + "/retrieve", json={"query": "company"}).status_code == expected


@pytest.mark.parametrize("name,content,mime,status", [
    ("file.exe", b"MZ", "application/octet-stream", 422),
    ("file.pdf", b"not PDF", "application/pdf", 422),
    ("file.pdf", b"", "application/pdf", 422),
    ("file.pdf", b"%PDF-invalid", "text/html", 422),
    ("file.docx", b"PK-invalid", "application/octet-stream", 422),
    ("file.docx", b"not DOCX", "application/octet-stream", 422),
    ("file.pdf", b"%PDF-" + b"x" * MAX_FILE_BYTES, "application/pdf", 413),
], ids=["extension", "signature", "empty", "mime", "bad-archive", "bad-docx", "oversize"])
def test_invalid_upload_cleanup(admin_client, db, name, content, mime, status):
    assert upload(admin_client, name, content, mime).status_code == status
    assert db.scalar(select(func.count()).select_from(CompanyDocument)) == 0
    directory = storage_path(uuid4(), "pdf").parent
    assert list(directory.iterdir()) == []


def test_body_limit_and_mutation_guard(admin_client):
    assert admin_client.post(URL, content=b"x" * (MAX_FILE_BYTES + 65537), headers={"Content-Type": "multipart/form-data; boundary=test"}).status_code == 413
    chunks = (b"x" * 1024 * 1024 for _ in range(11))
    assert admin_client.post(URL, content=chunks, headers={"Content-Type": "multipart/form-data; boundary=test"}).status_code == 413
    admin_client.headers.pop("X-Requested-With")
    assert upload(admin_client).status_code == 403
    assert admin_client.get(URL).headers["cache-control"] == "no-store"


def test_pdf_extraction_and_failed_file_retry(admin_client, db):
    valid = upload(admin_client, "company.pdf", pdf(), "application/pdf").json()
    assert asyncio.run(worker(db).run_one())
    assert admin_client.get(URL + "/" + valid["id"]).json()["status"] == "ready"
    source = admin_client.post(URL + "/retrieve", json={"query": "engineering"}).json()[0]
    assert source["location"] == "Page 1"
    invalid = upload(admin_client, "broken.pdf", b"%PDF-broken", "application/pdf").json()
    assert asyncio.run(worker(db).run_one())
    failed = admin_client.get(URL + "/" + invalid["id"]).json()
    assert failed["status"] == "failed" and failed["error_message"]
    assert "Traceback" not in failed["error_message"]
    assert admin_client.post(URL + "/" + invalid["id"] + "/retry").json()["status"] == "queued"
    assert admin_client.post(URL + "/" + valid["id"] + "/retry").status_code == 409


def test_scoped_retrieval_and_document_filter(admin_client, db):
    first = upload(admin_client).json()
    assert asyncio.run(worker(db).run_one())
    second = upload(admin_client).json()
    assert asyncio.run(worker(db).run_one())
    foreign = CompanyDocument(scope="other-company", filename="private.pdf", file_type="pdf", size_bytes=10, status="ready", progress=100, chunk_count=1)
    db.add(foreign)
    db.flush()
    db.add(DocumentChunk(document_id=foreign.id, position=1, location="Page 1", text="recruitment secret", terms={"recruitment": 1, "secret": 1}))
    db.commit()
    matches = admin_client.post(URL + "/retrieve", json={"query": "recruitment", "document_ids": [first["id"]]}).json()
    assert [item["document_id"] for item in matches] == [first["id"]]
    assert len(admin_client.post(URL + "/retrieve", json={"query": "recruitment"}).json()) == 2
    assert admin_client.post(URL + "/retrieve", json={"query": "recruitment", "document_ids": []}).json() == []
    assert admin_client.post(URL + "/retrieve", json={"query": "secret", "scope": "other-company"}).status_code == 422
    assert admin_client.get(URL + "/" + str(foreign.id)).status_code == 404
    assert admin_client.delete(URL + "/" + str(foreign.id)).status_code == 404
    with pytest.raises(ValueError):
        retrieve_sources(db, scope="", query="company")


def test_deletion_during_processing_does_not_restore_chunks(admin_client, db, monkeypatch):
    document = upload(admin_client).json()
    processor = worker(db)
    state = processor.claim()
    def extract(path, file_type):
        assert admin_client.delete(URL + "/" + document["id"]).status_code == 204
        return [{"location": "Paragraph 1", "text": "Discard this company information"}], None
    monkeypatch.setattr(processor, "extract", extract)
    processor.process(state)
    db.expire_all()
    assert db.get(CompanyDocument, UUID(document["id"])) is None
    assert db.scalar(select(func.count()).select_from(DocumentChunk)) == 0


def test_cleanup_failure_is_retryable_and_not_searchable(admin_client, db, monkeypatch):
    document = upload(admin_client).json()
    assert asyncio.run(worker(db).run_one())
    from pathlib import Path
    def fail(path, *args, **kwargs):
        raise PermissionError("private storage detail")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", fail)
        response = admin_client.delete(URL + "/" + document["id"])
        assert response.status_code == 503 and "private" not in response.text
    assert admin_client.get(URL + "/" + document["id"]).json()["status"] == "deleting"
    assert admin_client.post(URL + "/retrieve", json={"query": "recruitment"}).json() == []
    assert admin_client.delete(URL + "/" + document["id"]).status_code == 204


def test_company_documents_survive_uploader_account_deletion(admin_client, db):
    document = upload(admin_client).json()
    first_admin = UUID(document["uploaded_by"])
    db.add(User(full_name="Other Admin", email="otheradmin@example.com", role="admin", password_hash=hash_password("sample-password-123")))
    db.commit()
    login(admin_client, email="otheradmin@example.com")
    assert admin_client.delete("/api/v1/admin/users/" + str(first_admin)).status_code == 204
    assert admin_client.get(URL + "/" + document["id"]).json()["uploaded_by"] is None
    assert storage_path(UUID(document["id"]), "docx").exists()


def test_worker_recovery_and_fresh_process(admin_client, db):
    document = upload(admin_client).json()
    processor = worker(db)
    assert processor.claim()
    processor.recover()
    db.expire_all()
    assert db.get(CompanyDocument, UUID(document["id"])).status == "queued"
    script = "import asyncio; from app.db.session import SessionLocal; from app.modules.admin.company_documents.worker import DocumentWorker; assert asyncio.run(DocumentWorker(SessionLocal).run_one())"
    process = subprocess.run([sys.executable, "-c", script], capture_output=True, timeout=40)
    assert process.returncode == 0, process.stderr
    assert admin_client.get(URL + "/" + document["id"]).json()["status"] == "ready"


def test_parser_limits_unsafe_xml_empty_and_encrypted_pdf(tmp_path):
    blank = PdfWriter()
    blank.add_blank_page(300, 300)
    path = tmp_path / "blank.pdf"
    blank.write(path)
    with pytest.raises(DocumentError, match="No readable text"):
        extract_sections(path, "pdf")
    blank.encrypt("secret")
    blank.write(path)
    with pytest.raises(DocumentError, match="Encrypted"):
        extract_sections(path, "pdf")
    path = tmp_path / "unsafe.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "")
        archive.writestr("word/document.xml", '<!DOCTYPE x [<!ENTITY leak SYSTEM "file:///etc/passwd">]><x>&leak;</x>')
    with pytest.raises(Exception):
        extract_sections(path, "docx")
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "")
        archive.writestr("word/document.xml", "x" * 1_000_000)
    with pytest.raises(DocumentError, match="limits"):
        extract_sections(path, "docx")


def test_chunk_overlap_preserves_source():
    text = "engineering services " * 200
    chunks = make_chunks([{"location": "Page 7", "text": text}])
    assert len(chunks) > 1 and all(chunk["location"] == "Page 7" for chunk in chunks)
    assert chunks[0]["text"][-100:] in chunks[1]["text"]
    assert all(len(chunk["text"]) <= 1200 for chunk in chunks)


def test_processing_timeout_and_missing_file_are_safe(admin_client, db, monkeypatch):
    document = upload(admin_client).json()
    processor = worker(db)
    state = processor.claim()
    def timeout(*args):
        raise subprocess.TimeoutExpired("parser", 30)
    monkeypatch.setattr(processor, "extract", timeout)
    processor.process(state)
    assert "timed out" in admin_client.get(URL + "/" + document["id"]).json()["error_message"]
    storage_path(UUID(document["id"]), "docx").unlink()
    assert admin_client.post(URL + "/" + document["id"] + "/retry").status_code == 409
