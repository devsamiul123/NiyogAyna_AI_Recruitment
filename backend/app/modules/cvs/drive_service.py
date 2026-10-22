import re
from urllib.parse import urlsplit

from fastapi import HTTPException

from app.integrations.google_drive import configured

ACTIVE = {"queued", "running"}


def folder_id(value):
    value = value.strip()
    if value.startswith("https://"):
        try:
            parsed = urlsplit(value)
        except ValueError:
            raise HTTPException(422, "Use a valid Google Drive folder URL") from None
        match = re.fullmatch(r"/drive/(?:u/\d+/)?folders/([\w-]+)/*", parsed.path, flags=re.ASCII)
        if parsed.netloc != "drive.google.com" or not match:
            raise HTTPException(422, "Use a Google Drive folder URL or folder ID")
        value = match[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", value):
        raise HTTPException(422, "Use a Google Drive folder URL or folder ID")
    return value


def sync_read(sync, settings):
    return {"configured": configured(settings), "folder_id": sync.folder_id if sync else "",
            "form": sync.form_details if sync else None,
            "status": sync.status if sync else "idle", "checked_at": sync.checked_at if sync else None,
            "result": sync.result if sync else None, "error_message": sync.error_message if sync else None}
