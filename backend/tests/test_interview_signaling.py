import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from app.main import app
from app.modules.interviews.room.signaling import rooms
from test_interview_sessions import session_setup
from test_auth import login


def test_authenticated_peer_signaling_routes_only_to_the_other_participant(client, db):
    value = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + value["id"]
    assert client.post(path + "/join").status_code == 200
    from app.shared.auth.dependencies import COOKIE_NAME
    host_token = client.cookies.get(COOKIE_NAME)
    client.cookies.clear()
    login(client, "candidate")
    assert client.post(path + "/join").status_code == 200
    with client.websocket_connect(path + "/signal", headers={"Origin": "http://testserver", "Cookie": f"{COOKIE_NAME}={host_token}"}) as host:
        assert host.receive_json() == {"type": "ready", "role": "interviewer", "peer_present": False}
        with client.websocket_connect(path + "/signal", headers={"Origin": "http://testserver"}) as guest:
            assert guest.receive_json()["role"] == "candidate"
            assert host.receive_json()["type"] == "peer-joined"
            host.send_json({"type": "description", "data": {"type": "offer", "sdp": "v=0"}})
            assert guest.receive_json() == {"type": "description", "data": {"type": "offer", "sdp": "v=0"}, "role": "interviewer"}
            guest.send_json({"type": "candidate", "data": {"candidate": "candidate:demo", "sdpMid": "0"}})
            assert host.receive_json()["role"] == "candidate"
            guest.send_json({"type": "ping"})
            assert guest.receive_json()["type"] == "pong"
            with pytest.raises(WebSocketDisconnect) as error:
                with client.websocket_connect(path + "/signal", headers={"Origin": "http://testserver"}) as duplicate:
                    duplicate.receive_json()
            assert error.value.code == 4009
        assert host.receive_json()["type"] == "peer-left"
    assert not rooms


@pytest.mark.parametrize("origin", ["http://evil.example", "", "null"])
def test_socket_rejects_cross_origin_requests(client, db, origin):
    value = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + value["id"]
    client.post(path + "/join")
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect(path + "/signal", headers={"Origin": origin}):
            pass
    assert error.value.code == 1008


def test_unjoined_ended_and_role_spoofing_are_rejected(client, db):
    value = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + value["id"]
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(path + "/signal", headers={"Origin": "http://testserver"}):
            pass
    client.post(path + "/join")
    with client.websocket_connect(path + "/signal", headers={"Origin": "http://testserver"}) as host:
        host.receive_json()
        host.send_json({"type": "description", "data": {"type": "offer", "sdp": "v=0"}, "role": "candidate"})
        with pytest.raises(WebSocketDisconnect):
            host.receive_json()
    client.post(path + "/end")
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(path + "/signal", headers={"Origin": "http://testserver"}):
            pass


def test_relay_configuration_errors_are_private_and_access_is_scoped(client, db, monkeypatch):
    from app.core.config import get_settings
    value = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + value["id"] + "/rtc-config"
    assert client.get(path).json() == {"iceServers": []}
    monkeypatch.setenv("WEBRTC_ICE_SERVERS", '[{"urls":"turn:relay.example.com","username":"demo","credential":"SECRET"}]')
    get_settings.cache_clear()
    assert client.get(path).json()["iceServers"][0]["urls"] == "turn:relay.example.com"
    monkeypatch.setenv("WEBRTC_ICE_SERVERS", "PRIVATE INVALID CONFIG")
    get_settings.cache_clear()
    response = client.get(path)
    assert response.status_code == 503 and "PRIVATE" not in response.text
    get_settings.cache_clear()


def test_single_use_ticket_authenticates_socket_without_cookie(client, db):
    from app.shared.auth.dependencies import COOKIE_NAME
    value = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + value["id"]
    assert client.post(path + "/signal-ticket").status_code == 409
    client.post(path + "/join")
    response = client.post(path + "/signal-ticket")
    assert response.headers["cache-control"] == "no-store"
    ticket = response.json()["ticket"]
    client.cookies.clear()
    protocols = ["niyogayna-call", "ticket." + ticket]
    with client.websocket_connect(path + "/signal", headers={"Origin": "http://testserver"}, subprotocols=protocols) as socket:
        assert socket.accepted_subprotocol == "niyogayna-call"
        assert socket.receive_json()["role"] == "interviewer"
        socket.send_json({"type": "ping"})
        assert socket.receive_json()["type"] == "pong"
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(path + "/signal", headers={"Origin": "http://testserver"}, subprotocols=protocols):
            pass
    assert not client.cookies.get(COOKIE_NAME)
    assert client.post(path + "/signal-ticket").status_code == 401


@pytest.mark.parametrize("invalid", ["expired", "wrong-session", "logout", "cross-origin"])
def test_signal_tickets_preserve_expiry_session_origin_and_login_checks(client, db, invalid):
    from app.modules.interviews.room import signaling
    from app.shared.auth.security import hash_token
    value = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + value["id"]
    client.post(path + "/join")
    ticket = client.post(path + "/signal-ticket").json()["ticket"]
    origin = "http://testserver"
    if invalid == "expired":
        signaling.signal_tickets[hash_token(ticket)]["expires_at"] = 0
    elif invalid == "wrong-session":
        path = "/api/v1/interviews/sessions/00000000-0000-0000-0000-000000000000"
    elif invalid == "logout":
        client.post("/api/v1/auth/logout")
    else:
        origin = "http://evil.example"
    client.cookies.clear()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(path + "/signal", headers={"Origin": origin}, subprotocols=["niyogayna-call", "ticket." + ticket]):
            pass
