import re
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4
from zipfile import BadZipFile, ZipFile
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import delete, func, select
from app.core.logging import log_event
from app.shared.auth.dependencies import CurrentUser, Database, require_admin
from app.modules.admin.company_documents.models import COMPANY_SCOPE, CompanyDocument, DocumentChunk
from app.modules.admin.company_documents.schemas import DocumentRead, RetrievalRequest, SourceRead
from app.modules.admin.company_documents.service import retrieve_sources
from app.core.files import DOCUMENT_TYPES, MAX_FILE_BYTES
from app.modules.admin.company_documents.storage import storage_path

router = APIRouter(prefix="/api/v1/admin/documents", tags=["Company documents"], dependencies=[Depends(require_admin)])
TYPES = {extension: {mime} for extension, mime in DOCUMENT_TYPES.items()}


def document_or_404(db, document_id):
    document = db.scalar(select(CompanyDocument).where(CompanyDocument.id == document_id, CompanyDocument.scope == COMPANY_SCOPE).with_for_update())
    if not document:
        raise HTTPException(404, "Document not found")
    return document


@router.get("", response_model=list[DocumentRead])
def list_documents(db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return db.scalars(select(CompanyDocument).where(CompanyDocument.scope == COMPANY_SCOPE)
                      .order_by(CompanyDocument.created_at.desc(), CompanyDocument.id).offset(offset).limit(limit)).all()


@router.get("/{document_id}", response_model=DocumentRead)
def get_document(document_id: UUID, db: Database):
    return document_or_404(db, document_id)


@router.post("", response_model=DocumentRead, status_code=202)
def upload_document(file: Annotated[UploadFile, File()], user: CurrentUser, db: Database):
    raw_name = (file.filename or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", raw_name).strip()
    file_type = Path(name).suffix.lower().lstrip(".")
    if not name or len(name) > 180 or file_type not in TYPES:
        raise HTTPException(422, "Choose a PDF or DOCX file with a filename up to 180 characters")
    if file.content_type not in TYPES[file_type] | {"application/octet-stream"}:
        raise HTTPException(422, "File type does not match its extension")
    if db.scalar(select(func.count()).select_from(CompanyDocument).where(CompanyDocument.scope == COMPANY_SCOPE)) >= 200:
        raise HTTPException(409, "Company document limit reached (200); delete unused documents")
    document_id = uuid4()
    path = storage_path(document_id, file_type)
    size = 0
    try:
        with path.open("xb") as target:
            path.chmod(0o600)
            while chunk := file.file.read(64 * 1024):
                size += len(chunk)
                if size > MAX_FILE_BYTES:
                    raise HTTPException(413, "Maximum file size is 10 MB")
                target.write(chunk)
        if size == 0:
            raise HTTPException(422, "The document is empty")
        with path.open("rb") as source:
            signature = source.read(8)
        if file_type == "pdf" and not signature.startswith(b"%PDF-"):
            raise HTTPException(422, "Invalid PDF signature")
        if file_type == "docx":
            if not signature.startswith(b"PK\x03\x04"):
                raise HTTPException(422, "Invalid DOCX signature")
            try:
                with ZipFile(path) as archive:
                    entries = archive.infolist()
                    if not {"[Content_Types].xml", "word/document.xml"}.issubset(archive.namelist()):
                        raise HTTPException(422, "Invalid DOCX document")
                    if len(entries) > 1000 or sum(entry.file_size for entry in entries) > 30 * 1024 * 1024:
                        raise HTTPException(422, "DOCX archive exceeds processing limits")
                    if any(entry.file_size / max(entry.compress_size, 1) > 200 or entry.flag_bits & 1 for entry in entries):
                        raise HTTPException(422, "Unsafe or encrypted DOCX archive")
            except BadZipFile:
                raise HTTPException(422, "Invalid DOCX archive") from None
        document = CompanyDocument(id=document_id, scope=COMPANY_SCOPE, uploaded_by=user.id,
                                   filename=name, file_type=file_type, size_bytes=size)
        db.add(document)
        db.commit()
        db.refresh(document)
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    finally:
        file.file.close()
    log_event("DOCUMENT", "uploaded", job_id=document_id, status="queued")
    return document


@router.post("/retrieve", response_model=list[SourceRead])
def preview_retrieval(payload: RetrievalRequest, db: Database):
    return retrieve_sources(db, scope=COMPANY_SCOPE, query=payload.query, document_ids=payload.document_ids, limit=payload.limit)


@router.post("/{document_id}/retry", response_model=DocumentRead)
def retry_document(document_id: UUID, db: Database):
    document = document_or_404(db, document_id)
    if document.status != "failed":
        raise HTTPException(409, "Only failed documents can be retried")
    if not storage_path(document.id, document.file_type).is_file():
        raise HTTPException(409, "Stored file is missing; delete and upload the document again")
    document.status, document.progress, document.error_message = "queued", 0, None
    db.commit()
    db.refresh(document)
    return document


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: UUID, db: Database):
    document = document_or_404(db, document_id)
    document.status, document.chunk_count = "deleting", 0
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    db.commit()
    try:
        storage_path(document.id, document.file_type).unlink(missing_ok=True)
    except OSError:
        raise HTTPException(503, "File cleanup is pending; retry deletion") from None
    db.delete(document)
    db.commit()
    log_event("DOCUMENT", "deleted", job_id=document_id)
