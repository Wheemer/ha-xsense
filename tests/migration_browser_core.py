"""Isolated real Core backend for the same-browser migration regression."""

import asyncio
import json
import os
import sys
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from homeassistant.components.config.automation import EditAutomationConfigView
from homeassistant.components.config.config_entries import OptionManagerFlowIndexView
from homeassistant.components.config.device_registry import websocket_update_device
from homeassistant.components.config.entity_registry import websocket_update_entity
from homeassistant.components.http import KEY_HASS
from homeassistant.components import frontend
from homeassistant.config import AUTOMATION_CONFIG_PATH
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, category_registry as cr
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers import label_registry as lr
from homeassistant.helpers.translation import async_get_translations
from homeassistant.loader import async_get_integration, async_setup
from homeassistant.util.yaml import load_yaml

from custom_components.xsense import migration_http


class Request(dict):
    content_length = 100

    def __init__(self, hass, body=None, query=None):
        super().__init__(hass_user=SimpleNamespace(is_admin=True))
        self.body = body
        self.query = query or {}
        self.app = {KEY_HASS: hass}

    async def json(self):
        return self.body


class Connection:
    user = SimpleNamespace(is_admin=True)

    def send_message(self, message):
        if not message["success"]:
            raise ValueError(message)

    def send_error(self, *error):
        raise ValueError(error)

    def send_result(self, identifier, result):
        pass


def entry(identity):
    return ConfigEntry(
        version=1, minor_version=1, domain="xsense", title="X-Sense account",
        data={"email": "fixture@example.com"}, options={}, source="ignore",
        unique_id=identity, discovery_keys=MappingProxyType({}), subentries_data=[],
    )


