"""Conservative migration planning and reference preservation."""

import os
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from custom_components.xsense.migration import (
    MigrationError,
    build_plan,
    legacy_alarm_snapshot,
    remap_references,
    settings,
    unprovided_entity_snapshot,
)


def pair():
    source = {
        "format": "xsense-migration", "version": 1, "instance": "home", "account": "account",
        "settings": {"recording_media_sync_hours": 48, "password": "never-export"},
        "devices": [{"id": "old-device", "identifiers": [["xsense", "serial"]],
                     "name_by_user": "Hall", "area_id": "hall", "labels": [], "disabled_by": None}],
        "entities": [{"id": "old-registry", "unique_id": "serial_smoke", "entity_id": "binary_sensor.hall_smoke",
                      "device_id": "old-device", "name": "My Smoke", "labels": [], "aliases": [],
                      "categories": {}, "options": {"sensor": {"display_precision": 1}}}],
    }
    current = deepcopy(source)
    current["devices"][0]["id"] = "new-device"
    current["entities"][0].update(id="new-registry", device_id="new-device", entity_id="binary_sensor.smoke")
    return source, current


def test_led_backup_recovery_with_real_core_registries():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("backup_recovery_real_registry_check.py"))],
        cwd=root, env={**os.environ, "PYTHONPATH": str(root)},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_statistics_helper_source_removal_with_real_core():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("statistics_migration_real_core_check.py"))],
        cwd=root, env={**os.environ, "PYTHONPATH": str(root)},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_restores_entity_name_and_nested_automation_references():
    source, current = pair()
    plan = build_plan(source, current, {"binary_sensor.smoke"})
    assert plan["operations"][1]["apply"]["new_entity_id"] == "binary_sensor.hall_smoke"
    assert plan["operations"][1]["apply"]["name"] == "My Smoke"
    automation = {"triggers": [{"device_id": "old-device", "entity_id": "old-registry"}],
                  "actions": [{"target": {"entity_id": ["binary_sensor.hall_smoke"]}}],
                  "use_blueprint": {"input": {"detector": "old-device"}}}
    restored = remap_references(automation, plan["replacements"])
    assert restored["triggers"] == [{"device_id": "new-device", "entity_id": "new-registry"}]
    assert restored["actions"] == automation["actions"]
    assert restored["use_blueprint"]["input"]["detector"] == "new-device"
    assert automation["triggers"][0]["device_id"] == "old-device"
    assert "password" not in plan["settings"]


@pytest.mark.parametrize("version", [1, 2])
def test_yaml_entity_ids_are_preserved_without_rewriting_automations(version):
    source, current = pair()
    source["version"] = version
    source["yaml_automations"] = [{"alias": "Package", "triggers": [
        {"entity_id": "binary_sensor.hall_smoke"}]}]
    before = deepcopy(source)
    plan = build_plan(source, current, set())
    assert plan["operations"][1]["apply"]["new_entity_id"] == "binary_sensor.hall_smoke"
    assert plan["operations"][1]["apply"]["name"] == "My Smoke"
    assert source == before


@pytest.mark.parametrize("reference", ["old-device", "old-registry", "{{ 'old-device' }}"])
def test_yaml_internal_ids_stop_import_before_any_changes(reference):
    source, current = pair()
    source["version"] = 2
    source["yaml_automations"] = [{"alias": "Hall package", "use_blueprint": {"input": {"target": reference}}}]
    before = deepcopy(current)
    with pytest.raises(MigrationError, match="Hall package.*internal IDs would change"):
        build_plan(source, current, set())
    assert current == before


def test_yaml_internal_ids_are_safe_when_registry_identity_is_unchanged():
    source, current = pair()
    current["devices"][0]["id"] = "old-device"
    current["entities"][0].update(id="old-registry", device_id="old-device")
    source["yaml_automations"] = [{"id": "package", "device_id": "old-device", "entity_id": "old-registry"}]
    build_plan(source, current, set())


def test_yaml_internal_id_in_mapping_key_is_not_silently_ignored():
    source, current = pair()
    source["yaml_automations"] = [{"alias": "Mapping", "variables": {"old-device": True}}]
    with pytest.raises(MigrationError, match="Mapping"):
        build_plan(source, current, set())


