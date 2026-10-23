import asyncio
import json
from datetime import datetime, timezone
from secrets import token_urlsafe
from time import monotonic
from urllib.parse import urlsplit
from uuid import UUID
from fastapi import APIRouter, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from app.core.config import get_settings
from app.modules.auth.dependencies import COOKIE_NAME, CurrentUser, Database
from app.modules.auth.models import AuthSession, User
from app.modules.auth.security import hash_token
from app.modules.interviews.sessions import session_for
from app.modules.interviews.guest_access import GUEST_COOKIE, guest_user

router = APIRouter(prefix="/api/v1/interview-sessions", tags=["Interview calls"])
rooms = {}
signal_tickets = {}


class Signal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str = Field(pattern="^(description|candidate|ping)$")
    data: dict | None = None


def socket_user(socket, db, token_hash=None, session_id=None):
    hashes = [token_hash] if token_hash else [hash_token(value) for name in [GUEST_COOKIE, COOKIE_NAME]
        if (value := socket.cookies.get(name, "")) and len(value) <= 128]
    for value in hashes:
        guest = guest_user(db, value, session_id) if session_id else None
        if guest:
            return guest
        user = db.scalar(select(User).join(AuthSession).where(AuthSession.token_hash == value, AuthSession.expires_at > datetime.now(timezone.utc)))
        if user:
            return user
    raise HTTPException(401)


@router.post("/{session_id}/signal-ticket")
def issue_signal_ticket(session_id: UUID, request: Request, response: Response, user: CurrentUser, db: Database):
    record, role = session_for(db, session_id, user)
    if record.status == "completed" or getattr(record, role + "_joined_at") is None:
        raise HTTPException(409, "Join an active interview before connecting the call")
    now = monotonic()
    token_hash = hash_token(request.cookies[GUEST_COOKIE if getattr(user, "guest", False) else COOKIE_NAME])
    for key, value in list(signal_tickets.items()):
        if value["expires_at"] <= now or (value["token_hash"] == token_hash and value["session_id"] == session_id):
            signal_tickets.pop(key, None)
    if len(signal_tickets) >= 1000:
        raise HTTPException(503, "Call connections are busy; try again shortly")
    ticket = token_urlsafe(32)
    signal_tickets[hash_token(ticket)] = {
        "session_id": session_id, "token_hash": token_hash,
        "host": request.headers.get("host", "").lower(), "expires_at": now + 60,
    }
    response.headers["Cache-Control"] = "no-store"
    return {"ticket": ticket}


@router.get("/{session_id}/rtc-config")
def rtc_config(session_id: UUID, user: CurrentUser, db: Database):
    session_for(db, session_id, user)
    if get_settings().interview_media_provider == "livekit":
        return {"transport": "livekit"}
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


async def close_session_connections(session_id):
    for key, ticket in list(signal_tickets.items()):
        if ticket["session_id"] == session_id:
            signal_tickets.pop(key, None)
    from app.modules.interviews.livekit import delete_room
    await delete_room(session_id)
    room = rooms.pop(session_id, {})
    for socket in room.values():
        try:
            await asyncio.wait_for(socket.close(1008, reason="Interview session deleted"), timeout=3)
        except (RuntimeError, WebSocketDisconnect, asyncio.TimeoutError, OSError):
            pass


@router.websocket("/{session_id}/signal")
async def signal_socket(socket: WebSocket, session_id: UUID, db: Database):
    role = None
    token_hash = None
    try:
        origin = urlsplit(socket.headers.get("origin", ""))
        if origin.scheme not in {"http", "https"} or origin.netloc.lower() != socket.headers.get("host", "").lower():
            await socket.close(1008)
            return
        protocols = socket.scope.get("subprotocols", [])
        tickets = [value[7:] for value in protocols if value.startswith("ticket.")]
        if tickets:
            if len(tickets) != 1 or len(tickets[0]) > 128 or "niyogayna-call" not in protocols:
                await socket.close(1008)
                return
            ticket = signal_tickets.pop(hash_token(tickets[0]), None)
            if not ticket or ticket["expires_at"] <= monotonic() or ticket["session_id"] != session_id or ticket["host"] != origin.netloc.lower():
                await socket.close(1008)
                return
            token_hash = ticket["token_hash"]
        user = socket_user(socket, db, token_hash, session_id)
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
        await socket.accept(subprotocol="niyogayna-call" if tickets else None)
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
            user = socket_user(socket, db, token_hash, session_id)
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
