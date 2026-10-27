import asyncio
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select
from app.modules.interviews.models import Interview, InterviewAccessGrant, InterviewGuestSession
from app.shared.applications.models import ApplicationCV
from app.shared.auth.security import hash_token
from app.shared.auth.models import User
from app.modules.interviews.room.guest_access import GUEST_COOKIE, issue_access
from app.modules.interviews.schedule.invitations.models import InterviewInvitation
from test_invitations import ranked, smtp_settings, FakeMailer, payload, processor
from test_screening import scoring_provider, drain


def delivered_link(client, db, ranked):
    job_id, _, rows = ranked
    response = client.post(f'/api/v1/interviews/invitations/jobs/{job_id}', json=payload(rows[:1]))
    assert response.status_code == 202, response.text
    invitation = response.json()[0]
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    token = parse_qs(urlsplit(mailer.sent[0]["meeting_url"]).fragment)["invite"][0]
    return invitation, token


def test_guest_link_joins_only_one_room_without_account_and_can_signal(client, db, ranked, monkeypatch):
    invitation, token = delivered_link(client, db, ranked)
    identifier = invitation["interview_id"]
    account_count = len(db.scalars(select(User)).all())
    client.cookies.clear()
    prefix = f'/api/v1/interviews/sessions/{identifier}'
    assert client.post(f'/api/v1/interviews/sessions/{uuid4()}/access', json={"token": token}).status_code == 403
    response = client.post(prefix + '/access', json={"token": token})
    assert response.status_code == 200, response.text
    assert 'HttpOnly' in response.headers['set-cookie'] and 'SameSite=strict' in response.headers['set-cookie']
    assert client.get(prefix + '/access-status').json() == {"role": "candidate", "guest": True}
    assert client.post(prefix + '/join').status_code == 200
    assert db.get(Interview, UUID(identifier)).candidate_user_id is None
    assert len(db.scalars(select(User)).all()) == account_count
    assert client.post(prefix + '/transcription-consent', json={"enabled": True}).status_code == 200
    assert client.get(prefix + '/rtc-config').status_code == 200
    ticket = client.post(prefix + '/signal-ticket').json()['ticket']
    with client.websocket_connect(prefix + '/signal', headers={"origin": "http://testserver"}, subprotocols=['niyogayna-call', 'ticket.' + ticket]) as socket:
        assert socket.receive_json()['role'] == 'candidate'
        socket.send_json({"type": "ping"})
        assert socket.receive_json()['type'] == 'pong'
    from pydantic import SecretStr
    from app.core.config import get_settings
    config = get_settings()
    monkeypatch.setattr(config, 'interview_media_provider', 'livekit')
    monkeypatch.setattr(config, 'livekit_url', 'wss://fictional.livekit.cloud')
    monkeypatch.setattr(config, 'livekit_api_key', SecretStr('fictional-key'))
    monkeypatch.setattr(config, 'livekit_api_secret', SecretStr('fictional-secret-with-at-least-32-characters'))
    media = client.post(prefix + '/livekit-token')
    assert media.status_code == 200, media.text
    assert media.json()['url'] == 'wss://fictional.livekit.cloud'
    for path in ['/api/v1/auth/me', '/api/v1/interviews/sessions', '/api/v1/admin/users', prefix + '/transcript', prefix + '/identity', f'/api/v1/interviews/sessions/{uuid4()}']:
        assert client.get(path).status_code in {401, 403}
    assert client.post(prefix + '/start').status_code in {401, 403}
    assert client.post(prefix + '/access', json={"token": token}).status_code == 200
    client.cookies.clear()
    assert client.post(prefix + '/access', json={"token": token}).status_code == 403
    db.expire_all()
    grant = db.get(InterviewAccessGrant, hash_token(token))
    assert grant.used_at and grant.token_hash != token
    assert '#invite=' not in db.get(InterviewInvitation, UUID(invitation['id'])).meeting_url
    assert db.scalar(select(InterviewGuestSession)).token_hash != token


