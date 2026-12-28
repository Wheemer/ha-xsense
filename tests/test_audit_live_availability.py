"""Live cloud readings follow both connectivity layers without losing values."""

import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, PropertyMock, patch

import pytest
from homeassistant import loader
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry, entity_registry
from homeassistant.helpers.entity_component import EntityComponent
from test_offline_alarm_availability import BINARY, NUMERIC, setup

from custom_components.xsense import binary_sensor, sensor
from custom_components.xsense.const import NON_ENTITY_DIAGNOSTIC_BINARY_SENSOR_KEYS
from custom_components.xsense.entity import XSenseEntity


@pytest.mark.parametrize("standalone", [False, True])
@pytest.mark.parametrize("key", [
    "device_status", "temperature", "humidity", "dew_point", "vapor_pressure_deficit",
    "co", "co_level", "co_peak", "radon", "radon_peak", "radon_1_day",
    "radon_7_day", "radon_30_day", "radon_90_day",
])
def test_measurements_recover_cached_values_after_child_and_parent_disconnect(key, standalone):
    coordinator, parent, current, parent_id = setup("XR0A-iR", standalone=standalone)
    current.set_data({"temperature": 21.5, "humidity": 43, "dew_point": 8.4,
                      "vapor_pressure_deficit": 1.1, "coPpm": 2, "coLevel": 1,
                      "coPpmPeak": 8, "longTermValue": 42, "radonPeak": 75,
                      "day1Value": 40, "day7Value": 41, "day30Value": 42, "day90Value": 43})
    subject = sensor.XSenseSensorEntity(coordinator, current, NUMERIC[key], parent_id)
    diagnostics = [sensor.XSenseSensorEntity(coordinator, current, NUMERIC[name], parent_id)
                   for name in ("battery", "wifi_rssi", "wifi_ssid", "ip", "time")]
    saved, identity = subject.native_value, subject.unique_id
    assert saved is not None and subject.available
    assert not subject._mqtt_parent_availability_independent
    for record in (current, parent):
        record._set_online(False)
        assert not subject.available
        assert subject.native_value == saved
        assert all(item.available for item in diagnostics)
        record._set_online(True)
        assert subject.available and subject.native_value == saved
        assert subject.unique_id == identity


@pytest.mark.parametrize("standalone", [False, True])
@pytest.mark.parametrize("key", ["test_active", "camera_sleeping", "charging", "usb_charge", "mailbox_schedule_active"])
def test_live_binary_states_follow_cloud_connectivity(key, standalone):
    coordinator, parent, current, parent_id = setup("SSC0A", standalone=standalone)
    current.set_data({"test": "1", "isCharging": "1", "usbCharge": "1",
                      "deviceStatus": 3, "supportSleep": True, "scheduleStatus": "1"})
    subject = binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY[key], parent_id)
    saved = subject.is_on
    assert saved is True and subject.available
    assert not subject._mqtt_parent_availability_independent
    for record in (current, parent):
        record._set_online(False)
        assert not subject.available and subject.is_on == saved
        record._set_online(True)
        assert subject.available and subject.is_on == saved


def test_non_entity_diagnostics_are_not_added_to_online_gates():
    assert not (set(BINARY) & NON_ENTITY_DIAGNOSTIC_BINARY_SENSOR_KEYS)
    assert not (binary_sensor._ONLINE_STATE_KEYS & NON_ENTITY_DIAGNOSTIC_BINARY_SENSOR_KEYS)


@pytest.mark.asyncio
async def test_station_mqtt_disconnect_updates_live_ha_states_without_hiding_diagnostics(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    loader.async_setup(hass)
    hass.config_entries = SimpleNamespace(async_wait_initialized=AsyncMock())
    device_registry.async_setup(hass)
    await device_registry.async_load(hass)
    await entity_registry.async_load(hass)
    coordinator, parent, current, parent_id = setup()
    current.set_data({"temperature": 21, "humidity": 45, "coPpm": 2, "longTermValue": 42,
                      "test": "1", "isCharging": "1", "usbCharge": "1",
                      "deviceStatus": 3, "supportSleep": True, "scheduleStatus": "1"})
    coordinator.hass = hass
    listeners = []
    coordinator.async_add_listener = lambda callback, *_: (listeners.append(callback) or (lambda: listeners.remove(callback)))
    coordinator.async_update_listeners = lambda: [callback() for callback in tuple(listeners)]
    live = [sensor.XSenseSensorEntity(coordinator, current, NUMERIC[key], parent_id)
            for key in ("temperature", "humidity", "co", "radon")]
    live += [binary_sensor.XSenseBinarySensorEntity(coordinator, current, BINARY[key], parent_id)
             for key in ("test_active", "camera_sleeping", "charging", "usb_charge", "mailbox_schedule_active")]
    diagnostics = [sensor.XSenseSensorEntity(coordinator, current, NUMERIC[key], parent_id)
                   for key in ("battery", "wifi_rssi", "wifi_ssid", "ip", "time")]
    subjects = live + diagnostics
    try:
        with patch.object(XSenseEntity, "device_info", new_callable=PropertyMock, return_value=None):
            for index, item in enumerate(subjects):
                domain = "binary_sensor" if item in live[4:] else "sensor"
                item.entity_id = f"{domain}.audit_live_{index}"
                component = EntityComponent(logging.getLogger(__name__), domain, hass)
                await component.async_add_entities([item])
        saved = {item.entity_id: hass.states.get(item.entity_id).state for item in subjects}
        for online in (False, True):
            coordinator.async_event_received(
                f"$aws/things/{parent.shadow_name}/shadow/name/2nd_mainpage/update",
                json.dumps({"state": {"reported": {"stationSN": parent.sn, "online": int(online)}}}).encode(),
            )
            for item in live:
                assert hass.states.get(item.entity_id).state == (saved[item.entity_id] if online else "unavailable")
            for item in diagnostics:
                assert hass.states.get(item.entity_id).state == saved[item.entity_id]
    finally:
        for item in subjects:
            if item.hass is not None:
                await item.async_remove()
        await hass.async_stop(force=True)
