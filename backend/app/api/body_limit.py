from tempfile import SpooledTemporaryFile
from starlette.responses import JSONResponse
from app.core.files import MAX_FILE_BYTES


class DocumentBodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "").rstrip("/")
        document_upload = path == "/api/v1/admin/documents"
        cv_upload = path.startswith("/api/v1/candidate/applications/") and path.endswith("/cv")
        bulk_upload = path.startswith(("/api/v1/cv-workspace/jobs/", "/api/v1/cvs/jobs/")) and path.endswith("/upload")
        audio_upload = path.startswith(("/api/v1/interviews/sessions/", "/api/v1/interview-sessions/")) and path.endswith("/audio")
        if scope["type"] != "http" or scope["method"] != "POST" or not (document_upload or cv_upload or bulk_upload or audio_upload):
            await self.app(scope, receive, send)
            return
        limit = (100 * 1024 * 1024 + 1024 * 1024) if bulk_upload else MAX_FILE_BYTES + 64 * 1024
        if audio_upload:
            limit = 350000 + 65536
        detail_message = "Maximum combined upload size is 100 MB" if bulk_upload else "Maximum file size is 10 MB"
        if audio_upload:
            detail_message = "Maximum audio chunk size is 350 KB"
        headers = dict(scope["headers"])
        try:
            too_large = int(headers.get(b"content-length", b"0")) > limit
        except ValueError:
            too_large = True
        if too_large:
            await JSONResponse({"detail": detail_message}, status_code=413)(scope, receive, send)
            return
        with SpooledTemporaryFile(max_size=1024 * 1024) as body:
            size = 0
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                content = message.get("body", b"")
                size += len(content)
                if size > limit:
                    await JSONResponse({"detail": detail_message}, status_code=413)(scope, receive, send)
                    return
                body.write(content)
                if not message.get("more_body", False):
                    break
            body.seek(0)
            remaining = size

            async def replay():
                nonlocal remaining
                if remaining == 0:
                    return await receive()
                content = body.read(64 * 1024)
                remaining -= len(content)
                return {"type": "http.request", "body": content, "more_body": remaining > 0}

            if size == 0:
                async def replay_empty():
                    return {"type": "http.request", "body": b"", "more_body": False}
                await self.app(scope, replay_empty, send)
            else:
                await self.app(scope, replay, send)