@pytest.mark.asyncio
@pytest.mark.parametrize("reference", ["binary_sensor.hall_smoke", "old-device"])
async def test_import_rechecks_automation_file_ownership_without_yaml_writes(monkeypatch, reference):
    from custom_components.xsense import migration_http as module
    source, current = pair()
    config = {"id": "moved", "alias": "Included after export", "actions": [{"entity_id": reference}]}
    source["automations"] = [{"id": "moved", "config": deepcopy(config)}]
    entry = SimpleNamespace(entry_id="entry", title="Account")
    registry = SimpleNamespace(entities={"binary_sensor.smoke": object()})
    async def execute(function, *args):
        return function(*args)
    hass = SimpleNamespace(data={}, config=SimpleNamespace(path=lambda name: name),
                           async_add_executor_job=execute)
    monkeypatch.setattr(module, "snapshot", AsyncMock(return_value=current))
    monkeypatch.setattr(module, "async_hass_config_yaml", AsyncMock(return_value={"automation": [config]}))
    monkeypatch.setattr(module, "_read_editable_automations", lambda path: [])
    monkeypatch.setattr(module, "validate_settings", AsyncMock())
    monkeypatch.setattr(module.er, "async_get", lambda hass: registry)
    monkeypatch.setattr(module.ar, "async_get", lambda hass: SimpleNamespace(async_get_area=lambda identifier: object()))
    view = module.MigrationView(hass)
    monkeypatch.setattr(view, "_entry", lambda identifier: entry)
    class Request(dict):
        content_length = 100
        async def json(self):
            return {"action": "preview", "entry_id": "entry", "source": source}
    import json
    response = await view.post(Request(hass_user=SimpleNamespace(is_admin=True)))
    if reference == "old-device":
        assert response.status == 400 and "Included after export" in response.text
    else:
        assert response.status == 200, response.text
        assert json.loads(response.text)["automations"] == []
    assert source["automations"][0]["config"] == config


@pytest.mark.parametrize("field", ["version", "format"])
def test_wrong_source_rejected(field):
    source, current = pair()
    source[field] = "wrong"
    with pytest.raises(MigrationError):
        build_plan(source, current, set())


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("account", [None, "", "different-fingerprint"])
def test_matching_devices_restore_without_email_fingerprint_gate(version, account):
    source, current = pair()
    source["version"] = version
    if account is None:
        source.pop("account")
    else:
        source["account"] = account
    before_source, before_current = deepcopy(source), deepcopy(current)
    plan = build_plan(source, current, set())
    assert plan["replacements"]["old-device"] == "new-device"
    entity_update = plan["operations"][1]["apply"]
    assert entity_update["new_entity_id"] == "binary_sensor.hall_smoke"
    assert entity_update["name"] == "My Smoke"
    restored = remap_references({"device_id": "old-device", "entity_id": "old-registry"},
                               plan["replacements"])
    assert restored == {"device_id": "new-device", "entity_id": "new-registry"}
    assert source == before_source and current == before_current


def test_matching_email_does_not_allow_import_onto_different_devices():
    source, current = pair()
    current["devices"][0]["identifiers"] = [["xsense", "different-detector"]]
    with pytest.raises(MigrationError, match="device is missing or has conflicting identities"):
        build_plan(source, current, set())


@pytest.mark.parametrize("kind", ["entities", "devices"])
def test_missing_and_ambiguous_identity_rejected(kind):
    source, current = pair()
    current[kind] = []
    with pytest.raises(MigrationError):
        build_plan(source, current, set())
    source, current = pair()
    current[kind].append(deepcopy(current[kind][0]))
    with pytest.raises(MigrationError):
        build_plan(source, current, set())


def test_id_collision_rejected_without_changing_input():
    source, current = pair()
    before = deepcopy(current)
    with pytest.raises(MigrationError, match="occupied"):
        build_plan(source, current, {"binary_sensor.hall_smoke"})
    assert before == current


def test_import_is_repeatable():
    source, current = pair()
    current["entities"][0]["entity_id"] = source["entities"][0]["entity_id"]
    build_plan(source, current, {source["entities"][0]["entity_id"]})


def test_alarm_panel_matches_physical_identity_after_account_reinstall():
    source, current = pair()
    source["entities"][0].update(
        unique_id="serial_alarm", entity_id="alarm_control_panel.basisstation_alarm"
    )
    current["entities"][0].update(
        unique_id="serial_alarm", entity_id="alarm_control_panel.base_station_alarm"
    )
    plan = build_plan(source, current, {"alarm_control_panel.base_station_alarm"})
    operation = plan["operations"][1]["apply"]
    assert operation["entity_id"] == "alarm_control_panel.base_station_alarm"
    assert operation["new_entity_id"] == "alarm_control_panel.basisstation_alarm"
    assert plan["replacements"]["old-registry"] == "new-registry"
    assert plan["replacements"]["old-device"] == "new-device"


