"""Real registry LED migration, late provider recovery and restart regression."""

import asyncio
import json
import logging
import tempfile
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from homeassistant.components.config.automation import EditAutomationConfigView
from homeassistant.components.config.device_registry import websocket_update_device
from homeassistant.components.config.entity_registry import websocket_update_entity
from homeassistant.components.http import KEY_HASS
from homeassistant.config import AUTOMATION_CONFIG_PATH
from homeassistant.config_entries import ConfigEntries
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.entity_platform import EntityPlatform
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.loader import async_setup as async_setup_loader
from homeassistant.util.yaml import load_yaml

from migration_real_registry_check import Connection, Request, entry
from custom_components.xsense import _remove_obsolete_sensor_entities
from custom_components.xsense.migration_http import MigrationView, export_snapshot
from custom_components.xsense.python_xsense.station import Station
from custom_components.xsense.python_xsense.async_xsense import AsyncXSense
from custom_components.xsense.repairs import UNPROVIDED_REPAIR_PREFIX, async_track_unprovided_entities
from custom_components.xsense.switch import SWITCHES, XSenseSwitchEntity
from custom_components.xsense.sensor import SENSORS, XSenseSensorEntity


async def load(directory):
    hass = HomeAssistant(directory)
    async_setup_loader(hass)
    hass.config_entries = ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    dr.async_setup(hass)
    await dr.async_load(hass)
    await er.async_load(hass)
    await ir.async_load(hass)
    return hass


