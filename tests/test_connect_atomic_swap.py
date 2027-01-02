"""Reconnect must not destroy the working session before login succeeds."""

from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from homeassistant.exceptions import ConfigEntryAuthFailed

from custom_components.xsense import coordinator as coordinator_module
from custom_components.xsense.python_xsense.exceptions import APIFailure


def _coordinator(monkeypatch, *, login_side_effect):
    old_client = NS(close=AsyncMock())
    new_client = NS(close=AsyncMock(), enabled_house_ids=None, cloud_excluded_children={})
    coordinator = coordinator_module.XSenseDataUpdateCoordinator.__new__(
        coordinator_module.XSenseDataUpdateCoordinator
    )
    coordinator.entry = NS(
        data={"email": "user@example.com", "password": "secret"},
        entry_id="entry",
    )
    coordinator.hass = NS(config=NS(language="en"))
    coordinator.xsense = old_client
    coordinator.mqtt_servers = {"server": NS()}
    coordinator._initialized = True
    coordinator._camera_initialized = True
    coordinator._last_camera_update_attempt = object()
    coordinator._camera_station_cache = {"cached": object()}
    disconnect = AsyncMock()
    coordinator._async_disconnect_mqtt = disconnect

    monkeypatch.setattr(coordinator_module, "AsyncXSense", lambda *a, **k: new_client)
    monkeypatch.setattr(
        coordinator_module, "async_get_clientsession", lambda _hass: object()
    )
    monkeypatch.setattr(
        coordinator_module, "enabled_house_ids_for_entry", lambda _entry: None
    )

    async def fake_login(client, email, password):
        if login_side_effect is not None:
            raise login_side_effect

    monkeypatch.setattr(coordinator_module, "_async_init_and_login", fake_login)
    return coordinator, old_client, new_client, disconnect


@pytest.mark.asyncio
async def test_failed_reconnect_keeps_old_client_and_mqtt(monkeypatch):
    coordinator, old_client, new_client, disconnect = _coordinator(
        monkeypatch, login_side_effect=APIFailure("transient login failure")
    )
    from homeassistant.helpers.update_coordinator import UpdateFailed

    with pytest.raises(UpdateFailed):
        await coordinator._connect()

    # Old session is untouched: not closed, not swapped, MQTT not retired.
    assert coordinator.xsense is old_client
    old_client.close.assert_not_awaited()
    disconnect.assert_not_awaited()
    assert coordinator.mqtt_servers
    assert coordinator._initialized is True
    # Only the failed replacement client was closed.
    new_client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_failed_reconnect_auth_failure_keeps_old_client(monkeypatch):
    from custom_components.xsense.python_xsense.exceptions import AuthFailed

    coordinator, old_client, new_client, disconnect = _coordinator(
        monkeypatch, login_side_effect=AuthFailed("bad credentials")
    )

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._connect()

    assert coordinator.xsense is old_client
    old_client.close.assert_not_awaited()
    disconnect.assert_not_awaited()
    new_client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_successful_reconnect_swaps_then_retires_old_client(monkeypatch):
    coordinator, old_client, new_client, disconnect = _coordinator(
        monkeypatch, login_side_effect=None
    )

    await coordinator._connect()

    assert coordinator.xsense is new_client
    disconnect.assert_awaited_once()
    old_client.close.assert_awaited_once()
    new_client.close.assert_not_awaited()
    assert coordinator._initialized is False
