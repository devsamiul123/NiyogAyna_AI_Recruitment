from ipaddress import ip_address, ip_network
from urllib.parse import urlsplit, urlunsplit
from fastapi import HTTPException
from app.core.config import get_settings
from app.core.public_links import runtime_public_origin


def application_origin(settings=None):
    settings = settings or get_settings()
    base = (runtime_public_origin(settings) or settings.application_base_url).rstrip("/")
    if any(ord(char) < 33 or ord(char) == 127 for char in base) or "\\" in base:
        raise HTTPException(503, "Configure a valid APPLICATION_BASE_URL origin")
    try:
        parsed = urlsplit(base)
        valid_port = parsed.port is None or 1 <= parsed.port <= 65535
    except ValueError:
        raise HTTPException(503, "Configure a valid APPLICATION_BASE_URL origin") from None
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password
        or parsed.query or parsed.fragment or parsed.path or len(base) > 200 or not valid_port):
        raise HTTPException(503, "Configure a valid APPLICATION_BASE_URL origin")
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        try:
            address = ip_address(parsed.hostname)
            private_lan = any(address in ip_network(network) for network in ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"])
        except ValueError:
            private_lan = False
        if not private_lan:
            raise HTTPException(503, "Public application links require HTTPS; private LAN IPv4 may use HTTP")
    return base


def interview_link():
    return application_origin() + "/candidate/interviews"


def reachable_meeting_link(value):
    parsed = urlsplit(value)
    if parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        return value
    origin = urlsplit(application_origin())
    return urlunsplit((origin.scheme, origin.netloc, parsed.path, parsed.query, parsed.fragment))
