import base64
import hashlib
import hmac
import json
from uuid import uuid4
from app.core.config import get_settings
from test_auth import login
from test_interview_sessions import session_setup


def test_livekit_credentials_are_scoped_short_lived_and_private(client, db, monkeypatch):
    monkeypatch.setenv("INTERVIEW_MEDIA_PROVIDER", "livekit")
    monkeypatch.setenv("LIVEKIT_URL", "wss://fictional.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "fictional-key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "fictional-secret-" * 4)
    get_settings.cache_clear()
    session = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + session["id"]
    assert client.post(path + "/livekit-token").status_code == 409
    client.post(path + "/join")
    response = client.post(path + "/livekit-token")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert client.get(path + "/rtc-config").json() == {"transport": "livekit"}
    header, payload, signature = response.json()["token"].split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    assert claims["sub"] == session["id"] + ":interviewer"
    assert claims["exp"] - claims["iat"] == 120
    assert claims["video"]["room"] == "interview-" + session["id"]
    assert claims["video"]["canPublishSources"] == ["camera", "microphone"]
    assert not claims["video"]["canPublishData"] and not claims["video"].get("roomAdmin")
    expected = hmac.new(("fictional-secret-" * 4).encode(), (header + "." + payload).encode(), hashlib.sha256).digest()
    assert base64.urlsafe_b64encode(expected).rstrip(b"=").decode() == signature
    assert "fictional-secret" not in response.text
    assert client.post(f"/api/v1/interviews/sessions/{uuid4()}/livekit-token").status_code == 404
    assert client.post(path + "/livekit-token", headers={"X-Requested-With": ""}).status_code == 403
    login(client, "candidate")
    client.post(path + "/join")
    assert client.post(path + "/livekit-token").status_code == 200
    login(client)
    monkeypatch.setenv("LIVEKIT_URL", "ws://insecure.example.invalid")
    get_settings.cache_clear()
    assert client.post(path + "/livekit-token").status_code == 503


def test_livekit_room_cleanup_and_completed_token_rejection(client, db, monkeypatch):
    import httpx
    monkeypatch.setenv("INTERVIEW_MEDIA_PROVIDER", "livekit")
    monkeypatch.setenv("LIVEKIT_URL", "wss://fictional.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "fictional-key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "fictional-secret-" * 4)
    get_settings.cache_clear()
    calls = []
    async def post(self, url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(200, json={}, request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    session = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + session["id"]
    client.post(path + "/join")
    assert client.post(path + "/end").status_code == 200
    assert calls[0][0] == "https://fictional.livekit.cloud/twirp/livekit.RoomService/DeleteRoom"
    assert calls[0][1]["json"]["room"] == "interview-" + session["id"]
    assert client.post(path + "/livekit-token").status_code == 409
