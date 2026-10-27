import asyncio
import os
import subprocess
from time import monotonic
from urllib.parse import urlsplit
from fastapi import HTTPException
from app.core.config import get_settings
from app.core.public_links import QUICK_ORIGIN, public_link_state, publish_link_state


class QuickTunnel:
    def __init__(self, settings=None, launch=None):
        self.settings = settings or get_settings()
        self.launch = launch or asyncio.create_subprocess_exec
        self.process = self.task = None
        self.lock = asyncio.Lock()

    async def start(self):
        async with self.lock:
            if not self.settings.quick_tunnel_enabled:
                raise HTTPException(409, "Enable QUICK_TUNNEL_ENABLED on the server first")
            if self.process and self.process.returncode is None:
                return public_link_state(self.settings)
            if self.task:
                await self.task
            origin = urlsplit(self.settings.quick_tunnel_origin)
            if origin.scheme != "http" or origin.hostname not in {"localhost", "127.0.0.1", "frontend"} or origin.username or origin.password or origin.path not in {"", "/"} or origin.query or origin.fragment:
                raise HTTPException(503, "Configure a local QUICK_TUNNEL_ORIGIN")
            allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "HOME", "USERPROFILE",
                "LOCALAPPDATA", "APPDATA", "SSL_CERT_FILE", "SSL_CERT_DIR", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "LANG", "LC_ALL", "TZ"}
            environment = {key: value for key, value in os.environ.items() if key.upper() in allowed}
            try:
                publish_link_state(self.settings, "starting")
                self.process = await self.launch("cloudflared", "tunnel", "--no-autoupdate", "--metrics", "127.0.0.1:0",
                    "--url", self.settings.quick_tunnel_origin, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT, env=environment,
                    **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
            except (OSError, NotImplementedError):
                try:
                    publish_link_state(self.settings, "failed")
                except OSError:
                    pass
                raise HTTPException(503, "cloudflared could not start; rebuild the backend image or check the native installation") from None
            self.task = asyncio.create_task(self.monitor(self.process))
            return public_link_state(self.settings)

    async def monitor(self, process):
        url, connected, started = "", False, monotonic()
        try:
            while process.returncode is None:
                try:
                    raw = await asyncio.wait_for(process.stdout.readline(), timeout=10)
                except asyncio.TimeoutError:
                    raw = None
                if raw == b"":
                    break
                if raw:
                    line = raw.decode("utf-8", errors="replace")
                    found = QUICK_ORIGIN.search(line)
                    if found:
                        url = found.group()
                    if "Registered tunnel connection" in line:
                        connected = True
                if not connected and monotonic() - started > 120:
                    break
                publish_link_state(self.settings, "running" if connected and url else "starting", url if connected else "")
        except (OSError, ValueError):
            pass
        finally:
            if process.returncode is None:
                self.terminate(process)
            try:
                await asyncio.wait_for(process.wait(), 5)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
            try:
                publish_link_state(self.settings, "failed")
            except OSError:
                pass

    @staticmethod
    def terminate(process):
        try:
            process.terminate()
        except ProcessLookupError:
            pass

    async def stop(self):
        async with self.lock:
            if self.process and self.process.returncode is None:
                self.terminate(self.process)
            if self.task:
                await self.task
            if self.settings.quick_tunnel_enabled:
                publish_link_state(self.settings, "stopped")
            self.process = self.task = None
            return public_link_state(self.settings)
