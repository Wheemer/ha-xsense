"""Exercise the real Core options HTTP view and integration flow loader."""

import asyncio
import json
import tempfile
from types import MappingProxyType, SimpleNamespace

from homeassistant.components.config.config_entries import OptionManagerFlowIndexView
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration, async_setup


class Request(dict):
    """Minimal request for Core's HTTP implementation after authentication."""


async def main():
    with tempfile.TemporaryDirectory() as directory:
        hass = HomeAssistant(directory)
        async_setup(hass)
        hass.config_entries = ConfigEntries(hass, {})
        await hass.config_entries.async_initialize()
        entry = ConfigEntry(
            version=1, minor_version=1, domain="xsense", title="Migrated account",
            data={"email": "fixture@example.com"}, options={}, source="ignore",
            unique_id="fixture", discovery_keys=MappingProxyType({}), subentries_data=[],
        )
        await hass.config_entries.async_add(entry)
        hass.data["xsense"] = {entry.entry_id: SimpleNamespace(data={
            "stations": {"base": SimpleNamespace(type="SBS50"), "camera": SimpleNamespace(type="SSC0A")},
            "devices": {},
        })}
        # Model an already-loaded integration, as in the report, using Core's
        # public platform loader rather than a substituted options manager.
        integration = await async_get_integration(hass, "xsense")
        await integration.async_get_platform("config_flow")
        view = OptionManagerFlowIndexView(hass.config_entries.options)
        # Bypass only the authentication wrapper; exercise the real HTTP view's
        # flow-manager call, handler loading and JSON serialization unchanged.
        request = Request(hass_user=SimpleNamespace(is_admin=True))
        response = await view._post_impl(request, {"handler": entry.entry_id})
        assert response.status == 200, response.text
        menu = json.loads(response.text)
        assert menu["type"] == "menu", menu
        assert menu["menu_options"] == ["recordings", "backup", "homes", "local_mqtt"], menu
        backup = await hass.config_entries.options.async_configure(
            menu["flow_id"], {"next_step_id": "backup"},
        )
        assert backup["type"] == "form" and backup["step_id"] == "backup", backup
        payload = {"menu": menu, "backup": view._prepare_result_json(backup)}
        print("CORE_OPTIONS_JSON=" + json.dumps(payload))
        print("Real Core HTTP options view: Recordings, Backup and Local MQTT present; Backup opens")
        await hass.async_stop(force=True)


if __name__ == "__main__":
    asyncio.run(main())