def test_missing_alarm_panel_never_silently_skips_restore():
    source, current = pair()
    source["entities"][0].update(
        unique_id="serial_alarm", entity_id="alarm_control_panel.basisstation_alarm"
    )
    before = deepcopy((source, current))
    with pytest.raises(MigrationError, match="Entity not discovered yet: alarm_control_panel.basisstation_alarm"):
        build_plan(source, current, set())
    assert (source, current) == before


def legacy_panel_pair():
    source, current = pair()
    source["entities"][0].update(
        unique_id="serial_alarm", entity_id="alarm_control_panel.basisstation_alarm"
    )
    current["entities"] = []
    station = SimpleNamespace(type="SBS50", sn="serial", entity_id="serial",
                              devices={"combo": SimpleNamespace(type="XP0A-MR")})
    return source, current, station


def test_legacy_alarm_preview_keeps_every_entity_without_mutating_snapshots():
    source, current, station = legacy_panel_pair()
    before = deepcopy((source, current))
    planned, legacy = legacy_alarm_snapshot(source, current, [station], set())
    assert len(legacy) == 1
    plan = build_plan(source, planned, set())
    assert len(plan["operations"]) >= 2
    assert plan["operations"][1]["apply"]["new_entity_id"] == "alarm_control_panel.basisstation_alarm"
    assert (source, current) == before


@pytest.mark.parametrize("change", ["serial", "model", "parent", "security", "unknown_unique_id"])
def test_legacy_alarm_restoration_never_guesses_identity_or_masks_discovery(change):
    source, current, station = legacy_panel_pair()
    if change == "serial":
        station.sn = "different"
    elif change == "model":
        station.type = "SBS10"
    elif change == "parent":
        station.entity_id = "different"
    elif change == "security":
        station.devices["door"] = SimpleNamespace(type="SDS0A")
    else:
        source["entities"][0]["unique_id"] = "unknown_alarm"
    planned, legacy = legacy_alarm_snapshot(source, current, [station], set())
    assert not legacy
    with pytest.raises(MigrationError, match="Entity not discovered"):
        build_plan(source, planned, set())


def test_legacy_alarm_cannot_take_an_existing_entity_id():
    source, current, station = legacy_panel_pair()
    with pytest.raises(MigrationError, match="already occupied"):
        legacy_alarm_snapshot(source, current, [station], {"alarm_control_panel.basisstation_alarm"})


def test_retired_alarm_import_preserves_customized_identity_in_multi_station_account():
    source, current, station = legacy_panel_pair()
    old = source["entities"][0]
    old.update(
        entity_id="alarm_control_panel.brandschutz_system_alarm",
        name="Brandschutz-System", icon="mdi:shield", aliases=["Fire system"],
        options={"conversation": {"should_expose": False}},
    )
    source["yaml_customizations"] = {old["entity_id"]: {}}
    other = SimpleNamespace(type="SBS50", sn="another", entity_id="another",
                            devices={"door": SimpleNamespace(type="SDS0A")})
    other_device = {**current["devices"][0], "id": "other-device",
                    "identifiers": [["xsense", "another"]]}
    source["devices"].append({**other_device, "id": "old-other-device"})
    current["devices"].append(other_device)
    before = deepcopy((source, current))
    planned, restored = legacy_alarm_snapshot(source, current, [other, station], set())
    assert len(restored) == 1
    assert restored[0]["device_id"] == "new-device"
    plan = build_plan(source, planned, set())
    operation = next(item["apply"] for item in plan["operations"]
                     if item["apply"].get("new_entity_id") == old["entity_id"])
    assert operation["name"] == "Brandschutz-System"
    assert operation["icon"] == "mdi:shield"
    assert operation["aliases"] == ["Fire system"]
    assert any(item["apply"].get("options") == {"should_expose": False}
               for item in plan["operations"])
    automation = {"trigger": {"entity_id": old["entity_id"]},
                  "action": {"device_id": old["device_id"]}}
    assert remap_references(automation, plan["replacements"]) == {
        "trigger": {"entity_id": old["entity_id"]}, "action": {"device_id": "new-device"},
    }
    assert (source, current) == before