async def main(directory, phase):
    hass = HomeAssistant(directory)
    async_setup(hass)
    hass.config_entries = ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    dr.async_setup(hass)
    for module in (dr, er, ar, lr, cr):
        await module.async_load(hass)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    if phase in {"upstream", "destination"}:
        account = entry(phase)
        await hass.config_entries.async_add(account)
        base = devices.async_get_or_create(config_entry_id=account.entry_id, identifiers={("xsense", "base-id")})
        child = devices.async_get_or_create(config_entry_id=account.entry_id, identifiers={("xsense", "child-id")}, via_device_id=base.id)
        battery = entities.async_get_or_create("sensor", "xsense", "child_battery", config_entry=account, device_id=child.id)
        if phase == "upstream":
            area = ar.async_get(hass).async_create("Office")
            devices.async_update_device(base.id, name_by_user="My base", area_id=area.id)
            devices.async_update_device(child.id, name_by_user="My detector", area_id=area.id)
            battery = entities.async_update_entity(battery.entity_id, new_entity_id="sensor.custom_battery", name="Custom battery", icon="mdi:battery-heart", aliases=["Office battery"], area_id=area.id)
            entities.async_update_entity_options(battery.entity_id, "sensor", {"display_precision": 1})
            alarm_identity = "retired-BASE_alarm" if os.environ.get("XSENSE_TEST_OBSOLETE_PANEL") == "1" else "BASE_alarm"
            alarm = entities.async_get_or_create("alarm_control_panel", "xsense", alarm_identity, config_entry=account, device_id=base.id, suggested_object_id="basisstation_alarm")
            entities.async_update_entity(alarm.entity_id, name="Custom alarm", icon="mdi:shield-home")
            hass.config_entries.async_update_entry(account, title="Custom account", options={"recording_media_sync_hours": 48, "backup_panel_enabled": True})
            Path(directory, "configuration.yaml").write_text("automation: !include automations.yaml\n")
            automation = {"id": "alarm-log", "triggers": [{"device_id": child.id, "entity_id": battery.id}, {"entity_id": alarm.id}], "actions": [{"target": {"entity_id": [battery.entity_id, alarm.entity_id]}}]}
            Path(directory, AUTOMATION_CONFIG_PATH).write_text(json.dumps([automation]))
        else:
            battery = entities.async_update_entity(battery.entity_id, new_entity_id="sensor.default_battery", name=None, icon=None, aliases=[], area_id=None)
            entities.async_update_entity_options(battery.entity_id, "sensor", {"display_precision": 0})
            devices.async_update_device(base.id, name_by_user=None, area_id=None)
            devices.async_update_device(child.id, name_by_user=None, area_id=None)
    else:
        account = next(item for item in hass.config_entries.async_entries("xsense") if item.unique_id == "destination")
    station = SimpleNamespace(type="SBS50", sn="BASE", entity_id="base-id", devices={"child": SimpleNamespace(type="XP0A-MR")})
    hass.data["xsense"] = {account.entry_id: SimpleNamespace(data={"stations": {
        "base-id": station, "camera": SimpleNamespace(type="SSC0A"),
    }})}
    integration = await async_get_integration(hass, "xsense")
    await integration.async_get_platform("config_flow")
    migration_http.EXPORT_ONLY = phase == "upstream"
    migration = migration_http.MigrationView(hass)
    options = OptionManagerFlowIndexView(hass.config_entries.options)
    automations = EditAutomationConfigView("automation", "config", AUTOMATION_CONFIG_PATH, str, data_schema=lambda value: value)

    async def handle(command):
        operation = command.get("operation", "api")
        if operation == "panel":
            await migration_http.async_refresh_backup_panel(hass)
            panel = hass.data[frontend.DATA_PANELS]["xsense-backup"]
            return {**panel.config["_panel_custom"], "sidebar_title": panel.sidebar_title}
        if operation == "uninstall":
            entities.async_clear_config_entry(account.entry_id)
            devices.async_clear_config_entry(account.entry_id)
            await hass.config_entries.async_remove(account.entry_id)
            return True
        if operation == "verify":
            battery = entities.async_get("sensor.custom_battery")
            alarm = entities.async_get("alarm_control_panel.basisstation_alarm")
            assert battery and alarm
            assert battery.name == "Custom battery" and battery.icon == "mdi:battery-heart"
            assert set(battery.aliases) == {"Office battery"}
            assert battery.options["sensor"]["display_precision"] == 1
            assert ar.async_get(hass).async_get_area(battery.area_id).name == "Office"
            assert alarm.name == "Custom alarm" and alarm.icon == "mdi:shield-home"
            assert devices.async_get(battery.device_id).name_by_user == "My detector"
            assert devices.async_get(alarm.device_id).name_by_user == "My base"
            saved = await hass.async_add_executor_job(load_yaml, hass.config.path(AUTOMATION_CONFIG_PATH))
            assert saved[0]["triggers"] == [{"device_id": battery.device_id, "entity_id": battery.id}, {"entity_id": alarm.id}]
            assert saved[0]["actions"][0]["target"]["entity_id"] == [battery.entity_id, alarm.entity_id]
            assert account.options["recording_media_sync_hours"] == 48
            assert account.title == "Custom account"
            return {"verified": True, "battery_id": battery.id, "alarm_id": alarm.id}
        if operation == "ws":
            message = command["message"]
            if message["type"] == "frontend/get_translations":
                resources = await async_get_translations(hass, message["language"], message["category"], message.get("integration"))
                if phase == "upstream":
                    resources = {key: value for key, value in resources.items() if ".backup" not in key}
                return {"resources": resources}
            handler = websocket_update_device if message["type"] == "config/device_registry/update" else websocket_update_entity
            handler(hass, Connection(), handler._ws_schema({**message, "id": 1}))
            return {}
        url = urlsplit(command["path"])
        path = url.path
        body = command.get("body")
        request = Request(hass, body, {key: values[0] for key, values in parse_qs(url.query).items()})
        if path == "xsense/migration":
            response = await (migration.get(request) if command["method"] == "GET" else migration.post(request))
        elif path.startswith("config/automation/config/"):
            identifier = path.rsplit("/", 1)[1]
            response = await (automations.get(request, identifier) if command["method"] == "GET" else automations.post(request, identifier))
        elif path == "config/config_entries/options/flow":
            response = await options._post_impl(request, body)
        elif path.startswith("config/config_entries/options/flow/"):
            result = await hass.config_entries.options.async_configure(path.rsplit("/", 1)[1], body)
            return options._prepare_result_json(result)
        else:
            raise ValueError(path)
        value = json.loads(response.text)
        if response.status >= 400:
            raise ValueError(value)
        return value

    print(json.dumps({"entry_id": account.entry_id}), flush=True)
    try:
        while line := await asyncio.to_thread(sys.stdin.readline):
            command = json.loads(line)
            if command.get("operation") == "stop":
                break
            try:
                print(json.dumps({"result": await handle(command)}), flush=True)
            except Exception as error:
                print(json.dumps({"error": str(error)}), flush=True)
    finally:
        await hass.async_stop(force=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2]))
