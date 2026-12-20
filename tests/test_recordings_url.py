"""Recording URL policy for the X-Sense media proxy and cache."""

from types import SimpleNamespace
import asyncio
import socket
import subprocess
import sys
from pathlib import Path

from aiohttp import ClientSession, TCPConnector, web
from aiohttp.abc import AbstractResolver

import pytest

from custom_components.xsense import http, recordings_url


def test_media_access_over_internal_ip_with_real_core():
    root = Path(__file__).resolve().parents[1]
    import os
    result = subprocess.run(
        [sys.executable, str(root / "tests/recordings_access_real_core_check.py")],
        cwd=root, env={**os.environ, "PYTHONPATH": str(root)},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.asyncio
async def test_connection_rejects_private_actual_destination_after_public_validation(monkeypatch):
    hits = []
    async def clip(request):
        hits.append(request.path)
        return web.Response(body=b"must not be read")
    app = web.Application()
    app.router.add_get("/clip", clip)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    class Resolver(AbstractResolver):
        async def resolve(self, host, port=0, family=0):
            return [{"hostname": host, "host": "127.0.0.1", "port": port,
                     "family": socket.AF_INET, "proto": 0, "flags": 0}]
        async def close(self):
            pass
    async def executor(fn, *args):
        return ["1.1.1.1"]
    hass = SimpleNamespace(async_add_executor_job=executor)
    try:
        connector = TCPConnector(resolver=Resolver(), socket_factory=recordings_url._public_socket)
        async with ClientSession(connector=connector) as session:
            with pytest.raises(OSError):
                async with recordings_url.async_recording_get(hass, session, f"http://media.example:{port}/clip"):
                    pytest.fail("private destination was contacted")
        assert not hits
    finally:
        await runner.cleanup()


def test_hls_signing_failure_does_not_return_an_unsigned_url(monkeypatch):
    def fail(*_args, **_kwargs):
        raise RuntimeError("signing unavailable")

    monkeypatch.setattr(http, "async_sign_path", fail)
    with pytest.raises(RuntimeError, match="signing unavailable"):
        http._sign_hls_url(SimpleNamespace(), "/api/xsense/recordings/hls/token/root.m3u8")


@pytest.mark.parametrize("address", ["127.0.0.1", "192.168.1.2", "169.254.1.2", "::1", "224.0.0.1"])
def test_socket_factory_rejects_non_public_unicast(address):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    with pytest.raises(OSError, match="not allowed"):
        recordings_url._public_socket((family, socket.SOCK_STREAM, 0, "", (address, 443)))


@pytest.mark.asyncio
async def test_download_session_is_pooled_and_closed_on_unload():
    tasks = []
    hass = SimpleNamespace(
        data={}, bus=SimpleNamespace(async_listen_once=lambda *args: lambda: None),
        async_create_task=lambda coro, name: tasks.append(asyncio.create_task(coro)),
    )
    session = recordings_url.async_get_recording_session(hass)
    assert recordings_url.async_get_recording_session(hass) is session
    recordings_url.async_close_recording_session(hass)
    await asyncio.gather(*tasks)
    assert session.closed
    assert "_recording_download_session" not in hass.data[http.DOMAIN]


class _Response:
    def __init__(self, status=200, headers=None, url="https://cdn.example/clip.ts"):
        self.status = status
        self.headers = headers or {}
        self.url = url

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class _Session:
    def __init__(self, responses):
        self.responses = list(responses)
        self.urls = []

    def get(self, url, allow_redirects=True):
        self.urls.append((url, allow_redirects))
        return self.responses.pop(0)


def test_recording_url_syntax_rejects_local_and_credentialed_urls():
    assert recordings_url.recording_url_syntax_allowed("https://cdn.example/clip.ts")
    assert not recordings_url.recording_url_syntax_allowed("http://127.0.0.1/clip.ts")
    assert not recordings_url.recording_url_syntax_allowed("http://192.168.1.10/clip.ts")
    assert not recordings_url.recording_url_syntax_allowed("http://localhost/clip.ts")
    assert not recordings_url.recording_url_syntax_allowed("file:///etc/passwd")
    assert not recordings_url.recording_url_syntax_allowed(
        "https://user:pass@cdn.example/clip.ts"
    )


@pytest.mark.asyncio
async def test_recording_get_rejects_redirect_to_private_address():
    session = _Session(
        [
            _Response(
                status=302,
                headers={"Location": "http://127.0.0.1/secret"},
                url="https://cdn.example/clip.ts",
            )
        ]
    )
    hass = SimpleNamespace()

    async def resolve(host):
        return ["1.1.1.1"]

    hass.async_add_executor_job = lambda func, host: resolve(host)

    with pytest.raises(RuntimeError, match="not allowed"):
        async with recordings_url.async_recording_get(
            hass, session, "https://cdn.example/clip.ts"
        ):
            raise AssertionError("private redirect must not be fetched")

    assert session.urls == [("https://cdn.example/clip.ts", False)]


@pytest.mark.asyncio
async def test_proxy_session_token_does_not_extend_expiry():
    hass = SimpleNamespace(data={})
    token = "proxy-token"
    hass.data[http.DOMAIN] = {
        "_recording_hls_tokens": {
            token: {"mode": "proxy", "expires": 10**12, "resources": {}}
        }
    }
    first = http._hls_proxy_session(hass, token)
    expires = first["expires"]
    second = http._hls_proxy_session(hass, token)
    assert second["expires"] == expires
