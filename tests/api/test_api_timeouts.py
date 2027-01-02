"""Timeouts, response-size caps and shadow validation for the cloud API."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import aiohttp
import pytest

from custom_components.xsense.python_xsense import async_xsense
from custom_components.xsense.python_xsense.exceptions import APIFailure


class FakeResponse:
    def __init__(self, status=200, payload=None, *, content_length=None, text_body=""):
        self.status = status
        self._payload = payload if payload is not None else {}
        self.content_length = content_length
        self.headers = {}
        self._text_body = text_body

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def json(self):
        return self._payload

    async def text(self):
        return self._text_body or json.dumps(self._payload)


class FakeSession:
    closed = False

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append(("post", url, kwargs))
        return self._responses.pop(0)

    def get(self, url, **kwargs):
        self.calls.append(("get", url, kwargs))
        return self._responses.pop(0)


def _client(session):
    client = async_xsense.AsyncXSense(session)
    client.access_token = "token"
    client.access_token_expiry = datetime(2099, 1, 1, tzinfo=UTC)
    client.clientsecret = b"secret"
    return client


@pytest.mark.asyncio
async def test_api_call_uses_short_explicit_timeout():
    session = FakeSession(
        [FakeResponse(200, {"reCode": 200, "reData": {"ok": True}})]
    )
    client = _client(session)

    assert await client.api_call("102007", unauth=True) == {"ok": True}

    timeout = session.calls[0][2]["timeout"]
    assert isinstance(timeout, aiohttp.ClientTimeout)
    assert timeout.total == 30
    assert timeout.connect == 10


@pytest.mark.asyncio
async def test_api_call_rejects_oversized_response():
    session = FakeSession(
        [
            FakeResponse(
                200,
                {"reCode": 200, "reData": {}},
                content_length=async_xsense.MAX_JSON_RESPONSE_BYTES + 1,
            )
        ]
    )
    client = _client(session)

    with pytest.raises(APIFailure, match="too large"):
        await client.api_call("102007", unauth=True)


@pytest.mark.asyncio
async def test_shadow_get_uses_timeout_and_validates_error_status():
    session = FakeSession([FakeResponse(500, {"message": "server boom"})])
    client = _client(session)
    client._aws_token_expiring = lambda: False

    async def load_aws():
        raise AssertionError("500 must not trigger the 401/403 retry")

    client.load_aws = load_aws
    client._thing_request = lambda station, page: ("https://example.invalid", {})

    with pytest.raises(APIFailure, match="500") as excinfo:
        await client.get_thing(SimpleNamespace(), "mainpage")
    assert "server boom" not in str(excinfo.value)
    timeout = session.calls[0][2]["timeout"]
    assert timeout.total == 30
    assert timeout.connect == 10


@pytest.mark.asyncio
async def test_shadow_get_rejects_non_object_payload():
    session = FakeSession([FakeResponse(200, ["not", "a", "dict"])])
    client = _client(session)
    client._aws_token_expiring = lambda: False
    client._thing_request = lambda station, page: ("https://example.invalid", {})

    with pytest.raises(APIFailure, match="Cannot understand"):
        await client.get_thing(SimpleNamespace(), "mainpage")


@pytest.mark.asyncio
async def test_shadow_get_preserves_404_body_for_callers():
    session = FakeSession([FakeResponse(404, {"state": {}})])
    client = _client(session)
    client._aws_token_expiring = lambda: False
    client._thing_request = lambda station, page: ("https://example.invalid", {})

    assert await client.get_thing(SimpleNamespace(), "missing") == {"state": {}}
    assert client._lastres.status == 404


@pytest.mark.asyncio
async def test_refresh_uses_explicit_timeout():
    session = FakeSession(
        [
            FakeResponse(
                200,
                {},
                text_body=json.dumps(
                    {
                        "AuthenticationResult": {
                            "AccessToken": "a",
                            "IdToken": "i",
                            "RefreshToken": "r",
                            "ExpiresIn": 3600,
                        }
                    }
                ),
            )
        ]
    )
    client = _client(session)
    client.refresh_token = "refresh-token"
    client.username = "user@example.com"

    await client.refresh()

    timeout = session.calls[0][2]["timeout"]
    assert isinstance(timeout, aiohttp.ClientTimeout)
    assert timeout.total == 30
