from tempfile import SpooledTemporaryFile
from starlette.responses import JSONResponse
from app.modules.documents.storage import MAX_FILE_BYTES


class DocumentBodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "").rstrip("/")
        document_upload = path == "/api/v1/admin/documents"
        cv_upload = path.startswith("/api/v1/candidate/applications/") and path.endswith("/cv")
        if scope["type"] != "http" or scope["method"] != "POST" or not (document_upload or cv_upload):
            await self.app(scope, receive, send)
            return
        limit = MAX_FILE_BYTES + 64 * 1024
        headers = dict(scope["headers"])
        try:
            too_large = int(headers.get(b"content-length", b"0")) > limit
        except ValueError:
            too_large = True
        if too_large:
            await JSONResponse({"detail": "Maximum file size is 10 MB"}, status_code=413)(scope, receive, send)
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
                    await JSONResponse({"detail": "Maximum file size is 10 MB"}, status_code=413)(scope, receive, send)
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
