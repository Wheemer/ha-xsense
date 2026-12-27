"""Offline safety states must not masquerade as current clear/normal readings."""

import json
import logging
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

import pytest
from homeassistant import loader
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry, entity_registry
from homeassistant.helpers.entity_component import EntityComponent
from test_audit_repairs import make_coordinator

from custom_components.xsense import binary_sensor, sensor
from custom_components.xsense.entity import XSenseEntity
from custom_components.xsense.local_transport import (
    local_availability_topic,
    local_state_mapping,
    local_state_topic,
)
from custom_components.xsense.python_xsense.station import Station

BINARY = {item.key: item for item in binary_sensor.SENSORS}
NUMERIC = {item.key: item for item in sensor.SENSORS}
CASES = [
    ("XS01-WX", "alarm_status"), ("XC04-WX", "alarm_status"),
    ("XH02-M", "alarm_status"), ("SWS51", "alarm_status"),
    ("STH0A", "alarm_status"), ("XR0A-iR", "alarm_status"),
    ("SAL51", "alarm_status"), ("SDA51", "alarm_status"),
    ("SMA51", "alarm_status"), ("SMS0A", "alarm_status"),
    ("XP0A-MR", "alarm_status"), ("XP0A-MR", "smoke_alarm_status"),
    ("XP0A-MR", "co_alarm_status"), ("XCG0A-iA", "gas_alarm_status"),
    ("XCG0A-iA", "co_alarm_status"), ("SWS0B", "water_alarm_status"),
    ("SWS0B", "temperature_alarm_status"), ("XC0M-iR", "low_co_warning"),
    ("XC0C-MR", "low_co_warning"), ("XC0M-MR", "low_co_warning"),
    ("XCG0A-iA", "low_co_warning"), ("SES01", "door"),
    ("SMS01", "moved"), ("SMS0A", "armed"),
    ("XS0F-PMA", "base_removed"), ("XS0F-PMA", "ac_break"),
    ("XS0E-iR", "is_life_end"), ("XS0E-iR", "fault_status"),
    ("XS0E-iR", "battery_end_of_use"), ("SAL51", "activate"),
    ("XS01-WX", "mute_status"), ("SWS0B", "water_mute_status"),
    ("SWS0B", "temperature_mute_status"), ("XS01-WX", "initiative_alarm"),
]


def setup(model="XP0A-MR", *, standalone=False):
    house = NS(house_id="house", mqtt_server="fixture", room_name=lambda _: None)
    parent = Station(house, category=model if standalone else "SBS50", stationId="parent", stationSn="1234ABCD", onLine=1)
    coordinator = make_coordinator(parent)
    if standalone:
        current, parent_id = parent, None
    else:
        parent.set_devices({"devices": [{"deviceId": "child", "deviceSn": "00000001", "deviceType": model}]})
        current, parent_id = parent.devices["child"], parent.entity_id
        current._set_online(True)
        coordinator.data["devices"] = dict(parent.devices)
    current.set_data({"alarmStatus": "0", "muteStatus": "1", "warnShort": "0", "warnLong": "0",
        "waterAlarmStatus": "0", "tempAlarmStatus": "0", "waterMuteStatus": "0", "tempMuteStatus": "0",
        "isOpen": "0", "isMoved": "0", "isArmed": "0", "baseRemove": "0", "acBreak": "0",
        "isLifeEnd": "0", "faultStatus": "0", "bEndUse": "0", "activate": "0", "initiativeAlarm": "0",
        "batInfo": "3", "wifiRSSI": -40, "ssid": "fixture", "ip": "192.0.2.3", "time": "20261227120000"})
    return coordinator, parent, current, parent_id


@pytest.mark.parametrize("model,key", CASES)
@pytest.mark.parametrize("standalone", [False, True])
def test_cloud_safety_states_disconnect_and_reconnect_without_erasing_values(model, key, standalone):
    coordinator, parent, current, parent_id = setup(model, standalone=standalone)
    subject = binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY[key], parent_id)
    assert subject.available
    assert not subject._mqtt_parent_availability_independent
    saved, unique_id = dict(current.data), subject.unique_id
    current._set_online(False)
    assert not subject.available
    assert current.data == saved
    current._set_online(True)
    assert subject.available
    parent._set_online(False)
    assert not subject.available
    parent._set_online(True)
    assert subject.available
    coordinator.last_update_success = False
    assert not subject.available
    coordinator.last_update_success = True
    assert subject.available and subject.unique_id == unique_id


