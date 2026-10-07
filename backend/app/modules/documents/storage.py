from pathlib import Path
from uuid import UUID
from app.core.config import get_settings

MAX_FILE_BYTES = 10 * 1024 * 1024


def storage_path(document_id: UUID, file_type: str) -> Path:
    if file_type not in {"pdf", "docx"}:
        raise ValueError("Unsupported document type")
    directory = Path(get_settings().document_storage_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / f"{UUID(str(document_id))}.{file_type}"
    if path.is_symlink() or path.resolve().parent != directory:
        raise ValueError("Invalid document storage path")
    return path
