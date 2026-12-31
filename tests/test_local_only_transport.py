"""Prevent cloud access from leaking back into opted-in SBS50 detectors."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from test_audit_repairs import make_coordinator

from custom_components.xsense import (
    _async_setup_entry_runtime,
    async_remove_config_entry_device,
)
from custom_components.xsense.binary_sensor import (
    async_setup_entry as setup_binary_sensors,
)
from custom_components.xsense.config_flow import XSenseOptionsFlow
from custom_components.xsense.coordinator import _mqtt_child_write_scope
from custom_components.xsense.entity import (
    XSenseEntity,
    _entity_by_id_or_serial,
    _serial_identity,
    _stable_device_id,
)
from custom_components.xsense.identity_store import validate_current_identities
from custom_components.xsense.local_transport import (
    CONF_LOCAL_MQTT_ONLY,
    CONF_LOCAL_MQTT_STATIONS,
    local_device_key,
    local_device_record,
    local_station_serials,
    restore_local_devices,
)
from custom_components.xsense.python_xsense.async_xsense import AsyncXSense


def make_house(*, local_only=False):
    from custom_components.xsense.python_xsense.house import House as CurrentHouse

    house = CurrentHouse(None, "house-one", "House", "EU", "eu-central-1", "cloud.example")
    if local_only:
        house.cloud_excluded_children = {"163988c7": {"00000001": "cloud-selected"}}
    house.set_stations({"stations": [{
        "stationId": "cloud-station", "stationSn": "163988C7",
        "stationName": "Hall", "category": "SBS50",
        "devices": [
            {"deviceId": "cloud-selected", "deviceSn": "00000001", "deviceType": "XS0B-MR",
             "deviceName": "Smoke"},
            {"deviceId": "cloud-sibling", "deviceSn": "00000002", "deviceType": "XS01-M",
             "deviceName": "Other"},
        ],
    }]})
    return house, house.stations["cloud-station"]


def test_mixed_shadow_can_scope_writes_to_the_nonlocal_child():
    _, station = make_house(local_only=True)
    sibling = station.devices["cloud-sibling"]
    assert _mqtt_child_write_scope(station, {"stationSN": station.sn, "wifiRSSI": -60, "devs": {
        "00000001": {"alarmStatus": 0}, "00000002": {"alarmStatus": 1},
    }}) == frozenset({_serial_identity(sibling)})
    assert _mqtt_child_write_scope(station, {"devs": {"deadbeef": {"alarmStatus": 1}}}) is None


async def test_incomplete_cloud_inventory_cannot_authorize_registry_removal():
    entry = SimpleNamespace(entry_id="test")
    coordinator = SimpleNamespace(_local_only_devices={"saved": object()}, _startup_refresh_complete=False,
                                  last_update_success=False, data={"stations": {}, "devices": {}})
    hass = SimpleNamespace(data={"xsense": {entry.entry_id: coordinator}})
    device = SimpleNamespace(identifiers={("xsense", "cloud-station")})
    assert not await async_remove_config_entry_device(hass, entry, device)
    coordinator._startup_refresh_complete = True
    assert not await async_remove_config_entry_device(hass, entry, device)
    coordinator.last_update_success = True
    assert await async_remove_config_entry_device(hass, entry, device)


async def test_reused_cloud_id_keeps_both_detectors_and_separate_registry_ids():
    _, before = make_house()
    opted = before.devices["cloud-selected"]
    cached = restore_local_devices({CONF_LOCAL_MQTT_ONLY: {
        local_device_key(opted): local_device_record(opted),
    }})
    _, station = make_house(local_only=True)
    sibling = station.devices.pop("cloud-sibling")
    sibling.entity_id = opted.entity_id
    station.devices[sibling.entity_id] = sibling
    coordinator = make_coordinator(station)
    coordinator._local_only_devices = cached
    coordinator._initialized = True
    coordinator._camera_initialized = False
    coordinator._camera_station_cache = {}
    coordinator._xsense_stable_device_ids = {_serial_identity(opted): opted.entity_id}
    coordinator.data = await coordinator.get_devices(
        include_camera_history=False, include_camera_update=False, include_state_update=False,
    )
    devices = coordinator.data["devices"]
    assert devices[opted.entity_id] is sibling
    assert _entity_by_id_or_serial(devices, opted.entity_id, opted.sn, _serial_identity(opted)) is cached[opted.entity_id]
    assert _stable_device_id(coordinator, cached[opted.entity_id], _serial_identity(opted)) == opted.entity_id
    assert _stable_device_id(coordinator, sibling, _serial_identity(sibling)) != opted.entity_id
    validate_current_identities(coordinator)
    both_local = restore_local_devices({CONF_LOCAL_MQTT_ONLY: {
        local_device_key(device): local_device_record(device) for device in (opted, sibling)
    }})
    assert {_serial_identity(device) for device in both_local.values()} == {
        _serial_identity(opted), _serial_identity(sibling),
    }
    coordinator._local_only_devices = both_local
    coordinator.data["devices"] = both_local
    validate_current_identities(coordinator)
    coordinator.data["devices"] = devices
    coordinator._local_only_devices.clear()
    validate_current_identities(coordinator)


@pytest.mark.parametrize("model", ["XS0B-MR", "XC01-M", "XP0A-MR", "SC07-MR"])
async def test_station_checkbox_disables_all_children_without_changing_other_station(model):
    _, station = make_house()
    device = station.devices["cloud-selected"]
    device.type = model
    key = local_device_key(device)
    sibling = station.devices["cloud-sibling"]
    sibling_key = local_device_key(sibling)
    other_key = "87654321:00000003"
    entry = SimpleNamespace(entry_id="test", options={
        "recordings-test-option": 123,
        CONF_LOCAL_MQTT_ONLY: {
            key: local_device_record(device),
            sibling_key: local_device_record(sibling),
            other_key: {"station_sn": "87654321"},
        },
    })
    coordinator = SimpleNamespace(data={"stations": {"station": station}, "devices": station.devices})
    flow = XSenseOptionsFlow(entry)
    flow.hass = SimpleNamespace(data={"xsense": {"test": coordinator}})
    result = await flow.async_step_local_mqtt({"station": "station", "local_only": False})
    assert result["type"] == "create_entry"
    assert result["data"] == {
        "recordings-test-option": 123,
        CONF_LOCAL_MQTT_ONLY: {other_key: {"station_sn": "87654321"}},
        "local_mqtt_stations": [],
    }


async def test_station_mode_can_be_disabled_from_saved_inventory_during_cloud_outage():
    _, station = make_house()
    device = station.devices["cloud-selected"]
    saved = {local_device_key(device): local_device_record(device)}
    entry = SimpleNamespace(entry_id="test", options={CONF_LOCAL_MQTT_ONLY: saved})
    restored = restore_local_devices(entry.options)
    coordinator = SimpleNamespace(
        data={"stations": {}, "devices": restored},
        _local_only_devices=restored,
    )
    flow = XSenseOptionsFlow(entry)
    flow.hass = SimpleNamespace(data={"xsense": {"test": coordinator}})
    assert (await flow.async_step_init())["menu_options"] == ["backup", "homes", "local_mqtt"]
    form = await flow.async_step_local_mqtt()
    station_key = next(iter(form["data_schema"].schema)).schema
    assert station_key == "station"
    result = await flow.async_step_local_mqtt({
        "station": next(iter(flow._local_mqtt_stations())),
        "local_only": False,
    })
    assert result["type"] == "create_entry"
    assert result["data"][CONF_LOCAL_MQTT_ONLY] == {}


@pytest.mark.parametrize("cloud_inventory", [True, False])
async def test_runtime_only_coordinator_exposes_local_menu_and_station_selection(monkeypatch, cloud_inventory):
    from custom_components.xsense import config_flow
    from custom_components.xsense.runtime import set_entry_coordinator

    _, station = make_house()
    device = station.devices["cloud-selected"]
    saved = {local_device_key(device): local_device_record(device)}
    restored = restore_local_devices({CONF_LOCAL_MQTT_ONLY: saved})
    devices = station.devices if cloud_inventory else restored
    coordinator = SimpleNamespace(
        data={"stations": {"station": station} if cloud_inventory else {}, "devices": devices},
        _local_only_devices={} if cloud_inventory else restored,
        async_local_mqtt_configuration=AsyncMock(return_value=(None, None)),
    )
    entry = SimpleNamespace(entry_id="runtime-only", options={CONF_LOCAL_MQTT_ONLY: saved})
    hass = SimpleNamespace(data={}, config_entries=SimpleNamespace(
        async_get_entry=lambda key: entry if key == entry.entry_id else None,
        async_entries=lambda domain: [entry],
    ))
    set_entry_coordinator(hass, entry, coordinator)
    assert entry.entry_id not in hass.data.get("xsense", {})
    flow = XSenseOptionsFlow(entry)
    flow.hass = hass
    monkeypatch.setattr(config_flow, "_local_mqtt_connected", lambda _: True)
    assert (await flow.async_step_init())["menu_options"] == ["backup", "homes", "local_mqtt"]
    assert flow._local_mqtt_devices()
    form = await flow.async_step_local_mqtt()
    assert form["type"] == "form" and form["step_id"] == "local_mqtt"
    station_key = next(iter(flow._local_mqtt_stations()))
    selected = flow._local_mqtt_stations()[station_key]
    form["data_schema"]({"station": station_key, "local_only": True})
    result = await flow.async_step_local_mqtt({"station": station_key, "local_only": True})
    assert result["type"] == "menu"
    assert result["step_id"] == "local_mqtt_path"
    assert flow._selected_local_mqtt_station() is selected
    coordinator.async_local_mqtt_configuration.assert_awaited_once_with(selected)
    result = await flow.async_step_local_mqtt({"station": station_key, "local_only": False})
    assert result["type"] == "create_entry"
    assert result["data"][CONF_LOCAL_MQTT_ONLY] == {}


@pytest.mark.parametrize("model", ["XS01-M", "SC07-MR"])
def test_new_child_inherits_station_mode_and_is_saved_for_cloud_down_restart(model):
    _, original = make_house()
    opted = original.devices["cloud-selected"]
    saved = {local_device_key(opted): local_device_record(opted)}
    _, station = make_house(local_only=True)
    sibling = station.devices["cloud-sibling"]
    sibling.type = model
    sibling_key = local_device_key(sibling)
    options = {
        CONF_LOCAL_MQTT_STATIONS: [station.sn.casefold()],
        CONF_LOCAL_MQTT_ONLY: saved,
    }
    assert station.sn.casefold() in local_station_serials(options)
    assert sibling_key not in saved
    assert sibling_key is not None
    coordinator = make_coordinator(station)
    coordinator.entry.options = options
    coordinator._local_only_devices = restore_local_devices(options)
    assert station.type == "SBS50"
    assert sibling_key not in {
        local_device_key(device) for device in coordinator._local_only_devices.values()
    }
    assert restore_local_devices({CONF_LOCAL_MQTT_ONLY: {
        sibling_key: local_device_record(sibling),
    }})
    coordinator.xsense.cloud_excluded_children = {}
    update = Mock(side_effect=lambda entry, *, options: setattr(entry, "options", options))
    coordinator.hass = SimpleNamespace(config_entries=SimpleNamespace(async_update_entry=update))
    devices = dict(station.devices)

    coordinator._promote_local_station_children({station.entity_id: station}, devices)

    assert "cloud-sibling" not in station.devices
    assert "cloud-sibling" not in devices
    assert station.cloud_excludes_child(sibling.sn)
    assert sibling_key in coordinator.entry.options[CONF_LOCAL_MQTT_ONLY]
    assert sibling_key in {
        local_device_key(device) for device in coordinator._local_only_devices.values()
    }
    assert sibling_key in {
        local_device_key(device)
        for device in restore_local_devices(coordinator.entry.options).values()
    }
    update.assert_called_once()

    coordinator._promote_local_station_children({station.entity_id: station}, devices)
    update.assert_called_once()


@pytest.mark.parametrize("model", ["XS0B-MR", "XC01-M", "XP0A-MR", "SC07-MR"])
async def test_cloud_inventory_and_shadow_updates_exclude_only_the_selected_detector(model):
    _, original = make_house()
    opted = original.devices["cloud-selected"]
    opted.type = model
    saved = {CONF_LOCAL_MQTT_ONLY: {local_device_key(opted): local_device_record(opted)}}
    restored = restore_local_devices(saved)
    _, station = make_house(local_only=True)
    sibling = station.devices["cloud-sibling"]
    assert station.get_device_by_sn(opted.sn) is None
    assert station.get_device_by_identifier(opted.entity_id) is None

    coordinator = make_coordinator(station)
    coordinator._local_only_devices = restored
    coordinator.xsense.load_all = AsyncMock()
    coordinator._initialized = False
    coordinator._camera_initialized = False
    coordinator._camera_station_cache = {}
    cloud = await coordinator.get_devices(
        include_camera_history=False, include_camera_update=False, include_state_update=False,
    )
    assert cloud["devices"] == {"cloud-selected": restored["cloud-selected"], "cloud-sibling": sibling}
    coordinator.data = cloud
    coordinator._async_notify_mqtt_station = Mock()
    topic = f"$aws/things/{station.shadow_name}/shadow/name/2nd_mainpage/update"
    coordinator.async_event_received(topic, json.dumps({"state": {"reported": {
        "stationSN": station.sn, "deviceSN": opted.sn, "alarmStatus": "1",
    }}}).encode())
    coordinator._async_notify_mqtt_station.assert_not_called()
    assert "alarmStatus" not in station.data
    coordinator.async_event_received(
        f"$aws/things/{station.shadow_name}/shadow/name/2nd_info_{opted.sn}/update",
        b'{"state":{"reported":{"batInfo":2}}}',
    )
    coordinator._async_notify_mqtt_station.assert_not_called()
    assert "batInfo" not in station.data

    coordinator.async_event_received(topic, json.dumps({"state": {"reported": {
        "stationSN": station.sn,
        "devs": {opted.sn: {"alarmStatus": "1"}, sibling.sn: {"alarmStatus": "1"}},
        opted.entity_id: {"alarmStatus": "1"},
    }}}).encode())
    assert sibling.data["alarmStatus"] is True
    assert opted.entity_id not in station.data
    assert restored["cloud-selected"].data == {}
    coordinator._async_notify_mqtt_station.assert_called_once()

    # Existing cloud control entities cannot resolve the cached detector.
    control = object.__new__(XSenseEntity)
    control.coordinator = coordinator
    control._station_id = station.entity_id
    control._dev_id = opted.entity_id
    control._entity_serial = opted.sn
    control._physical_identity = _serial_identity(opted)
    control._camera_identity = None
    assert control._current_entity() is None

    client = AsyncXSense()
    client.get_thing = AsyncMock(return_value={"state": {"reported": {"batInfo": 2}}})
    client._lastres = SimpleNamespace(status=200)
    await client._get_sbs50_child_info_state(station)
    assert [call.args[1] for call in client.get_thing.await_args_list] == ["2nd_info_00000002"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("model", "keys"), [
    ("XS0B-MR", {"alarm_status", "is_life_end"}),
    ("XC01-M", {"alarm_status"}),
    ("XP0A-MR", {"alarm_status", "smoke_alarm_status", "co_alarm_status"}),
    ("SC07-MR", {"alarm_status", "smoke_alarm_status", "co_alarm_status"}),
])
async def test_local_platforms_load_before_first_cloud_refresh(monkeypatch, model, keys):
    import custom_components.xsense as integration

    _, original = make_house()
    device = original.devices["cloud-selected"]
    device.type = model
    restored = restore_local_devices({
        CONF_LOCAL_MQTT_ONLY: {local_device_key(device): local_device_record(device)},
    })
    coordinator = SimpleNamespace(
        _local_only_devices=restored, async_config_entry_first_refresh=AsyncMock(),
        async_refresh=AsyncMock(side_effect=OSError("cloud unreachable")),
        async_start_camera_ai_history_polling=Mock(),
        async_schedule_deferred_refresh=Mock(),
    )
    entry = SimpleNamespace(
        entry_id="local-entry", runtime_data=None, async_on_unload=Mock(), add_update_listener=Mock()
    )
    hass = SimpleNamespace(
        data={},
        config_entries=SimpleNamespace(
            async_get_entry=lambda entry_id: entry if entry_id == entry.entry_id else None,
        ),
    )
    calls = []
    cloud_tasks = []
    async def setup_platforms(*_args):
        assert coordinator.data == {"stations": {}, "devices": restored}
        assert coordinator.last_update_success is False
        calls.append("local platforms")
    def start_cloud(_hass, coroutine, _name):
        calls.append("background cloud")
        cloud_tasks.append(coroutine)
    hass.config_entries.async_forward_entry_setups = setup_platforms
    monkeypatch.setattr(integration, "async_load_identity_store", AsyncMock())
    monkeypatch.setattr(integration, "_cleanup_recordings_runtime", Mock())
    monkeypatch.setattr(integration, "_schedule_startup_maintenance", Mock())
    monkeypatch.setattr(integration, "async_track_time_interval", Mock())
    entry.async_create_background_task = start_cloud
    assert await _async_setup_entry_runtime(hass, entry, coordinator)
    assert calls == ["local platforms", "background cloud"]
    coordinator.async_config_entry_first_refresh.assert_not_called()
    with pytest.raises(OSError, match="cloud unreachable"):
        await cloud_tasks[0]
    entities = []
    await setup_binary_sensors(hass, entry, entities.extend)
    assert {entity.entity_description.key for entity in entities} == keys
    assert all(not entity.available and entity.is_on is None for entity in entities)