@pytest.mark.parametrize("model", ["XS0E-iR", "XC0M-iR", "XP0A-MR", "SC07-MR"])
@pytest.mark.parametrize("standalone", [False, True])
def test_device_status_follows_connectivity_but_diagnostics_remain_available(model, standalone):
    coordinator, parent, current, parent_id = setup(model, standalone=standalone)
    keys = ["device_status", "battery", "wifi_rssi", "wifi_ssid", "ip", "time"]
    subjects = {key: sensor.XSenseSensorEntity(coordinator, current, NUMERIC[key], parent_id) for key in keys}
    saved = {key: item.native_value for key, item in subjects.items()}
    assert all(item.available for item in subjects.values())
    current._set_online(False)
    assert not subjects["device_status"].available
    assert all(subjects[key].available for key in keys[1:])
    assert {key: item.native_value for key, item in subjects.items()} == saved
    current._set_online(True)
    parent._set_online(False)
    assert not subjects["device_status"].available
    assert all(subjects[key].available for key in keys[1:])
    parent._set_online(True)
    assert all(item.available for item in subjects.values())


@pytest.mark.asyncio
async def test_station_only_mqtt_disconnect_updates_actual_ha_states_and_recovers(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    loader.async_setup(hass)
    hass.config_entries = NS(async_wait_initialized=AsyncMock())
    device_registry.async_setup(hass)
    await device_registry.async_load(hass)
    await entity_registry.async_load(hass)
    coordinator, parent, current, parent_id = setup()
    coordinator.hass = hass
    listeners = []
    def listen(callback, *_args):
        listeners.append(callback)
        return lambda: listeners.remove(callback)
    coordinator.async_add_listener = listen
    coordinator.async_update_listeners = lambda: [callback() for callback in tuple(listeners)]
    keys = ("alarm_status", "smoke_alarm_status", "co_alarm_status")
    subjects = [binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY[key], parent_id) for key in keys]
    subjects.extend(sensor.XSenseSensorEntity(coordinator, current, NUMERIC[key], parent_id) for key in ("device_status", "battery", "time"))
    components = {domain: EntityComponent(logging.getLogger(__name__), domain, hass) for domain in ("binary_sensor", "sensor")}
    with patch.object(XSenseEntity, "device_info", new_callable=PropertyMock, return_value=None):
        for index, item in enumerate(subjects):
            domain = "binary_sensor" if index < 3 else "sensor"
            item.entity_id = f"{domain}.offline_fixture_{index}"
            await components[domain].async_add_entities([item])

    def deliver(online):
        coordinator.async_event_received(
            f"$aws/things/{parent.shadow_name}/shadow/name/2nd_mainpage/update",
            json.dumps({"state": {"reported": {"stationSN": parent.sn, "online": int(online)}}}).encode(),
        )

    try:
        deliver(False)
        assert all(hass.states.get(item.entity_id).state == "unavailable" for item in subjects[:4])
        assert all(hass.states.get(item.entity_id).state != "unavailable" for item in subjects[4:])
        deliver(True)
        assert all(hass.states.get(item.entity_id).state != "unavailable" for item in subjects)
        assert [hass.states.get(item.entity_id).state for item in subjects[:3]] == ["off", "off", "off"]
        for online in (False, True):
            coordinator.async_event_received(
                f"$aws/things/{parent.shadow_name}/shadow/name/2nd_mainpage/update",
                json.dumps({"state": {"reported": {"stationSN": parent.sn, "devs": {current.sn: {"online": int(online)}}}}}).encode(),
            )
            assert all((hass.states.get(item.entity_id).state != "unavailable") is online for item in subjects[:4])
            assert all(hass.states.get(item.entity_id).state != "unavailable" for item in subjects[4:])
    finally:
        for item in subjects:
            await item.async_remove()
        await hass.async_stop(force=True)


