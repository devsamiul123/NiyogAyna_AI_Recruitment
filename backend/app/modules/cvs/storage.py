import hashlib
import re
from pathlib import Path
from uuid import uuid4
from fastapi import HTTPException
from app.modules.applications.service import cv_path
from app.modules.documents.extract import DocumentError, validate_docx
from app.modules.documents.storage import MAX_FILE_BYTES

MAX_BATCH_FILES = 50
MAX_BATCH_BYTES = 100 * 1024 * 1024
MAX_JOB_FILES = 1000
TYPES = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def store_cv(file):
    name = re.sub(r"[\x00-\x1f\x7f]", "", (file.filename or "").replace("\\", "/").split("/")[-1]).strip()
    file_type = Path(name).suffix.lower().lstrip(".")
    if not name or len(name) > 180 or file_type not in TYPES:
        raise HTTPException(422, "Choose a PDF or DOCX CV with a filename up to 180 characters")
    if file.content_type not in {TYPES[file_type], "application/octet-stream"}:
        raise HTTPException(422, "CV type does not match its extension")
    file_id = uuid4()
    path = cv_path(file_id, file_type)
    size, digest = 0, hashlib.sha256()
    try:
        with path.open("xb") as target:
            path.chmod(0o600)
            while chunk := file.file.read(64 * 1024):
                size += len(chunk)
                if size > MAX_FILE_BYTES:
                    raise HTTPException(413, "Maximum CV size is 10 MB")
                digest.update(chunk)
                target.write(chunk)
        if not size:
            raise HTTPException(422, "CV is empty")
        with path.open("rb") as source:
            signature = source.read(8)
        if file_type == "pdf" and not signature.startswith(b"%PDF-"):
            raise HTTPException(422, "Invalid PDF signature")
        if file_type == "docx":
            if not signature.startswith(b"PK\x03\x04"):
                raise HTTPException(422, "Invalid DOCX signature")
            try:
                validate_docx(path)
            except DocumentError as exc:
                raise HTTPException(422, str(exc)) from None
            except Exception:
                raise HTTPException(422, "Invalid DOCX archive or document") from None
        return {"id": file_id, "filename": name, "file_type": file_type, "size_bytes": size, "content_hash": digest.hexdigest()}
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        file.file.close()
