import shutil
import time
from pathlib import Path
from app.core.config import get_settings


def scratch_directory():
    storage = Path(get_settings().cv_storage_dir).resolve()
    directory = storage / ".temporary"
    if directory.is_symlink() or directory.resolve().parent != storage:
        raise ValueError("Invalid temporary CV directory")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    return directory


def purge_temporary_media():
    directory = scratch_directory()
    for path in directory.glob("cv-ocr-*"):
        if path.is_symlink() or not path.is_dir() or path.resolve().parent != directory.resolve():
            continue
        if path.stat().st_mtime < time.time() - 3600:
            shutil.rmtree(path)
