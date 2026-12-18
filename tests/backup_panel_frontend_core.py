"""Isolated real Core HTTP/frontend for the Backup panel lifecycle regression."""

import asyncio
import json
import logging
import socket
import sys
from pathlib import Path

from homeassistant import auth
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers import area_registry as ar, floor_registry as fr
from homeassistant.helpers.recorder import async_initialize_recorder
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_setup as setup_loader
from homeassistant.setup import async_setup_component

from custom_components.xsense import migration_http


async def main(directory):
    logging.basicConfig(level=logging.WARNING)
    hass = HomeAssistant(directory)
    hass.config.skip_pip = True
    setup_loader(hass)
    hass.config_entries = ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    dr.async_setup(hass)
    await dr.async_load(hass)
    await er.async_load(hass)
    await ar.async_load(hass)
    await fr.async_load(hass)
    hass.auth = await auth.auth_manager_from_config(hass, [{"type": "homeassistant"}], [])
    user = await hass.auth.async_create_user("Isolated panel test")
    await Store(hass, 4, "onboarding", private=True).async_save(
        {"done": ["user", "core_config", "analytics", "integration"]}
    )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    refresh = await hass.auth.async_create_refresh_token(user, client_id=f"{url}/")
    access = hass.auth.async_create_access_token(refresh)
    config = {"http": {"server_host": "127.0.0.1", "server_port": port}, "frontend": {}}
    Path(directory, "configuration.yaml").write_text("{}\n")
    assert await async_setup_component(hass, "frontend", config)
    assert await async_setup_component(hass, "panel_custom", config)
    for component in ("brands", "persistent_notification", "labs"):
        assert await async_setup_component(hass, component, config)
    async_initialize_recorder(hass)
    assert await async_setup_component(hass, "recorder", {"recorder": {}})
    entry = ConfigEntry(
        version=1, minor_version=1, domain="xsense", title="Panel test account",
        data={"email": "panel-test@example.invalid"}, options={"backup_panel_enabled": True},
        source="ignore", unique_id="panel-test", discovery_keys={}, subentries_data=[],
    )
    await hass.config_entries.async_add(entry)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("xsense", "panel-test-device")},
    )
    battery = er.async_get(hass).async_get_or_create(
        "sensor", "xsense", "panel-test-battery", config_entry=entry,
        device_id=device.id, suggested_object_id="panel_test_battery",
    )
    er.async_get(hass).async_update_entity(battery.entity_id, name="Saved panel battery")
    await migration_http.async_register_migration(hass)
    await hass.async_start()
    print(json.dumps({"url": url, "access_token": access, "refresh_token": refresh.token}), flush=True)
    try:
        await asyncio.to_thread(sys.stdin.readline)
    finally:
        await hass.async_stop(force=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