async def main():
    with tempfile.TemporaryDirectory() as directory:
        hass = await load(directory)
        original = entry("before")
        await hass.config_entries.async_add(original)
        registry = er.async_get(hass)
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id=original.entry_id, identifiers={("xsense", "station-route")},
        )
        old = registry.async_get_or_create("switch", "xsense", "station-route-led-light",
                                         config_entry=original, device_id=device.id)
        old = registry.async_update_entity(old.entity_id, new_entity_id="switch.saved_led",
                                           name="My LED", icon="mdi:lightbulb", aliases=["Hall LED"])
        registry.async_update_entity_options(old.entity_id, "conversation", {"should_expose": False})
        old_ssid = registry.async_get_or_create("sensor", "xsense", "station-route-wifi-ssid",
                                              config_entry=original, device_id=device.id)
        station = Station(SimpleNamespace(house_id="house"), stationId="station-route",
                          stationSn="serial", stationName="Smoke", category="XS0E-iR", onLine=1)
        data = {"stations": {station.entity_id: station}, "devices": {}}
        _remove_obsolete_sensor_entities(hass, data, original)
        assert registry.async_get(old.entity_id) is not None, "Missing ledLight must not delete saved LED"
        automation = {"id": "saved", "triggers": [{"entity_id": old.id}],
                      "actions": [{"target": {"entity_id": old.entity_id}}]}
        Path(directory, "configuration.yaml").write_text("automation: !include automations.yaml\n")
        Path(directory, "automations.yaml").write_text(json.dumps([automation]))
        source = await export_snapshot(hass, original)
        assert any(item["unique_id"] == old.unique_id for item in source["entities"])
        registry.async_clear_config_entry(original.entry_id)
        dr.async_get(hass).async_clear_config_entry(original.entry_id)
        replacement = entry("after")
        await hass.config_entries.async_add(replacement)
        dr.async_get(hass).async_get_or_create(config_entry_id=replacement.entry_id,
                                             identifiers={("xsense", "station-route")})
        hass.data["xsense"] = {replacement.entry_id: SimpleNamespace(data=data)}
        view = MigrationView(hass)
        body = {"entry_id": replacement.entry_id, "source": source, "action": "preview"}
        response = await view.post(Request(body))
        assert response.status == 200, response.text
        assert set(json.loads(response.text)["unprovided_entities"]) == {old.entity_id, old_ssid.entity_id}
        response = await view.post(Request({**body, "action": "restore_plan", "preserve_unprovided": [old.entity_id, old_ssid.entity_id]}))
        assert response.status == 200, response.text
        plan = json.loads(response.text)
        for operation in plan["operations"]:
            command = operation["apply"]
            handler = websocket_update_device if command["type"] == "config/device_registry/update" else websocket_update_entity
            handler(hass, Connection(), handler._ws_schema({**command, "id": 1}))
        automation_view = EditAutomationConfigView("automation", "config", AUTOMATION_CONFIG_PATH, str,
                                                  data_schema=lambda value: value)
        for item in plan["automations"]:
            request = Request(item["after"])
            request.app = {KEY_HASS: hass}
            assert (await automation_view.post(request, item["id"])).status == 200
        saved = registry.async_get(old.entity_id)
        issue_id = f"{UNPROVIDED_REPAIR_PREFIX}{replacement.entry_id}"
        assert ir.async_get(hass).async_get_issue("xsense", issue_id) is not None
        # Restored states and ordinary state changes are not proof of a provider.
        hass.states.async_set(saved.entity_id, "unavailable", {"restored": True})
        await hass.async_block_till_done()
        assert ir.async_get(hass).async_get_issue("xsense", issue_id) is not None
        _remove_obsolete_sensor_entities(hass, data, replacement)
        assert registry.async_get(saved.entity_id).id == saved.id
        await hass.async_stop(force=True)

        hass = await load(directory)
        replacement = hass.config_entries.async_get_entry(replacement.entry_id)
        registry = er.async_get(hass)
        async_track_unprovided_entities(hass, replacement)
        assert ir.async_get(hass).async_get_issue("xsense", issue_id) is not None
        station.set_data({"alarmStatus": True})
        api = AsyncXSense()
        reported_info = {"ledLight": "1"}
        async def get_thing(target, page):
            assert target is station
            assert target.shadow_name == "XS0E-iRserial"
            assert page == "2nd_info_serial"
            api._lastres = SimpleNamespace(status=200)
            return {"state": {"reported": reported_info}}
        api.get_thing = get_thing
        await api.get_station_state(station)
        assert station.data["alarmStatus"] is True
        assert station.online is True
        coordinator = DataUpdateCoordinator(hass, logging.getLogger(__name__), name="Test", config_entry=replacement)
        coordinator.data = data
        coordinator.last_update_success = True
        coordinator.xsense = None
        coordinator.entry = replacement
        hass.data.setdefault("xsense", {})[replacement.entry_id] = coordinator
        platform = EntityPlatform(hass=hass, logger=logging.getLogger(__name__), domain="switch",
                                  platform_name="xsense", platform=None, scan_interval=timedelta(seconds=30),
                                  entity_namespace=None)
        platform.config_entry = replacement
        description = next(item for item in SWITCHES if item.key == "led_light")
        live = XSenseSwitchEntity(coordinator, station, description)
        await platform.async_add_entities([live])
        await hass.async_block_till_done()
        assert live.entity_id == saved.entity_id
        repair = ir.async_get(hass).async_get_issue("xsense", issue_id)
        assert repair is not None
        assert saved.entity_id not in repair.translation_placeholders["entities"]
        assert old_ssid.entity_id in repair.translation_placeholders["entities"]
        current = registry.async_get(saved.entity_id)
        assert current.id == saved.id
        assert current.name == "My LED" and current.icon == "mdi:lightbulb"
        assert set(current.aliases) == {"Hall LED"}
        assert current.options["conversation"]["should_expose"] is False
        assert hass.states.get(saved.entity_id).state == "on"
        restored_automation = load_yaml(str(Path(directory, "automations.yaml")))[0]
        assert restored_automation["triggers"] == [{"entity_id": current.id}]
        assert restored_automation["actions"] == automation["actions"]
        station.set_data({"onLine": 0})
        reported_info = {"ssid": "synthetic-network"}
        await api.get_station_state(station)
        assert station.online is False
        assert station.data["alarmStatus"] is True
        assert station.data["ledLight"] == "1"
        coordinator.last_update_success = False
        sensor_platform = EntityPlatform(hass=hass, logger=logging.getLogger(__name__), domain="sensor",
                                         platform_name="xsense", platform=None, scan_interval=timedelta(seconds=30),
                                         entity_namespace=None)
        sensor_platform.config_entry = replacement
        live_ssid = XSenseSensorEntity(coordinator, station, next(item for item in SENSORS if item.key == "wifi_ssid"))
        await sensor_platform.async_add_entities([live_ssid])
        await hass.async_block_till_done()
        assert hass.states.get(old_ssid.entity_id).state == "unavailable"
        assert ir.async_get(hass).async_get_issue("xsense", issue_id) is None
        await sensor_platform.async_reset()
        await platform.async_reset()
        await hass.async_stop(force=True)
        hass = await load(directory)
        assert ir.async_get(hass).async_get_issue("xsense", issue_id) is None
        assert er.async_get(hass).async_get(saved.entity_id).name == "My LED"
        await hass.async_stop(force=True)
        print("LED export/import, cached-state safety, real provider recovery, customizations and automation references survive restart")


if __name__ == "__main__":
    asyncio.run(main())
