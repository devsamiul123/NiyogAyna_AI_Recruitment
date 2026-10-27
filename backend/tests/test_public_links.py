import asyncio
import json
import time
import pytest
from fastapi import HTTPException
from app.core.config import Settings
from app.core.links import application_origin
from app.core.public_links import public_link_state, publish_link_state
from app.integrations.cloudflare_tunnel import QuickTunnel


def settings(tmp_path):
    return Settings(_env_file=None, quick_tunnel_enabled=True, public_link_state_file=str(tmp_path / 'tunnel.json'))


def test_runtime_origin_is_shared_and_expired_or_untrusted_state_is_ignored(tmp_path):
    config = settings(tmp_path)
    publish_link_state(config, 'running', 'https://fictional-test.trycloudflare.com')
    assert application_origin(config) == 'https://fictional-test.trycloudflare.com'
    for state in [dict(status='running', url='https://fictional-test.trycloudflare.com', expires_at=time.time()-1),
        dict(status='running', url='https://evil.example.com', expires_at=time.time()+30)]:
        (tmp_path / 'tunnel.json').write_text(json.dumps(state))
        assert application_origin(config) == 'http://localhost:8080'


@pytest.mark.parametrize('origin', ['http://localhost:8080', 'http://frontend:80'])
def test_quick_tunnel_uses_fixed_arguments_captures_url_and_stops(tmp_path, monkeypatch, origin):
    monkeypatch.setenv('SMTP_PASSWORD', 'fictional-app-secret')
    calls = []
    class Process:
        returncode = None
        def __init__(self):
            self.stdout = asyncio.StreamReader()
            self.stdout.feed_data(b'INF https://fictional-test.trycloudflare.com\nINF Registered tunnel connection connIndex=0\n')
        def terminate(self):
            self.returncode = 0
            self.stdout.feed_eof()
        def kill(self):
            self.terminate()
        async def wait(self):
            return self.returncode
    async def launch(*args, **kwargs):
        calls.append((args, kwargs))
        return Process()
    async def run():
        config = settings(tmp_path)
        config.quick_tunnel_origin = origin
        manager = QuickTunnel(config, launch)
        assert (await manager.start())['status'] == 'starting'
        for _ in range(20):
            await asyncio.sleep(0)
            if public_link_state(config)['status'] == 'running':
                break
        assert public_link_state(config)['url'] == 'https://fictional-test.trycloudflare.com'
        await manager.start()
        assert len(calls) == 1
        assert calls[0][0][-2:] == ('--url', origin)
        assert calls[0][0][0] == 'cloudflared' and 'shell' not in calls[0][1]
        assert 'SMTP_PASSWORD' not in calls[0][1]['env']
        assert (await manager.stop())['status'] == 'stopped'
    asyncio.run(run())


def test_missing_cloudflared_returns_safe_error_and_invalid_origin_is_rejected(tmp_path):
    async def missing(*args, **kwargs):
        raise FileNotFoundError('private executable details')
    async def run():
        config = settings(tmp_path)
        manager = QuickTunnel(config, missing)
        with pytest.raises(HTTPException) as error:
            await manager.start()
        assert error.value.status_code == 503 and 'private' not in error.value.detail
        assert public_link_state(config)['status'] == 'failed'
        config.quick_tunnel_origin = 'http://169.254.169.254'
        with pytest.raises(HTTPException):
            await manager.start()
    asyncio.run(run())


def test_public_tunnel_controls_are_admin_only_and_opt_in(client, db, monkeypatch):
    from sqlalchemy import select
    from app.core.config import get_settings
    from app.shared.auth.models import User
    from test_auth import login
    monkeypatch.setattr(get_settings(), 'quick_tunnel_enabled', False)
    path = '/api/v1/admin/public-access'
    assert client.get(path).status_code == 403
    assert client.post(path + '/start').status_code == 403
    sample = db.scalar(select(User).where(User.role == 'interviewer'))
    db.add(User(email='tunnel-admin@example.com', full_name='Fictional admin', role='admin', password_hash=sample.password_hash))
    db.commit()
    login(client, email='tunnel-admin@example.com')
    assert client.get(path).json()['status'] == 'disabled'
    assert client.post(path + '/start').status_code == 409
    login(client, 'candidate')
    assert client.post(path + '/stop').status_code == 403