@pytest.mark.parametrize("value", ["0", "1", "2", "3"])
def test_cached_combo_alarms_do_not_clear_during_disconnect(value):
    coordinator, parent, current, parent_id = setup()
    current.set_data({"alarmStatus": value})
    subjects = [binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY[key], parent_id)
                for key in ("alarm_status", "smoke_alarm_status", "co_alarm_status")]
    before = [subject.is_on for subject in subjects]
    parent._set_online(False)
    assert all(not subject.available for subject in subjects)
    assert [subject.is_on for subject in subjects] == before
    parent._set_online(True)
    assert all(subject.available for subject in subjects)
    assert [subject.is_on for subject in subjects] == before


def test_paired_timestamp_guess_does_not_override_explicit_connection_rules():
    coordinator, parent, current, parent_id = setup()
    current.online = False
    current._online_from_explicit_flag = False
    subject = binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY["alarm_status"], parent_id)
    assert subject.available
    current._set_online(False)
    assert not subject.available
    current._set_online(True)
    assert subject.available


def test_inventory_replacement_and_route_change_recheck_current_connectivity():
    coordinator, parent, current, parent_id = setup()
    subject = binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY["alarm_status"], parent_id)
    status = sensor.XSenseSensorEntity(coordinator, current, NUMERIC["device_status"], parent_id)
    identifiers = (subject.unique_id, status.unique_id)
    new_parent = Station(parent.house, category="SBS50", stationId="new-parent", stationSn=parent.sn, onLine=0)
    new_parent.set_devices({"devices": [{"deviceId": "new-child", "deviceSn": current.sn, "deviceType": current.type}]})
    replacement = new_parent.devices["new-child"]
    replacement._set_online(True)
    replacement.set_data({"alarmStatus": "1", "batInfo": "3"})
    coordinator.data = {"stations": {new_parent.entity_id: new_parent}, "devices": {replacement.entity_id: replacement}}
    assert not subject.available and not status.available
    new_parent._set_online(True)
    assert subject.available and status.available
    assert subject.is_on is True
    assert (subject.unique_id, status.unique_id) == identifiers
    coordinator.data["devices"].clear()
    assert not subject.available and not status.available


def test_local_only_alarm_tracks_broker_not_cloud_connectivity():
    coordinator, parent, current, parent_id = setup("XS0B-MR")
    current.local_mqtt_only = True
    current._set_online(False)
    parent._set_online(False)
    coordinator.last_update_success = False
    subject = binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY["alarm_status"], parent_id)
    subject.async_write_ha_state = Mock()
    subject._local_topic = local_state_topic(current, "alarm_status")
    subject._local_availability_topic = local_availability_topic(current)
    subject._local_state = False
    subject._local_online = True
    assert subject.available and subject._mqtt_parent_availability_independent
    subject._local_availability_message(NS(topic=subject._local_availability_topic, payload='{"status":"Offline"}', retain=False))
    assert not subject.available
    subject._local_availability_message(NS(topic=subject._local_availability_topic, payload='{"status":"Online"}', retain=False))
    assert not subject.available
    _, _, clear = local_state_mapping(current.type, "alarm_status")
    subject._local_message(NS(topic=subject._local_topic, payload=json.dumps({"status": clear}), retain=False))
    assert subject.available and subject.is_on is False
    subject._local_connection(False)
    assert not subject.available


@pytest.mark.parametrize("domain,key,model,device_class,name", [
    ("binary_sensor", "fault_status", "XC0C-MR", "problem", "Fault"),
    ("sensor", "temperature", "STH0B", "temperature", "Temperature"),
])
def test_native_local_only_source_remains_independent_of_cloud(monkeypatch, domain, key, model, device_class, name):
    from test_native_mqtt import manager

    hass, _, _ = manager(monkeypatch, model, [(domain, device_class, name)])
    coordinator, parent, current, parent_id = setup(model)
    parent._set_online(False)
    current._set_online(False)
    current.local_mqtt_only = True
    coordinator.last_update_success = False
    state = NS(state="off" if domain == "binary_sensor" else "21", attributes={"unit_of_measurement": "\u00b0C"})
    hass.states = NS(get=lambda _: state)
    subject = (binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY[key], parent_id)
               if domain == "binary_sensor" else sensor.XSenseSensorEntity(coordinator, current, NUMERIC[key], parent_id))
    subject.hass = hass
    assert subject.available
    if domain == "sensor":
        assert subject.native_value == 21
    state.state = "unknown"
    assert not subject.available
    state.state = "unavailable"
    assert not subject.available
    state.state = "on" if domain == "binary_sensor" else "22"
    assert subject.available