@pytest.mark.parametrize('change', ['ended', 'expired', 'cookie_expired', 'rescheduled', 'contact', 'account', 'rotated', 'deleted'])
def test_guest_cookie_is_revoked_when_invitation_sources_change(client, db, ranked, change):
    invitation, token = delivered_link(client, db, ranked)
    identifier = UUID(invitation['interview_id'])
    client.cookies.clear()
    prefix = f'/api/v1/interviews/sessions/{identifier}'
    assert client.post(prefix + '/access', json={"token": token}).status_code == 200
    record = db.get(Interview, identifier)
    if change == 'ended':
        record.status = 'completed'
    elif change == 'expired':
        db.get(InterviewAccessGrant, hash_token(token)).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    elif change == 'cookie_expired':
        db.scalar(select(InterviewGuestSession)).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    elif change == 'rescheduled':
        record.scheduled_at += timedelta(hours=1)
    elif change == 'contact':
        db.get(ApplicationCV, record.cv_id).screening_contact = {"email": "changed@example.com"}
    elif change == 'account':
        from app.modules.candidates.models import Candidate
        db.get(Candidate, record.candidate_id).user_id = db.scalar(select(User.id).where(User.role == 'candidate'))
    elif change == 'rotated':
        issue_access(db, db.get(InterviewInvitation, UUID(invitation['id'])))
    else:
        db.delete(record)
    db.commit()
    assert client.get(prefix).status_code == 401
    if change == 'deleted':
        assert db.scalar(select(InterviewGuestSession)) is None


def test_guest_exchange_rejects_cross_site_and_tampered_tokens(client, db, ranked, monkeypatch):
    invitation, token = delivered_link(client, db, ranked)
    client.cookies.clear()
    path = '/api/v1/interviews/sessions/' + invitation['interview_id'] + '/access'
    assert client.post(path, json={"token": token}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.post(path, json={"token": token[:-1] + ('a' if token[-1] != 'a' else 'b')}).status_code == 403
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), 'application_base_url', 'https://interviews.example.com')
    response = client.post(path, json={"token": token})
    assert response.status_code == 200
    assert 'Secure' in response.headers['set-cookie']


def test_latest_runtime_origin_is_used_when_sending_and_stopped_tunnel_blocks_invites(client, db, ranked, monkeypatch, tmp_path):
    from app.core.config import get_settings
    from app.core.public_links import publish_link_state
    config = get_settings()
    monkeypatch.setattr(config, 'quick_tunnel_enabled', True)
    monkeypatch.setattr(config, 'public_link_state_file', str(tmp_path / 'tunnel.json'))
    job_id, _, rows = ranked
    path = f'/api/v1/interviews/invitations/jobs/{job_id}'
    assert client.post(path, json=payload(rows[:1])).status_code == 503
    publish_link_state(config, 'running', 'https://fictional-first.trycloudflare.com')
    response = client.post(path, json=payload(rows[:1]))
    assert response.status_code == 202, response.text
    publish_link_state(config, 'stopped')
    assert not asyncio.run(processor(db, FakeMailer()).run_one())
    publish_link_state(config, 'running', 'https://fictional-second.trycloudflare.com')
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    assert mailer.sent[0]['meeting_url'].startswith('https://fictional-second.trycloudflare.com/interviews/')
    assert '#invite=' in mailer.sent[0]['meeting_url']
    assert '#invite=' not in client.get(path).json()['invitations'][0]['meeting_url']


def test_owner_can_replace_a_sent_link_and_revoke_its_previous_guest_cookie(client, db, ranked):
    from test_auth import login
    invitation, token = delivered_link(client, db, ranked)
    prefix = '/api/v1/interviews/sessions/' + invitation['interview_id']
    client.cookies.clear()
    assert client.post(prefix + '/access', json={"token": token}).status_code == 200
    guest_cookie = client.cookies.get(GUEST_COOKIE)
    login(client)
    path = f'/api/v1/invitations/jobs/{ranked[0]}/{invitation["id"]}/renew-access'
    assert client.post(path).status_code == 202
    client.cookies.clear()
    client.cookies.set(GUEST_COOKIE, guest_cookie)
    assert client.get(prefix).status_code == 401
    assert client.post(prefix + '/access', json={"token": token}).status_code == 403
    mailer = FakeMailer()
    asyncio.run(drain(processor(db, mailer)))
    replacement = parse_qs(urlsplit(mailer.sent[0]['meeting_url']).fragment)['invite'][0]
    assert replacement != token
    assert client.post(prefix + '/access', json={"token": replacement}).status_code == 200
