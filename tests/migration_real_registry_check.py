"""Isolated real Core registry export/remove/recreate/restore regression."""

import asyncio
import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

from homeassistant.components.config.device_registry import websocket_update_device
from homeassistant.components.config.automation import EditAutomationConfigView
from homeassistant.components.config.entity_registry import websocket_update_entity
from homeassistant.components.http import KEY_HASS
from homeassistant.config import AUTOMATION_CONFIG_PATH, async_hass_config_yaml
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.core_config import DATA_CUSTOMIZE
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import category_registry as cr
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import label_registry as lr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.entity_values import EntityValues
from homeassistant.loader import async_setup as async_setup_loader

from custom_components.xsense.migration import MigrationError, build_plan, remap_references
from custom_components.xsense.sensor import _ALL_SENSORS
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
        await ir.async_load(hass)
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
        hass.config_entries.async_update_entry(original, title="Custom Account", pref_disable_polling=True)
        device = devices.async_get_or_create(config_entry_id=original.entry_id, identifiers={("xsense", "SBS50:123")})
        devices.async_update_device(device.id, name_by_user="Hall detector", area_id=area.id, labels={label.label_id})
        entity = entities.async_get_or_create("sensor", "xsense", "123_battery", config_entry=original, device_id=device.id)
        entity = entities.async_update_entity(entity.entity_id, new_entity_id="sensor.my_hall_battery", name="Custom Battery", icon="mdi:battery", aliases=["Hall battery", er.COMPUTED_NAME], area_id=area.id, labels={label.label_id}, disabled_by=er.RegistryEntryDisabler.USER, hidden_by=er.RegistryEntryHider.USER)
        entities.async_update_entity_options(entity.entity_id, "sensor", {"display_precision": 2})
        entities.async_update_entity(entity.entity_id, categories={"sensor": category.category_id})
        entities.async_get_or_create("sensor", "xsense", "123_signal", config_entry=original, device_id=device.id)
        # Original upstream registered a panel on every SBS50, including stations
        # containing only smoke/CO detectors. The exporter includes that registry entry.
        obsolete_panel = os.environ.get("XSENSE_TEST_OBSOLETE_PANEL") == "1"
        alarm_unique_id = "retired-123_alarm" if obsolete_panel else "123_alarm"
        old_alarm = entities.async_get_or_create(
            "alarm_control_panel", "xsense", alarm_unique_id, config_entry=original,
            device_id=device.id, suggested_object_id="basisstation_alarm",
        )
        old_alarm = entities.async_update_entity(
            old_alarm.entity_id, name="Saved base alarm", icon="mdi:shield-home",
            aliases=["Base alarm"], area_id=area.id, labels={label.label_id},
        )
        entities.async_update_entity_options(old_alarm.entity_id, "conversation", {"should_expose": False})
        location = entities.async_get_or_create(
            "sensor", "xsense", "123_location", config_entry=original,
            device_id=device.id, suggested_object_id="base_station_location",
        )
        location = entities.async_update_entity(
            location.entity_id, name="Saved location", icon="mdi:map-marker",
            aliases=["Base location"], area_id=area.id, labels={label.label_id},
            disabled_by=er.RegistryEntryDisabler.USER, hidden_by=er.RegistryEntryHider.USER,
            categories={"sensor": category.category_id},
        )
        entities.async_update_entity_options(location.entity_id, "conversation", {"should_expose": False})
        devices.async_update_device(device.id, disabled_by=dr.DeviceEntryDisabler.USER)
        hass.data[DATA_CUSTOMIZE] = EntityValues(exact={entity.entity_id: {"friendly_name": "YAML Battery", "custom_note": "keep me"}})
        exported = await snapshot(hass, original)
        encoded = json.dumps(exported)
        assert "secret" not in encoded and "private@example.com" not in encoded
        assert exported["entities"][0]["aliases"] == ["Hall battery", None]
        automation = {"triggers": [{"device_id": device.id, "entity_id": entity.id},
                                   {"entity_id": old_alarm.id}, {"entity_id": location.id}],
                      "actions": [{"target": {"entity_id": [entity.entity_id, old_alarm.entity_id, location.entity_id]}}]}
        Path(directory, "configuration.yaml").write_text(
            "automation: !include automations.yaml\nautomation manual: !include included_automations.yaml\nhomeassistant:\n  packages: !include packages.yaml\n"
            "  customize:\n    sensor.my_hall_battery:\n      friendly_name: YAML Battery\n      custom_note: keep me\n")
        Path(directory, "automations.yaml").write_text(json.dumps([
            {"id": "saved-disabled", **automation},
            {"id": "unrelated", "actions": [{"entity_id": "light.other"}]}]))
        package_config = {"example": {"automation": [
            {"alias": "Hall YAML", "actions": [{"entity_id": entity.entity_id}]},
            {"id": "package", "actions": [{"entity_id": "light.other"}]},
        ]}}
        package_path = Path(directory, "packages.yaml")
        package_path.write_text(json.dumps(package_config))
        package_bytes = package_path.read_bytes()
        include_root = Path(directory, "included_automations.yaml")
        include_root.write_text("!include_dir_merge_list automation_parts\n")
        include_dir = Path(directory, "automation_parts")
        include_dir.mkdir()
        include_child = include_dir / "hall.yaml"
        include_child.write_text(json.dumps([
            {"alias": "Hall included", "actions": [{"entity_id": entity.entity_id}]}
        ]))
        include_bytes = {path: path.read_bytes() for path in (include_root, include_child)}
        hass.states.async_set("automation.stale", "unavailable", {"id": "missing"})
        complete = await export_snapshot(hass, original)
        assert [item["id"] for item in complete["automations"]] == ["saved-disabled"]
        assert complete["automations"][0]["config"] == {"id": "saved-disabled", **automation}
        assert complete["version"] == 2
        assert {item["alias"] for item in complete["yaml_automations"]} == {"Hall YAML", "Hall included"}
        exported = complete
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
        try:
            build_plan(exported, current, set(entities.entities))
        except MigrationError as error:
            message = str(error)
            assert message.startswith("Entity not discovered yet:") and (
                old_alarm.entity_id in message or location.entity_id in message
            )
        else:
            raise AssertionError("The old importer failure was not reproduced")
        if os.environ.get("XSENSE_TEST_LEGACY_ACCOUNT") == "1":
            from hashlib import sha256
            exported.update(version=1, instance="original-instance",
                            account=sha256(b"original-instance:private@example.com").hexdigest())
            exported.pop("legacy_account", None)
        elif os.environ.get("XSENSE_TEST_LEGACY_ACCOUNT") == "2":
            # Released Jarnsen v1.6.9/v1.6.10 use email-only IDs in format 1.
            exported["version"] = 1
            assert exported["instance"] == current["instance"]
            assert exported["account"] == current["account"]
        elif os.environ.get("XSENSE_TEST_LEGACY_ACCOUNT") == "3":
            exported.update(account="old-export-identifier", legacy_account="old-legacy-identifier")
        elif os.environ.get("XSENSE_TEST_LEGACY_ACCOUNT") == "4":
            exported.pop("account", None)
            exported.pop("legacy_account", None)
        station = SimpleNamespace(
            type="SBS50", sn="123", entity_id="SBS50:123", data={},
            devices={"combo": SimpleNamespace(type="XP0A-MR")},
        )
        from custom_components.xsense.entity import _serial_identity
        saved_station_id = station.entity_id
        if os.environ.get("XSENSE_TEST_ROUTE_CHANGE") == "1":
            station.entity_id = "new-cloud-route"
        hass.data["xsense"] = {replacement.entry_id: SimpleNamespace(
            data={"stations": {station.entity_id: station}},
            _xsense_stable_device_ids={_serial_identity(station): saved_station_id},
        )}
        view = MigrationView(hass)
        body = {"action": "preview", "entry_id": replacement.entry_id, "source": exported}
        # A new internal-ID reference added after export must be checked live.
        unsafe_package = deepcopy(package_config)
        unsafe_package["example"]["automation"].append(
            {"alias": "Unsafe package", "actions": [{"device_id": "old-internal-id"}]}
        )
        unsafe_source = deepcopy(exported)
        unsafe_source["devices"][0]["id"] = "old-internal-id"
        for record in unsafe_source["entities"]:
            if record.get("device_id") == exported["devices"][0]["id"]:
                record["device_id"] = "old-internal-id"
        package_path.write_text(json.dumps(unsafe_package))
        registry_before = dict(entities.entities)
        response = await view.post(Request({**body, "source": unsafe_source}))
        assert response.status == 400 and "Unsafe package" in response.text, response.text
        assert dict(entities.entities) == registry_before
        assert package_path.read_text() == json.dumps(unsafe_package)
        package_path.write_bytes(package_bytes)
        response = await view.post(Request(body))
        assert response.status == 200, response.text
        assert location.entity_id in json.loads(response.text)["unprovided_entities"]
        assert entities.async_get(location.entity_id) is None
        location_description = next(item for item in _ALL_SENSORS if item.key == "location")
        assert location_description.exists_fn(station)
        assert location_description.value_fn(station) is None
        entities.async_get_or_create(
            "sensor", "xsense", "123_location", config_entry=replacement,
            device_id=new_device.id, suggested_object_id="new_base_location",
        )
        response = await view.post(Request(body))
        assert response.status == 200, response.text
        preview = json.loads(response.text)
        assert preview["legacy_alarm_entities"] == ([] if obsolete_panel else [old_alarm.entity_id])
        assert preview["unprovided_entities"] == ([old_alarm.entity_id] if obsolete_panel else [])
        assert entities.async_get_entity_id("alarm_control_panel", "xsense", alarm_unique_id) is None
        invalid = deepcopy(exported)
        invalid["entities"].append({**invalid["entities"][0], "id": "unknown", "unique_id": "unknown",
                                    "entity_id": "sensor.not_discovered"})
        response = await view.post(Request({**body, "action": "restore_plan", "source": invalid}))
        assert response.status == 400
        assert entities.async_get_entity_id("alarm_control_panel", "xsense", alarm_unique_id) is None
        if obsolete_panel:
            response = await view.post(Request({**body, "action": "restore_plan"}))
            assert response.status == 400 and "confirm" in response.text
            assert entities.async_get_entity_id("alarm_control_panel", "xsense", alarm_unique_id) is None
            for approval in (None, {}, [old_alarm.entity_id, old_alarm.entity_id], ["sensor.unknown"]):
                response = await view.post(Request({**body, "action": "restore_plan", "preserve_unprovided": approval}))
                assert response.status == 400
                assert entities.async_get_entity_id("alarm_control_panel", "xsense", alarm_unique_id) is None
            body["preserve_unprovided"] = [old_alarm.entity_id]
        response = await view.post(Request({**body, "action": "settings"}))
        assert response.status == 400
        response = await view.post(Request({**body, "action": "restore_plan"}))
        assert response.status == 200, response.text
        plan = json.loads(response.text)
        assert len(plan["created_entities"]) == 1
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
        restored_alarm = entities.async_get(old_alarm.entity_id)
        assert restored_alarm.unique_id == alarm_unique_id
        assert restored_alarm.device_id == new_device.id
        assert restored_alarm.name == "Saved base alarm"
        assert restored_alarm.icon == "mdi:shield-home"
        assert set(restored_alarm.aliases) == {"Base alarm"}
        assert restored_alarm.area_id == area.id
        assert restored_alarm.labels == {label.label_id}
        assert restored_alarm.options["conversation"]["should_expose"] is False
        assert hass.states.get(old_alarm.entity_id) is None
        from custom_components.xsense.repairs import UNPROVIDED_REPAIR_PREFIX
        repair_id = f"{UNPROVIDED_REPAIR_PREFIX}{replacement.entry_id}"
        repair = ir.async_get(hass).async_get_issue("xsense", repair_id)
        assert repair is not None and repair.is_persistent and not repair.is_fixable
        assert old_alarm.entity_id in repair.translation_placeholders["entities"]
        assert {item["registry_id"] for item in json.loads(repair.data["entities"])} == {restored_alarm.id}
        restored_location = entities.async_get(location.entity_id)
        assert restored_location.unique_id == "123_location"
        assert restored_location.device_id == new_device.id
        assert restored_location.name == "Saved location"
        assert restored_location.icon == "mdi:map-marker"
        assert set(restored_location.aliases) == {"Base location"}
        assert restored_location.labels == {label.label_id}
        assert restored_location.area_id == area.id
        assert restored_location.disabled_by == er.RegistryEntryDisabler.USER
        assert restored_location.hidden_by == er.RegistryEntryHider.USER
        assert restored_location.categories == {"sensor": category.category_id}
        assert restored_location.options["conversation"]["should_expose"] is False
        mapped = remap_references(automation, plan["replacements"])
        assert mapped["triggers"][0] == {"device_id": new_device.id, "entity_id": restored.id}
        assert mapped["triggers"][1] == {"entity_id": restored_alarm.id}
        assert mapped["triggers"][2] == {"entity_id": restored_location.id}
        assert mapped["actions"] == automation["actions"]
        # Use Core's actual atomic YAML writer and authenticated config view.
        # Validation is an identity schema here: this test targets persistence,
        # not unrelated automation device-trigger platform dependencies.
        automation_view = EditAutomationConfigView(
            "automation", "config", AUTOMATION_CONFIG_PATH, str,
            data_schema=lambda value: value,
        )
        assert len(plan["automations"]) == 1
        for item in plan["automations"]:
            request = Request(item["after"])
            request.app = {KEY_HASS: hass}
            before = await automation_view.get(request, item["id"])
            assert json.loads(before.text) == item["before"]
            response = await automation_view.post(request, item["id"])
            assert response.status == 200, response.text
        assert hass.data[DATA_CUSTOMIZE].get(restored.entity_id)["custom_note"] == "keep me"
        body["action"] = "settings"
        response = await view.post(Request(body))
        assert response.status == 200, response.text
        assert replacement.options["recording_media_sync_hours"] == 48
        response = await view.post(Request({**body, "action": "restore_plan"}))
        assert response.status == 200, response.text
        assert json.loads(response.text)["created_entities"] == []
        assert entities.async_get(old_alarm.entity_id).id == restored_alarm.id
        await hass.async_stop(force=True)
        restarted = HomeAssistant(directory)
        async_setup_loader(restarted)
        restarted.config_entries = ConfigEntries(restarted, {})
        await restarted.config_entries.async_initialize()
        dr.async_setup(restarted)
        await dr.async_load(restarted)
        await er.async_load(restarted)
        await ir.async_load(restarted)
        persisted_alarm = er.async_get(restarted).async_get(old_alarm.entity_id)
        assert persisted_alarm.id == restored_alarm.id
        assert persisted_alarm.name == "Saved base alarm"
        assert persisted_alarm.device_id == new_device.id
        assert persisted_alarm.icon == "mdi:shield-home"
        assert set(persisted_alarm.aliases) == {"Base alarm"}
        assert persisted_alarm.labels == {label.label_id}
        assert persisted_alarm.area_id == area.id
        assert persisted_alarm.options["conversation"]["should_expose"] is False
        persisted_battery = er.async_get(restarted).async_get("sensor.my_hall_battery")
        persisted_location = er.async_get(restarted).async_get(location.entity_id)
        assert persisted_location.id == restored_location.id
        assert persisted_location.name == "Saved location"
        assert persisted_location.icon == "mdi:map-marker"
        assert persisted_location.device_id == new_device.id
        assert persisted_location.area_id == area.id
        assert persisted_location.labels == {label.label_id}
        assert set(persisted_location.aliases) == {"Base location"}
        assert persisted_location.disabled_by == er.RegistryEntryDisabler.USER
        assert persisted_location.hidden_by == er.RegistryEntryHider.USER
        assert persisted_location.categories == {"sensor": category.category_id}
        assert persisted_location.options["conversation"]["should_expose"] is False
        assert persisted_battery.id == restored.id
        assert persisted_battery.name == "Custom Battery"
        assert persisted_battery.icon == "mdi:battery"
        assert persisted_battery.options["sensor"]["display_precision"] == 2
        assert persisted_battery.categories == {"sensor": category.category_id}
        assert persisted_battery.disabled_by == er.RegistryEntryDisabler.USER
        assert persisted_battery.hidden_by == er.RegistryEntryHider.USER
        assert set(persisted_battery.aliases) == {"Hall battery", er.COMPUTED_NAME}
        assert dr.async_get(restarted).async_get(new_device.id).name_by_user == "Hall detector"
        persisted_entry = restarted.config_entries.async_get_entry(replacement.entry_id)
        assert persisted_entry.options["recording_media_sync_hours"] == 48
        assert persisted_entry.title == "Custom Account"
        assert persisted_entry.pref_disable_polling is True
        persisted_device = dr.async_get(restarted).async_get(new_device.id)
        assert persisted_device.area_id == area.id
        assert persisted_device.labels == {label.label_id}
        assert persisted_device.disabled_by == dr.DeviceEntryDisabler.USER
        request = Request({})
        request.app = {KEY_HASS: restarted}
        response = await automation_view.get(request, "saved-disabled")
        assert json.loads(response.text) == {"id": "saved-disabled", **mapped}
        config = await async_hass_config_yaml(restarted)
        assert package_path.read_bytes() == package_bytes
        assert all(path.read_bytes() == content for path, content in include_bytes.items())
        assert any(item.get("alias") == "Hall YAML" for item in config["automation"])
        assert config["homeassistant"]["customize"]["sensor.my_hall_battery"]["custom_note"] == "keep me"
        from custom_components.xsense.repairs import async_track_unprovided_entities
        async_track_unprovided_entities(restarted, persisted_entry)
        repair = ir.async_get(restarted).async_get_issue("xsense", repair_id)
        assert repair is not None and old_alarm.entity_id in repair.translation_placeholders["entities"]
        restarted_entities = er.async_get(restarted)
        renamed = restarted_entities.async_update_entity(
            persisted_alarm.entity_id, new_entity_id="alarm_control_panel.manually_renamed",
        )
        await restarted.async_block_till_done()
        repair = ir.async_get(restarted).async_get_issue("xsense", repair_id)
        assert renamed.entity_id in repair.translation_placeholders["entities"]
        assert old_alarm.entity_id not in repair.translation_placeholders["entities"]
        # Only the test's explicit user-removal simulation deletes a record.
        restarted_entities.async_remove(renamed.entity_id)
        unrelated = restarted_entities.async_get_or_create(
            "alarm_control_panel", "xsense", "another-identity", config_entry=persisted_entry,
            device_id=new_device.id, suggested_object_id="manually_renamed",
        )
        await restarted.async_block_till_done()
        assert unrelated.id != renamed.id
        assert restarted_entities.async_get(unrelated.entity_id) == unrelated
        assert ir.async_get(restarted).async_get_issue("xsense", repair_id) is None
        response = await automation_view.get(request, "saved-disabled")
        assert json.loads(response.text) == {"id": "saved-disabled", **mapped}
        await restarted.async_stop(force=True)
        print("Real Core registries: IDs, names, aliases, entity options, YAML customizations, account settings and automation references restored")


if __name__ == "__main__":
    asyncio.run(main())
