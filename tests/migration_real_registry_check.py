"""Isolated real Core registry export/remove/recreate/restore regression."""

import asyncio
import json
import tempfile
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

from homeassistant.components.config.device_registry import websocket_update_device
from homeassistant.components.config.entity_registry import websocket_update_entity
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.core_config import DATA_CUSTOMIZE
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import category_registry as cr
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import label_registry as lr
from homeassistant.helpers.entity_values import EntityValues
from homeassistant.loader import async_setup as async_setup_loader

from custom_components.xsense.migration import build_plan, remap_references
from custom_components.xsense.migration_http import (
    MigrationView,
    export_snapshot,
    snapshot,
)


class Request(dict):
    content_length = 100
    query = {}

    def __init__(self, body, *, admin=True):
        super().__init__(hass_user=SimpleNamespace(is_admin=admin))
        self.body = body

    async def json(self):
        return self.body


class Connection:
    user = SimpleNamespace(is_admin=True)

    def send_message(self, message):
        assert message["success"], message

    def send_error(self, *error):
        raise AssertionError(error)

    def send_result(self, message_id, result):
        assert message_id == 1 and isinstance(result, dict)


def entry(identity):
    return ConfigEntry(version=1, minor_version=1, domain="xsense", title="Account",
                       data={"email": "private@example.com", "password": "secret"},
                       options={"recording_media_sync_hours": 48}, source="ignore",
                       unique_id=identity, discovery_keys=MappingProxyType({}), subentries_data=[])


