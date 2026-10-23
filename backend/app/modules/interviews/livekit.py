import base64
import hashlib
import hmac
import json
import time
from urllib.parse import urlsplit
from uuid import UUID
import httpx
from fastapi import APIRouter, HTTPException
from app.core.config import get_settings
from app.core.logging import log_event
from app.modules.auth.dependencies import CurrentUser, Database
from app.modules.interviews.sessions import session_for

router = APIRouter(prefix="/api/v1/interview-sessions", tags=["Interview calls"])


def configuration():
    settings = get_settings()
    url = urlsplit(settings.livekit_url)
    if url.scheme != "wss" or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in {"", "/"}:
        raise HTTPException(503, "Configure a public LiveKit WSS URL")
    if not settings.livekit_api_key.get_secret_value() or len(settings.livekit_api_secret.get_secret_value()) < 32:
        raise HTTPException(503, "Configure LiveKit API credentials on the server")
    return settings


def token(settings, identity, grants):
    def encode(value):
        return base64.urlsafe_b64encode(value).rstrip(b"=").decode()
    now = int(time.time())
    claims = {"iss": settings.livekit_api_key.get_secret_value(), "sub": identity, "iat": now, "nbf": now - 5,
        "exp": now + 120, "video": grants}
    unsigned = encode(b'{"alg":"HS256","typ":"JWT"}') + "." + encode(json.dumps(claims, separators=(",", ":")).encode())
    signature = hmac.new(settings.livekit_api_secret.get_secret_value().encode(), unsigned.encode(), hashlib.sha256).digest()
    return unsigned + "." + encode(signature)


@router.post("/{session_id}/livekit-token")
def join_token(session_id: UUID, user: CurrentUser, db: Database):
    record, role = session_for(db, session_id, user)
    if record.status == "completed" or getattr(record, role + "_joined_at") is None:
        raise HTTPException(409, "Join an active interview before connecting the call")
    if get_settings().interview_media_provider != "livekit":
        raise HTTPException(409, "LiveKit is not enabled")
    settings = configuration()
    grants = {"room": "interview-" + str(session_id), "roomJoin": True, "canPublish": True, "canSubscribe": True,
        "canPublishData": False, "canPublishSources": ["camera", "microphone"], "canUpdateOwnMetadata": False}
    return {"url": settings.livekit_url, "token": token(settings, str(session_id) + ":" + role, grants)}


async def delete_room(session_id):
    if get_settings().interview_media_provider != "livekit":
        return
    try:
        settings = configuration()
        authorization = token(settings, "server", {"roomCreate": True})
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.post(settings.livekit_url.replace("wss://", "https://", 1).rstrip("/") + "/twirp/livekit.RoomService/DeleteRoom",
                headers={"Authorization": "Bearer " + authorization}, json={"room": "interview-" + str(session_id)})
            if response.status_code != 404:
                response.raise_for_status()
    except Exception as error:
        log_event("INTERVIEW", "livekit_room_cleanup_failed", error_type=type(error).__name__)
