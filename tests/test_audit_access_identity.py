"""Regression coverage for recording service access and stable device removal."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized

from custom_components.xsense import async_remove_config_entry_device, recordings_media
from custom_components.xsense.entity import _serial_identity
from custom_components.xsense.python_xsense.house import House


@pytest.mark.asyncio
@pytest.mark.parametrize("admin", [False, True, None])
@pytest.mark.parametrize("service", ["refresh_recordings", "cache_recordings", "clear_recordings_cache"])
async def test_recording_management_services_enforce_admin_context(tmp_path, monkeypatch, admin, service):
    hass = HomeAssistant(str(tmp_path))
    hass.auth = SimpleNamespace(async_get_user=AsyncMock(
        return_value=SimpleNamespace(is_admin=admin)))
    for name, result in (
        ("async_refresh_recording_indexes", []),
        ("async_cache_recording_media", {}),
        ("async_clear_recording_caches", None),
    ):
        monkeypatch.setattr(recordings_media, name, AsyncMock(return_value=result))
    await recordings_media.async_register_recording_services(hass)
    context = Context(user_id=None if admin is None else "user")
    if admin is False:
        with pytest.raises(Unauthorized):
            await hass.services.async_call("xsense", service, {}, blocking=True, context=context)
        recordings_media.async_clear_recording_caches.assert_not_awaited()
        recordings_media.async_cache_recording_media.assert_not_awaited()
        recordings_media.async_refresh_recording_indexes.assert_not_awaited()
    else:
        await hass.services.async_call("xsense", service, {}, blocking=True, context=context)


@pytest.mark.asyncio
@pytest.mark.parametrize("child", [False, True])
@pytest.mark.parametrize("replacement", [False, True])
async def test_only_current_stable_device_identity_blocks_removal(child, replacement):
    house = House(None, "house", "Home", "EU", "eu-central-1", "mqtt")
    house.set_stations({"stations": [{
        "stationId": "old-station", "stationSn": "parent", "category": "SBS50",
        "devices": [{"deviceId": "old-child", "deviceSn": "detector", "deviceType": "XS0B-MR"}],
    }]})
    station = house.stations["old-station"]
    entity = station.devices["old-child"] if child else station
    identity = _serial_identity(entity)
    stable_id = entity.entity_id
    entity.entity_id = "new-api-id"
    if replacement:
        entity.sn = "replacement-serial"
    coordinator = SimpleNamespace(
        data={"stations": {station.entity_id: station}, "devices": station.devices},
        _xsense_stable_device_ids={identity: stable_id},
    )
    entry = SimpleNamespace(entry_id="entry", runtime_data=coordinator)
    hass = SimpleNamespace(data={}, config_entries=SimpleNamespace(async_get_entry=lambda _: entry))
    device = SimpleNamespace(identifiers={("xsense", stable_id)})
    assert await async_remove_config_entry_device(hass, entry, device) is replacement
