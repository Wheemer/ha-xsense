"""Alarm Drill Active must follow APK 7657 reports, not capabilities."""

import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

import pytest
from homeassistant import loader
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry, entity_registry
from homeassistant.helpers.entity_component import EntityComponent
from test_audit_repairs import make_coordinator

from custom_components.xsense.binary_sensor import SENSORS, XSenseBinarySensorEntity
from custom_components.xsense.entity import XSenseEntity
from custom_components.xsense.python_xsense.device import Device
from custom_components.xsense.python_xsense.station import Station

DESCRIPTION = next(d for d in SENSORS if d.key == "fire_drill_active")


def make_station(serial="station"):
    return Station(SimpleNamespace(mqtt_server="test"), stationId=serial,
                   stationSn=serial, stationName=serial, category="SBS50")


def report(coordinator, station, drill, *, serial=None, shadow="2nd_firedrillup", suffix="update", desired=False):
    topic = f"$aws/things/{station.shadow_name}/shadow/name/{shadow}/{suffix}"
    payload = {"state": {"desired" if desired else "reported": {
        "stationSN": station.sn if serial is None else serial,
        "drill": drill,
    }}}
    coordinator.async_event_received(topic, json.dumps(payload).encode())


@pytest.mark.parametrize("flag", [None, "0", "1"])
def test_station_starts_unknown_regardless_of_support_flag(flag):
    station = make_station()
    if flag is not None:
        station.set_data({"isFireDrill": flag})
    assert DESCRIPTION.exists_fn(station)
    assert DESCRIPTION.value_fn(station) is None


def test_reported_start_stop_and_metadata_refresh():
    station = make_station()
    coordinator = make_coordinator(station)
    coordinator.async_update_listeners = Mock()
    report(coordinator, station, "1")
    assert DESCRIPTION.value_fn(station) is True
    station.set_data({"isFireDrill": "0"})
    assert DESCRIPTION.value_fn(station) is True
    report(coordinator, station, "0")
    assert DESCRIPTION.value_fn(station) is False
    station.set_data({"isFireDrill": "1"})
    assert DESCRIPTION.value_fn(station) is False
    assert coordinator.async_update_listeners.call_count == 2


@pytest.mark.parametrize("bad", [None, "", "2", "true", True, {}, []])
def test_invalid_report_does_not_invent_or_clear_state(bad):
    station = make_station()
    coordinator = make_coordinator(station)
    report(coordinator, station, bad)
    assert DESCRIPTION.value_fn(station) is None
    report(coordinator, station, "1")
    report(coordinator, station, bad)
    assert DESCRIPTION.value_fn(station) is True


@pytest.mark.parametrize("shadow,suffix,desired", [
    ("2nd_firedrill", "update", False),
    ("2nd_mainpage", "update", False),
    ("2nd_firedrillup", "update/accepted", False),
    ("2nd_firedrillup", "update/documents", False),
    ("2nd_firedrillup", "update", True),
])
def test_only_report_topic_changes_drill_state(shadow, suffix, desired):
    station = make_station()
    coordinator = make_coordinator(station)
    report(coordinator, station, "1", shadow=shadow, suffix=suffix, desired=desired)
    assert DESCRIPTION.value_fn(station) is None


def test_report_cannot_change_another_station_or_child():
    station, other = make_station("first"), make_station("second")
    child = Device(station, deviceType="XS01-M", deviceId="child", deviceSn="child")
    coordinator = make_coordinator(station, other)
    report(coordinator, station, "1", serial=other.sn)
    assert DESCRIPTION.value_fn(station) is None
    assert DESCRIPTION.value_fn(other) is None
    report(coordinator, station, "1")
    assert DESCRIPTION.value_fn(station) is True
    assert DESCRIPTION.value_fn(other) is None
    assert not DESCRIPTION.exists_fn(child)


def test_reload_discards_old_state_and_waits_for_new_report():
    old_station = make_station()
    old = make_coordinator(old_station)
    report(old, old_station, "1")
    assert DESCRIPTION.value_fn(old_station) is True
    old._shutting_down = True
    station = make_station()
    station.set_data({"isFireDrill": "1"})
    fresh = make_coordinator(station)
    assert DESCRIPTION.exists_fn(station)
    assert DESCRIPTION.value_fn(station) is None
    report(old, old_station, "0")
    assert DESCRIPTION.value_fn(old_station) is True
    assert DESCRIPTION.value_fn(station) is None
    report(fresh, station, "0")
    assert DESCRIPTION.value_fn(station) is False