@pytest.mark.parametrize("mismatch", [None, "unmapped", "house", "duplicate", "wrong_owner"])
def test_legacy_alarm_uses_saved_physical_identity_not_current_cloud_route(mismatch):
    from custom_components.xsense.entity import _serial_identity

    source, current, station = legacy_panel_pair()
    saved_identity = _serial_identity(station)
    stable_ids = {saved_identity: station.entity_id}
    station.entity_id = "new-cloud-route"
    stations = [station]
    if mismatch == "unmapped":
        stable_ids = {}
    elif mismatch == "house":
        station.house = SimpleNamespace(house_id="another-house")
    elif mismatch == "duplicate":
        stations.append(deepcopy(station))
    elif mismatch == "wrong_owner":
        stable_ids[saved_identity] = "other-device"
    before = deepcopy((source, current, stable_ids))
    planned, restored = legacy_alarm_snapshot(
        source, current, stations, set(), stable_device_ids=stable_ids,
    )
    assert (source, current, stable_ids) == before
    if mismatch is None:
        assert len(restored) == 1
        plan = build_plan(source, planned, set())
        assert plan["operations"][1]["apply"]["new_entity_id"] == source["entities"][0]["entity_id"]
    else:
        assert not restored
        with pytest.raises(MigrationError, match="Entity not discovered"):
            build_plan(source, planned, set())


def test_embedded_device_ids_are_not_blindly_replaced():
    with pytest.raises(MigrationError, match="embedded"):
        remap_references("{{ device_attr('old-device', 'name') }}", {"old-device": "new-device"})


@pytest.mark.parametrize("domain", ["alarm_control_panel", "sensor", "binary_sensor"])
def test_unprovided_entity_preview_preserves_exported_identity_and_every_reference(domain):
    source, current = pair()
    old = source["entities"][0]
    old.update(unique_id="retired-identity", entity_id=f"{domain}.retired_entity")
    current["entities"] = []
    before = deepcopy((source, current))
    with pytest.raises(MigrationError, match="Entity not discovered"):
        build_plan(source, current, set())
    planned, pending = unprovided_entity_snapshot(source, current, set())
    assert len(pending) == 1 and len(planned["entities"]) == len(source["entities"])
    assert pending[0]["device_id"] == "new-device"
    plan = build_plan(source, planned, set())
    assert plan["operations"][1]["apply"]["new_entity_id"] == old["entity_id"]
    assert plan["operations"][1]["apply"]["name"] == old["name"]
    references = {"triggers": [{"entity_id": old["entity_id"]}, {"entity_id": old["id"]}],
                  "actions": [{"device_id": old["device_id"]}]}
    mapped = remap_references(references, plan["replacements"])
    assert mapped["triggers"][0]["entity_id"] == old["entity_id"]
    assert mapped["triggers"][1]["entity_id"] == pending[0]["id"]
    assert mapped["actions"][0]["device_id"] == "new-device"
    assert (source, current) == before


@pytest.mark.parametrize("problem", ["collision", "missing_parent", "wrong_parent", "ambiguous_parent"])
def test_unprovided_entity_preservation_does_not_override_device_or_id_safety(problem):

def test_unprovided_matches_device_after_route_identifier_rollover():
    source, current = pair()
    old = source["entities"][0]
    old.update(unique_id="serial_location", entity_id="sensor.base_station_location")
    source["devices"][0]["identifiers"] = [["xsense", "SBS50:old-route"]]
    current["devices"][0]["identifiers"] = [["xsense", "SBS50:serial"]]
    current["entities"] = []
    planned, pending = unprovided_entity_snapshot(source, current, set())
    assert len(pending) == 1
    assert pending[0]["entity_id"] == old["entity_id"]
    plan = build_plan(source, planned, set())
    assert plan["operations"][1]["apply"]["new_entity_id"] == old["entity_id"]


    source, current = pair()
    current["entities"] = []
    occupied = set()
    if problem == "collision":
        occupied.add(source["entities"][0]["entity_id"])
    elif problem == "missing_parent":
        source["entities"][0]["device_id"] = None
    elif problem == "wrong_parent":
        current["devices"][0]["identifiers"] = [["xsense", "another-device"]]
    else:
        current["devices"].append({**current["devices"][0], "id": "duplicate-device"})
    with pytest.raises(MigrationError):
        planned, pending = unprovided_entity_snapshot(source, current, occupied)
        assert pending == []
        build_plan(source, planned, occupied)


