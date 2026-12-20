"""Exercise setup through initialization, authentication, and AWS exchange."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiohttp
import pytest

from custom_components.xsense import config_flow
from custom_components.xsense.python_xsense.exceptions import APIFailure, AuthFailed


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["init", "cognito", "aws"])
@pytest.mark.parametrize("error_type", [APIFailure, TimeoutError, aiohttp.ClientConnectionError])
async def test_setup_network_failure_is_not_invalid_credentials(monkeypatch, stage, error_type):
    from custom_components.xsense.python_xsense.async_xsense import AsyncXSense

    client = AsyncXSense(SimpleNamespace())
    error = error_type("unavailable")
    client.init = AsyncMock(side_effect=error if stage == "init" else None)

    def authenticate(*_args):
        if stage == "cognito":
            raise error
        client.access_token = "access"

    client._cognito_login = authenticate
    client.load_aws = AsyncMock(side_effect=error if stage == "aws" else None)
    monkeypatch.setattr(config_flow, "AsyncXSense", lambda *_args: client)
    monkeypatch.setattr(config_flow, "async_get_clientsession", lambda _hass: object())
    with pytest.raises(config_flow.CannotConnect):
        await config_flow.validate_input(SimpleNamespace(), "user@example.com", "password")
    if stage != "aws":
        client.load_aws.assert_not_awaited()


@pytest.mark.asyncio
async def test_setup_credential_rejection_remains_invalid_auth(monkeypatch):
    client = SimpleNamespace(init=AsyncMock(), login=AsyncMock(side_effect=AuthFailed("rejected")))
    monkeypatch.setattr(config_flow, "AsyncXSense", lambda *_args: client)
    monkeypatch.setattr(config_flow, "async_get_clientsession", lambda _hass: object())
    with pytest.raises(config_flow.InvalidAuth):
        await config_flow.validate_input(SimpleNamespace(), "user@example.com", "password")
