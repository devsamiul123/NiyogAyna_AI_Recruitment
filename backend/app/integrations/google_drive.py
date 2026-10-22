import json
import re
from time import monotonic

from app.core.files import DOCUMENT_TYPES as TYPES, MAX_FILE_BYTES


def configured(settings):
    return bool(settings.google_drive_client_id and settings.google_drive_client_secret.get_secret_value()
                and settings.google_drive_refresh_token.get_secret_value())


class DriveError(Exception):
    pass


class GoogleDrive:
    def __init__(self, client, settings):
        self.client, self.settings = client, settings
        self.headers = {}

    def request(self, method, url, limit=1024 * 1024, **kwargs):
        with self.client.stream(method, url, timeout=30, follow_redirects=False, **kwargs) as response:
            if response.status_code in {401, 403}:
                raise DriveError("Google denied access. Enable the requested Google API and check authorization and sharing permissions.")
            if response.status_code == 404:
                raise DriveError("Drive folder or file was not found or is not shared with the authorized Google account.")
            if not response.is_success:
                raise DriveError("Google Drive request failed. Check credentials, quota and connectivity, then retry.")
            content = bytearray()
            started = monotonic()
            for chunk in response.iter_bytes(64 * 1024):
                if len(content) + len(chunk) > limit:
                    raise DriveError("Drive response exceeds the allowed size (CVs: 10 MB).")
                if monotonic() - started > 30:
                    raise DriveError("Google Drive download timed out. Retry the import.")
                content.extend(chunk)
            return bytes(content)

    def data(self, method, url, **kwargs):
        try:
            value = json.loads(self.request(method, url, **kwargs))
        except ValueError:
            raise DriveError("Google Drive returned an unreadable response.") from None
        if not isinstance(value, dict):
            raise DriveError("Google Drive returned an unexpected response.")
        return value

    def authorize(self):
        value = self.data("POST", "https://oauth2.googleapis.com/token", data={
            "client_id": self.settings.google_drive_client_id,
            "client_secret": self.settings.google_drive_client_secret.get_secret_value(),
            "refresh_token": self.settings.google_drive_refresh_token.get_secret_value(), "grant_type": "refresh_token"})
        if not isinstance(value.get("access_token"), str) or not value["access_token"]:
            raise DriveError("Google authorization failed. Check the Drive refresh token.")
        self.headers = {"Authorization": "Bearer " + value["access_token"]}

    def check_folder(self, folder):
        base = "https://www.googleapis.com/drive/v3/files"
        metadata = self.data("GET", base + "/" + folder, headers=self.headers,
                             params={"fields": "mimeType,trashed", "supportsAllDrives": "true"})
        if metadata.get("mimeType") != "application/vnd.google-apps.folder" or metadata.get("trashed"):
            raise DriveError("Choose an available Google Drive folder.")

    def files(self, folder):
        base = "https://www.googleapis.com/drive/v3/files"
        self.check_folder(folder)
        token = None
        for _ in range(100):
            params = {"q": f"'{folder}' in parents and trashed = false and (mimeType = '{TYPES['pdf']}' or mimeType = '{TYPES['docx']}')",
                      "fields": "nextPageToken,incompleteSearch,files(id,name,mimeType,size)", "pageSize": 100,
                      "orderBy": "createdTime,name", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
            if token:
                params["pageToken"] = token
            result = self.data("GET", base, headers=self.headers, params=params)
            if result.get("incompleteSearch"):
                raise DriveError("Google returned an incomplete folder search. Retry or use a smaller folder.")
            for item in result.get("files", []):
                if not isinstance(item, dict) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", item.get("id", "")):
                    raise DriveError("Google returned invalid file metadata.")
                yield item
            token = result.get("nextPageToken")
            if not token:
                return
        raise DriveError("Folder scan reached 10,000 files. Use a smaller CV folder.")

    def download(self, item):
        return self.request("GET", "https://www.googleapis.com/drive/v3/files/" + item["id"],
                            limit=MAX_FILE_BYTES, headers=self.headers, params={"alt": "media", "supportsAllDrives": "true"})