def test_settings_never_include_authentication_data():
    assert settings({"password": "secret", "token": "secret", "email": "private",
                     "recording_cache_mode": "temporary"}) == {"recording_cache_mode": "temporary"}


def test_wrong_parent_and_system_visibility_are_rejected():
    source, current = pair()
    current["entities"][0]["device_id"] = "unrelated"
    with pytest.raises(MigrationError, match="different device"):
        build_plan(source, current, set())


@pytest.mark.asyncio
async def test_backup_toggle_never_removes_or_replaces_recordings_panel(monkeypatch):
    from custom_components.xsense import migration_http as module

    recordings = object()
    panels = {"xsense-recordings": recordings, "xsense-force-arm": object()}
    options = {}
    hass = SimpleNamespace(data={}, config_entries=SimpleNamespace(
        async_entries=lambda domain: [SimpleNamespace(options=options)],
    ))
    removed = []

    async def register(**kwargs):
        panels[kwargs["frontend_url_path"]] = kwargs

    def remove(hass, route):
        removed.append(route)
        del panels[route]

    monkeypatch.setattr(module.panel_custom, "async_register_panel", register)
    monkeypatch.setattr(module.frontend, "async_remove_panel", remove)
    await module.async_refresh_backup_panel(hass)
    assert panels["xsense-backup"]["sidebar_title"] is None
    from custom_components.xsense.frontend import PANEL_ASSET_VERSION
    assert panels["xsense-backup"]["webcomponent_name"] == "xsense-backup-panel-" + PANEL_ASSET_VERSION.replace(".", "-")
    assert panels["xsense-backup"]["module_url"] == "/xsense_migration_static/migration-panel.js?v=" + PANEL_ASSET_VERSION
    options["backup_panel_enabled"] = True
    await module.async_refresh_backup_panel(hass)
    assert panels["xsense-backup"]["sidebar_title"] == "X-Sense Backup"
    options["backup_panel_enabled"] = False
    await module.async_refresh_backup_panel(hass)
    assert panels["xsense-backup"]["sidebar_title"] is None
    assert panels["xsense-recordings"] is recordings
    assert "xsense-force-arm" in panels
    assert removed == ["xsense-backup", "xsense-backup"]


@pytest.mark.asyncio
async def test_backup_only_change_does_not_reload_or_interrupt_playback(monkeypatch):
    import custom_components.xsense as integration
    from custom_components.xsense import migration_http

    refreshed = []
    async def refresh(hass):
        refreshed.append(True)
    monkeypatch.setattr(migration_http, "async_refresh_backup_panel", refresh)
    previous = {"recording_media_sync_hours": 48, "local_mqtt_stations": ["station"]}
    entry = SimpleNamespace(entry_id="entry", options={**previous, "backup_panel_enabled": True})
    reload = Mock()
    hass = SimpleNamespace(data={"xsense_backup": {"runtime_options": {"entry": previous}}},
                           config_entries=SimpleNamespace(async_schedule_reload=reload))
    await integration._async_options_updated(hass, entry)
    reload.assert_not_called()
    assert refreshed == [True]
    entry.options["recording_media_sync_hours"] = 24
    await integration._async_options_updated(hass, entry)
    reload.assert_called_once_with("entry")


@pytest.mark.asyncio
async def test_backup_option_preserves_recordings_and_local_transport():
    from custom_components.xsense.config_flow import XSenseOptionsFlow

    values = {"recording_media_storage_path": "/media/clips", "local_mqtt_stations": ["station"]}
    flow = XSenseOptionsFlow(SimpleNamespace(entry_id="entry", options=values))
    flow.hass = SimpleNamespace(data={"xsense": {"entry": SimpleNamespace(data={"stations": {}, "devices": {}})}})
    menu = await flow.async_step_init()
    assert menu["menu_options"] == ["backup", "homes"]
    form = await flow.async_step_backup()
    assert form["data_schema"]({}) == {"backup_panel_enabled": False}
    result = await flow.async_step_backup({"backup_panel_enabled": True})
    assert result["data"] == {**values, "backup_panel_enabled": True}


def test_system_managed_visibility_is_not_overridden():
    source, current = pair()
    current["entities"][0]["disabled_by"] = "integration"
    with pytest.raises(MigrationError, match="System-managed"):
        build_plan(source, current, set())