def test_ambiguous_thing_identity_is_not_applied():
    first, second = make_station(), make_station()
    coordinator = make_coordinator(first)
    coordinator.xsense.houses["other"] = SimpleNamespace(stations={second.entity_id: second})
    report(coordinator, first, "1")
    assert DESCRIPTION.value_fn(first) is None
    assert DESCRIPTION.value_fn(second) is None


@pytest.mark.parametrize("serial", [None, ""])
def test_incomplete_station_identity_cannot_match_an_empty_report_serial(serial):
    station = Station(SimpleNamespace(mqtt_server="test"), stationId="incomplete",
                      stationSn=serial, category="SBS50")
    coordinator = make_coordinator(station)
    report(coordinator, station, "1")
    assert DESCRIPTION.value_fn(station) is None


def test_report_topic_is_covered_by_existing_station_subscription():
    from custom_components.xsense.mqtt_support import matcher_for_topic
    from custom_components.xsense.python_xsense.mqtt_helper import MQTTHelper

    station = make_station()
    coordinator = make_coordinator(station)
    helper = SimpleNamespace(house=coordinator.xsense.houses["house"])
    topic = f"$aws/things/{station.shadow_name}/shadow/name/2nd_firedrillup/update"
    assert any(matcher_for_topic(pattern)(topic) for pattern in MQTTHelper.live_update_topics(helper))


@pytest.mark.asyncio
async def test_http_acceptance_never_sets_or_clears_reported_state():
    from test_fire_drill_controls import setup_drill

    api, station, device = setup_drill()
    coordinator = make_coordinator(station)
    await api.request_xs01m_drill(device, duration=120)
    assert DESCRIPTION.value_fn(station) is None
    report(coordinator, station, "1")
    assert DESCRIPTION.value_fn(station) is True
    await api.request_xs01m_drill(device, active=False)
    assert DESCRIPTION.value_fn(station) is True
    report(coordinator, station, "0")
    assert DESCRIPTION.value_fn(station) is False


@pytest.mark.asyncio
async def test_native_ha_states_and_record_replacement_keep_entity_identity(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    loader.async_setup(hass)
    hass.config_entries = SimpleNamespace(async_wait_initialized=AsyncMock())
    device_registry.async_setup(hass)
    await device_registry.async_load(hass)
    await entity_registry.async_load(hass)
    station = make_station()
    station._set_online(True)
    station.set_data({"isFireDrill": "1"})
    coordinator = make_coordinator(station)
    coordinator.hass = hass
    listeners = []
    def listen(callback, *_args):
        listeners.append(callback)
        return lambda: listeners.remove(callback)
    coordinator.async_add_listener = listen
    coordinator.async_update_listeners = lambda: [callback() for callback in tuple(listeners)]
    component = EntityComponent(logging.getLogger(__name__), "binary_sensor", hass)
    entity = XSenseBinarySensorEntity(coordinator, station, DESCRIPTION)
    entity.entity_id = "binary_sensor.audit_drill"
    identity = entity.unique_id
    hass.states.async_set(entity.entity_id, "on")
    try:
        with patch.object(XSenseEntity, "device_info", new_callable=PropertyMock, return_value=None):
            await component.async_add_entities([entity])
        assert hass.states.get(entity.entity_id).state == "unknown"
        report(coordinator, station, "1")
        assert hass.states.get(entity.entity_id).state == "on"
        report(coordinator, station, "0")
        assert hass.states.get(entity.entity_id).state == "off"
        replacement = make_station()
        replacement._set_online(True)
        replacement.set_data({"isFireDrill": "1"})
        coordinator.data["stations"][station.entity_id] = replacement
        coordinator.xsense.houses["house"].stations[station.entity_id] = replacement
        coordinator.async_update_listeners()
        assert entity.unique_id == identity
        assert hass.states.get(entity.entity_id).state == "unknown"
        report(coordinator, replacement, "1")
        assert hass.states.get(entity.entity_id).state == "on"
    finally:
        await entity.async_remove()
        await hass.async_stop(force=True)