def test_alarm_descriptor_coverage_includes_every_independent_alarm_channel():
    keys = {key for key in BINARY if key == "alarm_status" or key.endswith("_alarm_status") or key == "low_co_warning"}
    assert keys <= binary_sensor._ONLINE_STATE_KEYS


def test_station_drill_state_is_retained_but_unavailable_during_disconnect():
    coordinator, parent, current, _ = setup("SBS50", standalone=True)
    current.fire_drill_active = True
    subject = binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY["fire_drill_active"])
    assert subject.available and subject.is_on is True
    parent._set_online(False)
    assert not subject.available and subject.is_on is True
    parent._set_online(True)
    assert subject.available and subject.is_on is True


def test_connected_remains_readable_when_station_is_offline():
    coordinator, parent, _, _ = setup()
    connected = binary_sensor.XSenseMQTTConnectedEntity(coordinator, parent, binary_sensor.MQTTSensor)
    assert connected.available and connected.is_on is True
    parent._set_online(False)
    assert connected.available and connected.is_on is False
    parent._set_online(True)
    assert connected.available and connected.is_on is True


@pytest.mark.parametrize("model", ["SSC0A", "SSC0B"])
@pytest.mark.parametrize("status,available", [(0, False), (11, True), (12, True)])
def test_camera_motion_respects_existing_camera_connectivity_rules(model, status, available):
    coordinator, _, camera, _ = setup(model, standalone=True)
    camera.set_data({"deviceStatus": status, "online": False, "batteryLevel": 75})
    motion = binary_sensor.XSenseBinarySensorEntity(coordinator, camera, BINARY["moved"])
    battery = sensor.XSenseSensorEntity(coordinator, camera, NUMERIC["camera_battery"])
    assert motion.available is available
    assert battery.available and battery.native_value == 75
    camera._set_online(True)
    assert motion.available


def test_standalone_unknown_connection_does_not_present_a_cached_clear_as_current():
    coordinator, _, current, _ = setup("XS01-WX", standalone=True)
    current.online = None
    alarm = binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY["alarm_status"])
    status = sensor.XSenseSensorEntity(coordinator, current, NUMERIC["device_status"])
    assert not alarm.available and not status.available
    current._set_online(True)
    assert alarm.available and status.available


def test_missing_parent_invalidates_safety_states_but_retains_diagnostic_readings():
    coordinator, _, current, parent_id = setup()
    alarm = binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY["alarm_status"], parent_id)
    battery = sensor.XSenseSensorEntity(coordinator, current, NUMERIC["battery"], parent_id)
    coordinator.data["stations"].clear()
    assert not alarm.available
    assert battery.available and battery.native_value == 100


def test_independent_water_and_temperature_clear_during_parent_outage():
    coordinator, parent, current, parent_id = setup("SWS0B")
    current.set_data({"waterAlarmStatus": "1", "tempAlarmStatus": "1"})
    water, temperature = [binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY[key], parent_id)
                          for key in ("water_alarm_status", "temperature_alarm_status")]
    parent._set_online(False)
    current.set_data({"waterAlarmStatus": "0"})
    assert not water.available and not temperature.available
    parent._set_online(True)
    assert water.available and water.is_on is False
    assert temperature.available and temperature.is_on is True
    current.set_data({"tempAlarmStatus": "0"})
    assert temperature.is_on is False


@pytest.mark.parametrize("model", ["XP0A-MR", "SC07-MR"])
@pytest.mark.parametrize("remaining", ["1", "2"])
def test_independent_combo_clear_during_parent_outage(model, remaining):
    coordinator, parent, current, parent_id = setup(model)
    current.set_data({"alarmStatus": "3"})
    smoke, co = [binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY[key], parent_id)
                 for key in ("smoke_alarm_status", "co_alarm_status")]
    assert smoke.is_on is True and co.is_on is True
    parent._set_online(False)
    current.set_data({"alarmStatus": remaining})
    assert not smoke.available and not co.available
    parent._set_online(True)
    assert smoke.available and co.available
    assert smoke.is_on is (remaining == "1")
    assert co.is_on is (remaining == "2")
    current.set_data({"alarmStatus": "0"})
    assert smoke.is_on is False and co.is_on is False