def test_restore_removes_newer_category_assignments_and_option_domains():
    source, current = pair()
    source["entities"][0]["categories"] = {"automation": "original"}
    current["entities"][0]["categories"] = {"automation": "changed", "script": "new"}
    current["entities"][0]["options"]["conversation"] = {"should_expose": True}
    plan = build_plan(source, current, set())
    entity = plan["operations"][1]
    assert entity["apply"]["categories"] == {"automation": "original", "script": None}
    assert entity["undo"]["categories"] == {"automation": "changed", "script": "new"}
    removed = next(operation for operation in plan["operations"]
                   if operation["apply"].get("options_domain") == "conversation")
    assert removed["apply"]["options"] is None
    assert removed["undo"]["options"] == {"should_expose": True}


def test_rollback_removes_category_added_by_import():
    source, current = pair()
    source["entities"][0]["categories"] = {"automation": "old"}
    current["entities"][0]["categories"] = {}
    operation = build_plan(source, current, set())["operations"][1]
    assert operation["undo"]["categories"] == {"automation": None}


@pytest.mark.asyncio
@pytest.mark.parametrize("runtime_change", [False, True])
async def test_panel_failure_does_not_suppress_required_runtime_reload(monkeypatch, runtime_change):
    import custom_components.xsense as integration
    from custom_components.xsense import migration_http

    async def fail(hass):
        raise RuntimeError("panel unavailable")
    monkeypatch.setattr(migration_http, "async_refresh_backup_panel", fail)
    previous = {"recording_media_sync_hours": 48}
    options = {**previous, "backup_panel_enabled": True}
    if runtime_change:
        options["recording_media_sync_hours"] = 24
    entry = SimpleNamespace(entry_id="entry", options=options)
    reload = Mock()
    hass = SimpleNamespace(data={"xsense_backup": {"runtime_options": {"entry": previous}}},
                           config_entries=SimpleNamespace(async_schedule_reload=reload))
    with pytest.raises(RuntimeError, match="panel unavailable"):
        await integration._async_options_updated(hass, entry)
    assert reload.call_count == int(runtime_change)
    assert hass.data["xsense_backup"]["runtime_options"]["entry"] == previous


@pytest.mark.asyncio
async def test_export_retries_when_settings_change_during_normalization(monkeypatch):
    from custom_components.xsense import migration_http as module

    entry = SimpleNamespace(entry_id="entry", title="before", data={"email":"private@example.com"},
                            options={"recording_media_sync_hours": 48},
                            pref_disable_new_entities=False, pref_disable_polling=False)
    calls = []
    async def execute(func, options):
        calls.append(dict(options))
        result = func(options)
        if len(calls) == 1:
            entry.options = {"recording_media_sync_hours": 24}
            entry.title = "after"
        return result
    hass = SimpleNamespace(data={}, async_add_executor_job=execute)
    monkeypatch.setattr(module.instance_id, "async_get", AsyncMock(return_value="home"))
    monkeypatch.setattr(module.er, "async_get", lambda hass: None)
    monkeypatch.setattr(module.dr, "async_get", lambda hass: None)
    monkeypatch.setattr(module.er, "async_entries_for_config_entry", lambda *args: [])
    monkeypatch.setattr(module.dr, "async_entries_for_config_entry", lambda *args: [])
    exported = await module.snapshot(hass, entry)
    assert len(calls) == 2
    assert exported["settings"]["recording_media_sync_hours"] == 24
    assert exported["title"] == "after"


@pytest.mark.parametrize("route_changed", [False, True])
@pytest.mark.parametrize("obsolete_panel", [False, True])
@pytest.mark.parametrize("legacy_account", [0, 1, 2, 3, 4],
                         ids=["current", "early", "released-v1", "different-fingerprint", "no-fingerprint"])
def test_real_core_export_remove_recreate_restore(route_changed, obsolete_panel, legacy_account):
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(root / "tests/migration_real_registry_check.py")],
        cwd=root, env={**os.environ, "PYTHONPATH": str(root), "XSENSE_TEST_ROUTE_CHANGE": str(int(route_changed)),
                       "XSENSE_TEST_OBSOLETE_PANEL": str(int(obsolete_panel)),
                       "XSENSE_TEST_LEGACY_ACCOUNT": str(int(legacy_account))},
        capture_output=True, text=True, timeout=90, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_frontend_restore_and_rollback_regressions():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        ["node", "--test", "tests/test_migration_frontend.mjs"], cwd=root,
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
