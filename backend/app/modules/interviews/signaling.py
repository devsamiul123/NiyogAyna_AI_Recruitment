import asyncio
import json
from datetime import datetime, timezone
from time import monotonic
from urllib.parse import urlsplit
from uuid import UUID
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from app.core.config import get_settings
from app.modules.auth.dependencies import COOKIE_NAME, CurrentUser, Database
from app.modules.auth.models import AuthSession, User
from app.modules.auth.security import hash_token
from app.modules.interviews.sessions import session_for

router = APIRouter(prefix="/api/v1/interview-sessions", tags=["Interview calls"])
rooms = {}


class Signal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str = Field(pattern="^(description|candidate|ping)$")
    data: dict | None = None


def socket_user(socket, db):
    token = socket.cookies.get(COOKIE_NAME, "")
    if not token or len(token) > 128:
        raise HTTPException(401)
    user = db.scalar(select(User).join(AuthSession).where(AuthSession.token_hash == hash_token(token), AuthSession.expires_at > datetime.now(timezone.utc)))
    if not user:
        raise HTTPException(401)
    return user


@router.get("/{session_id}/rtc-config")
def rtc_config(session_id: UUID, user: CurrentUser, db: Database):
    session_for(db, session_id, user)
    try:
        servers = json.loads(get_settings().webrtc_ice_servers)
        if not isinstance(servers, list) or len(servers) > 8:
            raise ValueError()
        for server in servers:
            urls = server.get("urls", [])
            if isinstance(urls, str):
                urls = [urls]
            if not urls or any(not isinstance(url, str) or not url.startswith(("stun:", "stuns:", "turn:", "turns:")) for url in urls):
                raise ValueError()
        return {"iceServers": servers}
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(503, "Call relay configuration is invalid") from None


async def notify(socket, value):
    try:
        await socket.send_json(value)
    except (RuntimeError, WebSocketDisconnect):
        pass


@router.websocket("/{session_id}/signal")
async def signal_socket(socket: WebSocket, session_id: UUID, db: Database):
    role = None
    try:
        origin = urlsplit(socket.headers.get("origin", ""))
        if origin.scheme not in {"http", "https"} or origin.netloc.lower() != socket.headers.get("host", "").lower():
            await socket.close(1008)
            return
        user = socket_user(socket, db)
        record, role = session_for(db, session_id, user)
        if record.status == "completed" or getattr(record, role + "_joined_at") is None:
            await socket.close(1008)
            return
        room = rooms.setdefault(session_id, {})
        if role in room:
            await socket.close(4009)
            return
        room[role] = socket
        other_role = "candidate" if role == "interviewer" else "interviewer"
        await socket.accept()
        await socket.send_json({"type": "ready", "role": role, "peer_present": other_role in room})
        if other_role in room:
            await notify(room[other_role], {"type": "peer-joined"})
        window, count = monotonic(), 0
        while True:
            try:
                raw = await asyncio.wait_for(socket.receive_text(), timeout=15)
            except asyncio.TimeoutError:
                raw = '{"type":"ping"}'
            db.expire_all()
            user = socket_user(socket, db)
            record, current_role = session_for(db, session_id, user)
            if current_role != role or record.status == "completed":
                await socket.close(1008)
                break
            if monotonic() - window > 60:
                window, count = monotonic(), 0
            count += 1
            if len(raw.encode("utf-8")) > 65536 or count > 180:
                await socket.close(1009)
                break
            message = Signal.model_validate_json(raw)
            if message.type == "ping":
                await socket.send_json({"type": "pong"})
                continue
            data = message.data
            if message.type == "description":
                if not data or data.get("type") not in {"offer", "answer"} or not isinstance(data.get("sdp"), str) or len(data["sdp"]) > 60000:
                    await socket.close(1008)
                    break
            elif data is not None and (not isinstance(data.get("candidate"), str) or len(data["candidate"]) > 8000):
                await socket.close(1008)
                break
            if other_role in room:
                await notify(room[other_role], {"type": message.type, "data": data, "role": role})
    except WebSocketDisconnect:
        pass
    except (HTTPException, ValueError, TypeError):
        await socket.close(1008)
    finally:
        room = rooms.get(session_id, {})
        if role and room.get(role) is socket:
            del room[role]
            for peer in list(room.values()):
                await notify(peer, {"type": "peer-left"})
            if not room:
                rooms.pop(session_id, None)