async def main():
    with tempfile.TemporaryDirectory() as directory:
        hass = HomeAssistant(directory)
        async_setup_loader(hass)
        hass.config_entries = ConfigEntries(hass, {})
        await hass.config_entries.async_initialize()
        dr.async_setup(hass)
        await dr.async_load(hass)
        await er.async_load(hass)
        await ar.async_load(hass)
        await lr.async_load(hass)
        await cr.async_load(hass)
        devices = dr.async_get(hass)
        entities = er.async_get(hass)
        area = ar.async_get(hass).async_create("Hall")
        label = lr.async_get(hass).async_create("Safety")
        category = cr.async_get(hass).async_create(scope="sensor", name="Safety")
        original = entry("before")
        await hass.config_entries.async_add(original)
        device = devices.async_get_or_create(config_entry_id=original.entry_id, identifiers={("xsense", "SBS50:123")})
        devices.async_update_device(device.id, name_by_user="Hall detector", area_id=area.id, labels={label.label_id})
        entity = entities.async_get_or_create("sensor", "xsense", "123_battery", config_entry=original, device_id=device.id)
        entity = entities.async_update_entity(entity.entity_id, new_entity_id="sensor.my_hall_battery", name="Custom Battery", icon="mdi:battery", aliases=["Hall battery", er.COMPUTED_NAME], area_id=area.id, labels={label.label_id}, disabled_by=er.RegistryEntryDisabler.USER, hidden_by=er.RegistryEntryHider.USER)
        entities.async_update_entity_options(entity.entity_id, "sensor", {"display_precision": 2})
        entities.async_update_entity(entity.entity_id, categories={"sensor": category.category_id})
        entities.async_get_or_create("sensor", "xsense", "123_signal", config_entry=original, device_id=device.id)
        devices.async_update_device(device.id, disabled_by=dr.DeviceEntryDisabler.USER)
        hass.data[DATA_CUSTOMIZE] = EntityValues(exact={entity.entity_id: {"friendly_name": "YAML Battery", "custom_note": "keep me"}})
        exported = await snapshot(hass, original)
        encoded = json.dumps(exported)
        assert "secret" not in encoded and "private@example.com" not in encoded
        assert exported["entities"][0]["aliases"] == ["Hall battery", None]
        automation = {"triggers": [{"device_id": device.id, "entity_id": entity.id}],
                      "actions": [{"target": {"entity_id": entity.entity_id}}]}
        Path(directory, "configuration.yaml").write_text(
            "automation: !include automations.yaml\nhomeassistant:\n  packages: !include packages.yaml\n")
        Path(directory, "automations.yaml").write_text(json.dumps([
            {"id": "saved-disabled", **automation},
            {"id": "unrelated", "actions": [{"entity_id": "light.other"}]}]))
        Path(directory, "packages.yaml").write_text(json.dumps({"example": {
            "automation": [{"id": "package", "actions": [{"entity_id": "light.other"}]}]}}))
        hass.states.async_set("automation.stale", "unavailable", {"id": "missing"})
        complete = await export_snapshot(hass, original)
        assert [item["id"] for item in complete["automations"]] == ["saved-disabled"]
        assert complete["automations"][0]["config"] == {"id": "saved-disabled", **automation}
        # Exercise real removal from the two registries, not fabricated IDs.
        entities.async_clear_config_entry(original.entry_id)
        devices.async_clear_config_entry(original.entry_id)
        replacement = entry("after")
        await hass.config_entries.async_add(replacement)
        new_device = devices.async_get_or_create(config_entry_id=replacement.entry_id, identifiers={("xsense", "SBS50:123")})
        devices.async_update_device(new_device.id, disabled_by=None)
        entities.async_get_or_create("sensor", "xsense", "123_signal", config_entry=replacement, device_id=new_device.id)
        recreated = entities.async_get_or_create("sensor", "xsense", "123_battery", config_entry=replacement, device_id=new_device.id)
        entities.async_update_entity(recreated.entity_id, new_entity_id="sensor.recreated_battery", name=None, icon=None, disabled_by=None, hidden_by=None, area_id=None, labels=set(), aliases=[])
        entities.async_update_entity("sensor.recreated_battery", categories={"script": "newer-category"})
        entities.async_update_entity_options("sensor.recreated_battery", "conversation", {"should_expose": True})
        # Core may recover tombstoned IDs; the plan must handle both recovery
        # and fresh IDs (covered separately by the planner tests).
        current = await snapshot(hass, replacement)
        plan = build_plan(exported, current, set(entities.entities))
        view = MigrationView(hass)
        body = {"action": "preview", "entry_id": replacement.entry_id, "source": exported}
        response = await view.post(Request(body))
        assert response.status == 200, response.text
        assert json.loads(response.text)["operations"] == plan["operations"]
        try:
            await view.post(Request(body, admin=False))
        except Unauthorized:
            pass
        else:
            raise AssertionError("Non-admin import was permitted")
        for operation in plan["operations"]:
            command = dict(operation["apply"])
            handler = (websocket_update_device if command["type"] == "config/device_registry/update"
                       else websocket_update_entity)
            # Exercise the actual wire schema and handler, including merge semantics.
            handler(hass, Connection(), handler._ws_schema({**command, "id": 1}))
        restored = entities.async_get("sensor.my_hall_battery")
        assert restored.name == "Custom Battery" and restored.icon == "mdi:battery"
        assert restored.options["sensor"]["display_precision"] == 2
        assert "conversation" not in restored.options
        assert restored.categories == {"sensor": category.category_id}
        assert restored.area_id == area.id and restored.labels == {label.label_id}
        assert restored.disabled_by == er.RegistryEntryDisabler.USER
        assert restored.hidden_by == er.RegistryEntryHider.USER
        assert devices.async_get(new_device.id).name_by_user == "Hall detector"
        assert devices.async_get(new_device.id).disabled_by == dr.DeviceEntryDisabler.USER
        mapped = remap_references(automation, plan["replacements"])
        assert mapped["triggers"][0] == {"device_id": new_device.id, "entity_id": restored.id}
        assert mapped["actions"] == automation["actions"]
        assert hass.data[DATA_CUSTOMIZE].get(restored.entity_id)["custom_note"] == "keep me"
        body["action"] = "settings"
        response = await view.post(Request(body))
        assert response.status == 200, response.text
        assert replacement.options["recording_media_sync_hours"] == 48
        await hass.async_stop(force=True)
        print("Real Core registries: IDs, names, aliases, entity options, YAML customizations, account settings and automation references restored")


if __name__ == "__main__":
    asyncio.run(main())
