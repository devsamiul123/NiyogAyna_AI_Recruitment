import json
import os
import re
import time
from pathlib import Path
from app.core.config import get_settings

QUICK_ORIGIN = re.compile(r"https://[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com")


def public_link_state(settings=None):
    settings = settings or get_settings()
    if not settings.quick_tunnel_enabled:
        return {"status": "disabled", "url": ""}
    try:
        path = Path(settings.public_link_state_file)
        if path.stat().st_size > 2048:
            raise ValueError()
        state = json.loads(path.read_text(encoding="utf-8"))
        if state["expires_at"] <= time.time():
            return {"status": "stopped", "url": ""}
        if state["status"] not in {"starting", "running", "failed", "stopped"}:
            raise ValueError()
        url = state.get("url", "")
        if url and not QUICK_ORIGIN.fullmatch(url):
            raise ValueError()
        return {"status": state["status"], "url": url if state["status"] == "running" else ""}
    except (OSError, ValueError, KeyError, TypeError):
        return {"status": "stopped", "url": ""}


def runtime_public_origin(settings=None):
    return public_link_state(settings).get("url") or None


def publish_link_state(settings, status, url=""):
    if url and not QUICK_ORIGIN.fullmatch(url):
        raise ValueError("Invalid Quick Tunnel hostname")
    path = Path(settings.public_link_state_file)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"status": status, "url": url, "expires_at": time.time() + 35}), encoding="utf-8")
    os.replace(temporary, path)
