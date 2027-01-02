"""Regression coverage for the captured SBS50 XS0B-MR state format."""

import asyncio
import json
import shutil
import socket
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from custom_components.xsense.binary_sensor import (
    SENSORS,
    XSenseBinarySensorEntity,
    _local_xs0b_topic,
)
from custom_components.xsense.entity import XSenseEntity, _serial_identity
from custom_components.xsense.local_transport import (
    CONF_LOCAL_MQTT_ONLY,
    SBS50AlarmDiscovery,
    SBS50LocalOnlyAlarm,
    local_availability_topic,
    local_device_key,
    local_device_record,
    local_state_topic,
    restore_local_devices,
)
from custom_components.xsense.python_xsense.device import Device
from custom_components.xsense.python_xsense.station import Station


def detector(station_sn="1234ABCD", child_sn="00000001", model="XS0B-MR"):
    station = Station(None, category="SBS50", stationSn=station_sn)
    return Device(station, deviceType=model, deviceSn=child_sn, deviceId="cloud-id")


@pytest.mark.parametrize(
    ("key", "suffix", "active", "clear"),
    [
        ("alarm_status", "smokealarm", "Detected", "Cleared"),
        ("is_life_end", "lifeend", "EOL", "Normal"),
    ],
)
async def test_live_packets_update_existing_entity(monkeypatch, key, suffix, active, clear):
    from homeassistant.components import mqtt

    device = detector()
    cloud = SimpleNamespace(state=False)
    entity = object.__new__(XSenseBinarySensorEntity)
    entity.hass = SimpleNamespace(config=SimpleNamespace(components={"mqtt"}))
    entity.entity_description = SimpleNamespace(key=key, value_fn=lambda _: cloud.state)
    entity._current_entity = Mock(return_value=device)
    entity._local_state = entity._local_topic = None
    entity.async_write_ha_state = Mock()
    remove = []
    entity.async_on_remove = remove.append
    monkeypatch.setattr(XSenseEntity, "async_added_to_hass", AsyncMock())
    unsubscribe = Mock()
    subscribe = AsyncMock(return_value=unsubscribe)
    connection = Mock(return_value=Mock())
    monkeypatch.setattr(mqtt, "async_subscribe", subscribe)
    monkeypatch.setattr(mqtt, "async_subscribe_connection_status", connection)
    await entity.async_added_to_hass()
    node = "SBS501234ABCD_00000001"
    topic = f"homeassistant/binary_sensor/{node}/{node}_{suffix}/state"
    subscribe.assert_awaited_once_with(entity.hass, topic, entity._local_message, qos=1)
    assert connection.call_args.args[0] is entity.hass

    def send(status, *, retain=False, received_topic=topic):
        entity._local_message(
            SimpleNamespace(topic=received_topic, retain=retain, payload=status)
        )

    send(f'{{"status":"{active}"}}', retain=True)
    send(f'{{"status":"{active}"}}', received_topic=topic.replace("00000001", "00000002"))
    send(f'{{"status":"{active}"}}', received_topic=topic.replace("1234ABCD", "1234ABCE"))
    send('{"status":"unknown"}')
    send("bad JSON")
    entity.async_write_ha_state.assert_not_called()
    send(f'{{"status":"{active}"}}')
    assert entity.is_on is True
    entity.async_write_ha_state.assert_called_once()
    send(f'{{"status":"{active}"}}')
    entity.async_write_ha_state.assert_called_once()
    cloud.state = True
    send(f'{{"status":"{clear}"}}')
    assert entity.is_on is True
    cloud.state = False
    assert entity.is_on is False
    send(f'{{"status":"{active}"}}')
    entity._local_connection(False)
    assert entity.is_on is False
    remove[0]()
    unsubscribe.assert_called_once()
    send(f'{{"status":"{active}"}}')
    assert entity.is_on is False


def test_topic_does_not_guess_or_subscribe_other_models():
    assert _local_xs0b_topic(detector(model="XS01-WX"), "alarm_status") is None
    assert _local_xs0b_topic(detector(child_sn="1"), "alarm_status") is None
    assert _local_xs0b_topic(detector(station_sn="1234ABC+"), "alarm_status") is None
    assert _local_xs0b_topic(detector(), "battery_end_of_use") is None


@pytest.mark.parametrize("first_clear", ["smoke_alarm_status", "co_alarm_status"])
def test_sc07mr_requires_matching_discovery_and_independent_live_clears(first_clear):
    device = detector(model="SC07-MR")
    alarm = SBS50LocalOnlyAlarm(device, "alarm_status")
    node = alarm.connectivity.node
    configs = {}
    for key, device_class in (
        ("link", "connectivity"), ("smoke_alarm_status", "smoke"),
        ("co_alarm_status", "carbon_monoxide"),
    ):
        topic, config = _discovery_packet(node, "SC07-MR", device_class, key, "Raised", "Ended")
        configs[key] = config
        # Another model's otherwise-identical discovery must not establish a route.
        wrong = config | {"device": {"model": "XP0A-MR", "identifiers": [node]}}
        alarm.update(topic, json.dumps(wrong), retain=True)
        assert alarm.value is None
        alarm.update(topic, json.dumps(config), retain=True)
    alarm.update(configs["link"]["state_topic"], '{"status":"Raised"}', retain=False)
    assert alarm.value is None
    for key in ("smoke_alarm_status", "co_alarm_status"):
        assert _local_xs0b_topic(device, key) is None  # No guessed state topic.
        alarm.update(configs[key]["state_topic"], '{"status":"Raised"}', retain=False)
    assert alarm.value is True
    alarm.update(configs[first_clear]["state_topic"], '{"status":"Ended"}', retain=False)
    assert alarm.value is True
    other = "co_alarm_status" if first_clear == "smoke_alarm_status" else "smoke_alarm_status"
    alarm.update(configs[other]["state_topic"], '{"status":"Ended"}', retain=True)
    assert alarm.value is True
    alarm.update(configs[other]["state_topic"], '{"status":"Ended"}', retain=False)
    assert alarm.value is False


@pytest.mark.parametrize(("code", "expected"), [("0", False), ("1", True), ("2", True), ("3", True)])
def test_sc07mr_cloud_combined_alarm_is_unchanged_without_local_only(monkeypatch, code, expected):
    device = detector(model="SC07-MR")
    device.station.entity_id = "station"
    device.station._set_online(True)
    device._set_online(True)
    device.set_data({"alarmStatus": code})
    coordinator = SimpleNamespace(last_update_success=True, data={
        "stations": {device.station.entity_id: device.station}, "devices": {device.entity_id: device},
    })
    sensor = XSenseBinarySensorEntity(coordinator, device,
        next(desc for desc in SENSORS if desc.key == "alarm_status"), device.station.entity_id)
    assert sensor.is_on is expected
    assert sensor.available
    # APK-coded cloud channels work without local discovery.
    for key in ("smoke_alarm_status", "co_alarm_status"):
        sensor.entity_description = next(desc for desc in SENSORS if desc.key == key)
        expected_codes = {"1", "3"} if key == "smoke_alarm_status" else {"2", "3"}
        assert sensor.is_on is (code in expected_codes)
        assert sensor.available


def _discovery_packet(node, model, device_class, suffix, on, off):
    object_id = f"{node}_{suffix}"
    stem = f"homeassistant/binary_sensor/{node}/{object_id}"
    return stem + "/config", {
        "device_class": device_class,
        "unique_id": object_id,
        "device": {"model": model, "identifiers": [node]},
        "state_topic": stem + "/state",
        "payload_on": on,
        "payload_off": off,
        "value_template": "{{ value_json.status }}",
    }


@pytest.mark.parametrize("bad_field", [
    {"device_class": "smoke"},
    {"device": {"model": "XP0A-MR", "identifiers": ["SBS501234ABCD_00000001"]}},
    {"device": {"model": "XC01-M", "identifiers": ["SBS501234ABCD_00000002"]}},
    {"state_topic": "foreign/alarm/state"},
    {"state_topic": "homeassistant/binary_sensor/SBS501234ABCD_00000001/SBS501234ABCD_00000001_smoke/state"},
    {"unique_id": "some_other_entity"},
    {"payload_off": "Raised"},
    {"value_template": "{{ value_json.other_field }}"},
    {"off_delay": 5},
    {"availability_topic": "other/topic"},
])
def test_discovery_rejects_foreign_or_unsupported_alarm_configs(bad_field):
    discovery = SBS50AlarmDiscovery.for_entity(detector(model="XC01-M"), "alarm_status")
    topic, config = _discovery_packet(
        discovery.node, "XC01-M", "carbon_monoxide", "event", "Raised", "Ended"
    )
    assert discovery.update(topic, json.dumps(config))
    assert discovery.state(config["state_topic"], '{"status":"Raised"}') is True
    assert discovery.state(config["state_topic"], '{"status":"Ended"}') is False
    assert discovery.state(config["state_topic"], '{"status":"Unknown"}') is None
    assert discovery.update(topic, json.dumps(config | bad_field))
    assert discovery.route is None


@pytest.mark.parametrize("interruption", ["none", "newer_live_packet", "disconnect", "offline"])
@pytest.mark.parametrize("first_retained", [True, False])
def test_early_alarm_never_overrides_newer_live_state(interruption, first_retained):
    alarm = SBS50LocalOnlyAlarm(detector(model="XC01-M"), "alarm_status")
    node = alarm.connectivity.node
    alarm_topic, alarm_config = _discovery_packet(node, "XC01-M", "carbon_monoxide", "alarm", "On", "Off")
    connection_topic, connection_config = _discovery_packet(
        node, "XC01-M", "connectivity", "link", "Online", "Offline"
    )
    state_topic = alarm_config["state_topic"]
    connection_state = connection_config["state_topic"]
    alarm.update(connection_topic, json.dumps(connection_config), retain=True)
    alarm.update(connection_state, '{"status":"Online"}', retain=False)
    alarm.update(state_topic, '{"status":"On"}', retain=first_retained)
    assert alarm.value is None
    if interruption == "newer_live_packet":
        alarm.update(state_topic, '{"status":"Off"}', retain=False)
        alarm.update(state_topic, '{"status":"On"}', retain=True)
    elif interruption == "disconnect":
        alarm.reset()
        alarm.update(connection_topic, json.dumps(connection_config), retain=True)
        alarm.update(connection_state, '{"status":"Online"}', retain=False)
    elif interruption == "offline":
        alarm.update(connection_state, '{"status":"Offline"}', retain=False)
        alarm.update(connection_state, '{"status":"Online"}', retain=False)

    alarm.update(alarm_topic, json.dumps(alarm_config), retain=True)
    expected = True if interruption == "none" else None
    assert alarm.value is expected
    alarm.update(state_topic, '{"status":"Off"}', retain=True)
    assert alarm.value is expected
    alarm.update(state_topic, '{"status":"Off"}', retain=False)
    assert alarm.value is False
    alarm.update(state_topic, '{"status":"On"}', retain=True)
    assert alarm.value is False


@pytest.mark.parametrize("live_status", [None, "Online", "Offline"])
def test_early_connectivity_requires_live_evidence(live_status):
    alarm = SBS50LocalOnlyAlarm(detector(model="XC01-M"), "alarm_status")
    node = alarm.connectivity.node
    alarm_topic, alarm_config = _discovery_packet(node, "XC01-M", "carbon_monoxide", "alarm", "On", "Off")
    link_topic, link_config = _discovery_packet(node, "XC01-M", "connectivity", "link", "Online", "Offline")
    alarm.update(alarm_topic, json.dumps(alarm_config), retain=True)
    alarm.update(alarm_config["state_topic"], '{"status":"On"}', retain=False)
    if live_status is not None:
        alarm.update(link_config["state_topic"], json.dumps({"status": live_status}), retain=False)
    alarm.update(link_config["state_topic"], '{"status":"Online"}', retain=True)
    alarm.update(link_topic, json.dumps(link_config), retain=True)
    assert alarm.value is (True if live_status == "Online" else None)
    alarm.update(link_config["state_topic"], '{"status":"Online"}', retain=False)
    assert alarm.value is (None if live_status == "Offline" else True)


async def _exercise_discovered_alarms(hass, entry, port, publisher, remove, monkeypatch, restart_broker, combo_model="XP0A-MR"):
    """Synthetic station discovery and state, through HA MQTT and Mosquitto."""
    from homeassistant.components import mqtt
    from homeassistant.helpers import entity_registry

    updates = asyncio.Queue()
    sensors = {}
    config_topics = {}
    state_topics = {}

    async def publish(topic, payload, *, retain=False):
        process = await asyncio.create_subprocess_exec(
            publisher, "-h", "127.0.0.1", "-p", str(port), "-q", "1",
            *(("-r",) if retain else ()), "-t", topic, "-m", payload,
        )
        assert await process.wait() == 0

    async def wait_for_native_state(label, expected):
        unique_id = config_topics[label][1]["unique_id"]
        async with asyncio.timeout(5):
            while True:
                entity_id = entity_registry.async_get(hass).async_get_entity_id("binary_sensor", "mqtt", unique_id)
                native = hass.states.get(entity_id) if entity_id else None
                if native is not None and native.state == ("on" if expected else "off"):
                    break
                await asyncio.sleep(0.01)

    async def state(label, status, expected):
        async with asyncio.timeout(5):
            while updates.empty():
                await publish(state_topics[label], json.dumps({"status": status}), retain=True)
                await asyncio.sleep(0.05)
        assert updates.get_nowait() == (label, expected)
        await wait_for_native_state(label, expected)

    for label, model, child, key, device_class, on, off in (
        ("co_only", "XC01-M", "00000021", "alarm_status", "carbon_monoxide", "Raised", "Ended"),
        ("smoke", combo_model, "00000022", "smoke_alarm_status", "smoke", "Smoke high", "Cleared"),
        ("co", combo_model, "00000022", "co_alarm_status", "carbon_monoxide", "CO high", "Cleared"),
    ):
        device = detector(child_sn=child, model=model)
        device.station.entity_id = "station"
        device.station._set_online(True)
        device._set_online(True)
        device.set_data({"alarmStatus": False})
        coordinator = SimpleNamespace(last_update_success=True, data={
            "stations": {device.station.entity_id: device.station}, "devices": {device.entity_id: device},
        })
        description = next(desc for desc in SENSORS if desc.key == key)
        assert description.exists_fn(device)
        sensor = XSenseBinarySensorEntity(coordinator, device, description, device.station.entity_id)
        sensor.hass = hass
        sensor.async_on_remove = remove.append
        sensor.async_write_ha_state = (
            lambda name=label, entity=sensor: updates.put_nowait((name, entity.is_on))
        )
        await sensor.async_added_to_hass()
        sensors[label] = sensor
        assert sensor.is_on is (False if label == "co_only" else None)
        node = f"SBS50{device.station.sn}_{child}"
        topic, config = _discovery_packet(node, model, device_class, label, on, off)
        config["name"] = label
        config_topics[label] = topic, config
        state_topics[label] = config["state_topic"]

    await publish(state_topics["smoke"], '{"status":"Smoke high"}')
    for topic, config in config_topics.values():
        await publish(topic, json.dumps(config), retain=True)
    async with asyncio.timeout(5):
        while any(sensor._local_discovery.route is None for sensor in sensors.values()):
            await asyncio.sleep(0.01)
    assert updates.empty()
    await state("co_only", "Raised", True)
    await state("co_only", "Ended", False)
    await state("smoke", "Smoke high", True)
    await state("co", "CO high", True)
    await state("smoke", "Cleared", False)
    assert sensors["co"].is_on is True
    await state("smoke", "Smoke high", True)
    await state("co", "Cleared", False)
    assert sensors["smoke"].is_on is True
    await state("smoke", "Cleared", False)

    # Reconnect the real HA MQTT client while the broker holds stale clears.
    await state("smoke", "Smoke high", True)
    await state("co", "CO high", True)
    assert await hass.config_entries.async_unload(entry.entry_id)
    resets = [await asyncio.wait_for(updates.get(), 5) for _ in sensors]
    assert set(resets) == {("smoke", None), ("co", None), ("co_only", False)}
    assert all(sensor._local_discovery.route is None for sensor in sensors.values())
    await publish(state_topics["smoke"], '{"status":"Cleared"}', retain=True)
    await publish(state_topics["co"], '{"status":"Cleared"}', retain=True)
    await publish(config_topics["co"][0], "", retain=True)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await wait_for_native_state("smoke", False)
    assert sensors["smoke"].is_on is None
    assert sensors["co"].is_on is None
    assert sensors["co"]._local_discovery.route is None
    await state("smoke", "Smoke high", True)
    await publish(state_topics["co"], '{"status":"Cleared"}')
    co_topic, co_config = config_topics["co"]
    await publish(co_topic, json.dumps(co_config), retain=True)
    await wait_for_native_state("co", False)
    assert sensors["co"].is_on is None
    assert sensors["smoke"].is_on is True
    await state("co", "CO high", True)
    await state("smoke", "Cleared", False)
    assert sensors["co"].is_on is True
    await state("co", "Cleared", False)

    # An ambiguous second config invalidates only its own alarm.
    smoke = sensors["smoke"]
    topic, config = _discovery_packet(smoke._local_discovery.node, combo_model, "smoke", "duplicate", "1", "0")
    await publish(topic, json.dumps(config))
    assert await asyncio.wait_for(updates.get(), 5) == ("smoke", None)
    assert sensors["co"].is_on is False
    await publish(topic, "")
    await state("smoke", "Smoke high", True)
    await publish(config_topics["smoke"][0], "", retain=True)
    assert await asyncio.wait_for(updates.get(), 5) == ("smoke", None)
    assert sensors["co"].is_on is False

    # A broker restart exercises automatic reconnect without reloading either entry.
    await state("co", "CO high", True)
    await restart_broker()
    assert await asyncio.wait_for(updates.get(), 5) == ("co", None)
    assert all(sensor._local_discovery.route is None for sensor in sensors.values())
    async with asyncio.timeout(25):
        while not mqtt.is_connected(hass):
            await asyncio.sleep(0.05)
    for topic, config in config_topics.values():
        await publish(topic, json.dumps(config), retain=True)
    async with asyncio.timeout(5):
        while any(sensor._local_discovery.route is None for sensor in sensors.values()):
            await asyncio.sleep(0.01)
    await state("smoke", "Smoke high", True)
    await state("co", "CO high", True)
    await state("co", "Cleared", False)
    assert sensors["smoke"].is_on is True


async def _exercise_local_only_discovered_alarms(hass, entry, port, publisher, remove, combo_model="XP0A-MR"):
    """Restore saved identities against MQTT with no X-Sense cloud session."""
    from homeassistant.core import callback
    from homeassistant.helpers import entity_registry

    models = (detector(child_sn="00000031", model="XC01-M"), detector(child_sn="00000032", model=combo_model))
    for index, device in enumerate(models):
        device.entity_id = f"device-{index}"
    devices = restore_local_devices({
        CONF_LOCAL_MQTT_ONLY: {
            local_device_key(device): local_device_record(device) for device in models
        },
    })
    assert len(devices) == 2
    routes = {}
    configs = {}
    sensors = {}
    updates = []
    deferred_configs = {"xc_co", "xc_connection", "xp_co"}
    seen_before_config = set()
    live_before_config = set()

    def observe_replay(sensor, label, topic):
        handle = sensor._local_discovered_message

        @callback
        def receive(message):
            handle(message)
            if message.topic == topic:
                if message.retain:
                    seen_before_config.add(label)
                else:
                    live_before_config.add(label)

        sensor._local_discovered_message = receive

    async def publish(topic, payload, *, retain=False):
        process = await asyncio.create_subprocess_exec(
            publisher, "-h", "127.0.0.1", "-p", str(port), "-q", "1",
            *(("-r",) if retain else ()), "-t", topic, "-m", json.dumps(payload),
        )
        assert await process.wait() == 0

    async def report(label, status, expected, *, retained=False):
        async with asyncio.timeout(6):
            while True:
                await publish(routes[label], {"status": status}, retain=retained)
                await asyncio.sleep(0.05)
                if all(sensors[key].is_on is value for key, value in expected.items()):
                    break
        assert all(sensors[key].available is (value is not None) for key, value in expected.items())

    async def wait_native(label, state):
        unique_id = configs[label][1]["unique_id"]
        async with asyncio.timeout(6):
            while True:
                entity_id = entity_registry.async_get(hass).async_get_entity_id("binary_sensor", "mqtt", unique_id)
                native = hass.states.get(entity_id) if entity_id else None
                if native is not None and native.state == state:
                    return
                await asyncio.sleep(0.01)

    for label, index, device_class, on, off, retained in (
        ("xc_connection", 0, "connectivity", "Reachable", "Lost", "Reachable"),
        ("xc_co", 0, "carbon_monoxide", "Raised", "Cleared", "Cleared"),
        ("xp_connection", 1, "connectivity", "Reachable", "Lost", "Reachable"),
        ("xp_smoke", 1, "smoke", "Raised", "Cleared", "Cleared"),
        ("xp_co", 1, "carbon_monoxide", "Raised", "Cleared", "Cleared"),
    ):
        device = devices[f"device-{index}"]
        node = f"SBS50{device.station.sn}_{device.sn}"
        config_topic, config = _discovery_packet(node, device.type, device_class, label, on, off)
        configs[label] = config_topic, config
        if label not in deferred_configs:
            await publish(config_topic, config, retain=True)
        routes[label] = config["state_topic"]
        await publish(routes[label], {"status": retained}, retain=True)

    for label, index, key in (
        ("xc_co", 0, "alarm_status"),
        ("xp_combined", 1, "alarm_status"),
        ("xp_smoke", 1, "smoke_alarm_status"),
        ("xp_co", 1, "co_alarm_status"),
    ):
        device = devices[f"device-{index}"]
        assert device.local_mqtt_only and device.data == {}
        sensor = object.__new__(XSenseBinarySensorEntity)
        sensor.hass = hass
        sensor.entity_description = next(desc for desc in SENSORS if desc.key == key)
        sensor._current_entity = Mock(return_value=device)
        sensor._local_only = True
        sensor._local_state = sensor._local_topic = None
        sensor.async_on_remove = remove.append
        sensor.async_write_ha_state = lambda name=label, item=sensor: updates.append((name, item.is_on))
        if label in {"xp_combined", "xp_co", "xc_co"}:
            observe_replay(sensor, label, routes["xp_co" if label == "xp_combined" else label])
        if label == "xc_co":
            observe_replay(sensor, "xc_connection", routes["xc_connection"])
        sensors[label] = sensor
        await sensor.async_added_to_hass()

    async with asyncio.timeout(6):
        while seen_before_config != {"xp_combined", "xp_co", "xc_co", "xc_connection"}:
            await asyncio.sleep(0.01)
    # The station can publish an alarm while HA is already subscribed but
    # before rediscovery supplies this channel's exact state topic.
    await publish(routes["xp_co"], {"status": "Raised"}, retain=True)
    await publish(routes["xc_connection"], {"status": "Reachable"})
    async with asyncio.timeout(6):
        while live_before_config != {"xp_combined", "xp_co", "xc_connection"}:
            await asyncio.sleep(0.01)
    for label in deferred_configs:
        topic, config = configs[label]
        await publish(topic, config, retain=True)
    async with asyncio.timeout(6):
        while not all(
            (discovery := item._local_only_discovery) is not None
            and discovery.connectivity.route is not None
            and all(channel.route is not None for channel in discovery.channels)
            for item in sensors.values()
        ):
            await asyncio.sleep(0.01)
    assert not updates
    assert all(not item.available and item.is_on is None for item in sensors.values())
    await wait_native("xc_co", "off")
    await wait_native("xp_smoke", "off")
    await wait_native("xp_co", "on")

    # Live detector connectivity permits retained evidence of alarm, not clear.
    await report("xp_connection", "Reachable", {"xp_combined": True, "xp_co": True, "xp_smoke": None})
    assert sensors["xc_co"]._local_only_discovery._online
    assert sensors["xc_co"].is_on is None
    assert not sensors["xc_co"].available
    await report("xc_co", "Raised", {"xc_co": True})
    await report("xc_co", "Cleared", {"xc_co": False})
    await report("xp_co", "Cleared", {"xp_combined": None, "xp_smoke": None, "xp_co": False})
    await report("xp_smoke", "Cleared", {"xp_combined": False, "xp_smoke": False, "xp_co": False})

    # A real HA MQTT reconnect must not turn broker-retained clears into new clears.
    await report("xc_co", "Raised", {"xc_co": True})
    await report("xp_smoke", "Raised", {"xp_combined": True, "xp_smoke": True})
    await report("xp_co", "Raised", {"xp_combined": True, "xp_co": True})
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert all(not item.available and item.is_on is None for item in sensors.values())
    for label in ("xc_co", "xp_smoke", "xp_co"):
        await publish(routes[label], {"status": "Cleared"}, retain=True)
    assert await hass.config_entries.async_setup(entry.entry_id)
    for label in ("xc_co", "xp_smoke", "xp_co"):
        await wait_native(label, "off")
    assert all(not item.available and item.is_on is None for item in sensors.values())
    await publish(routes["xp_connection"], {"status": "Reachable"})
    async with asyncio.timeout(6):
        while not sensors["xp_combined"]._local_only_discovery._online:
            await asyncio.sleep(0.01)
    assert not sensors["xp_combined"].available
    await report("xp_co", "Cleared", {"xp_combined": None, "xp_smoke": None, "xp_co": False})
    await report("xp_smoke", "Cleared", {"xp_combined": False, "xp_smoke": False, "xp_co": False})
    await publish(routes["xc_connection"], {"status": "Reachable"})
    async with asyncio.timeout(6):
        while not sensors["xc_co"]._local_only_discovery._online:
            await asyncio.sleep(0.01)
    assert not sensors["xc_co"].available
    await report("xc_co", "Cleared", {"xc_co": False})
    await report("xp_smoke", "Raised", {"xp_combined": True, "xp_smoke": True})
    await report("xp_co", "Raised", {"xp_combined": True, "xp_co": True})
    await report("xp_smoke", "Cleared", {"xp_combined": True, "xp_smoke": False, "xp_co": True})
    await report("xp_co", "Cleared", {"xp_combined": False, "xp_smoke": False, "xp_co": False})
    await report("xp_smoke", "Raised", {"xp_combined": True, "xp_smoke": True})
    await report("xp_co", "Raised", {"xp_combined": True, "xp_co": True})
    await report("xp_co", "Cleared", {"xp_combined": True, "xp_smoke": True, "xp_co": False})
    await report("xp_smoke", "Cleared", {"xp_combined": False, "xp_smoke": False, "xp_co": False})
    await report("xp_connection", "Lost", {"xp_combined": None, "xp_smoke": None, "xp_co": None})
    await publish(routes["xp_smoke"], {"status": "Cleared"})
    await report("xp_connection", "Reachable", {"xp_combined": None, "xp_smoke": None, "xp_co": None})
    await report("xp_co", "Raised", {"xp_combined": True, "xp_smoke": None, "xp_co": True})
    await report("xp_co", "Cleared", {"xp_combined": None, "xp_smoke": None, "xp_co": False})
    await report("xp_smoke", "Cleared", {"xp_combined": False, "xp_smoke": False, "xp_co": False})


@pytest.mark.parametrize("prior_state", [True, False])
def test_local_only_does_not_publish_cached_state_after_route_changes(monkeypatch, prior_state):
    device = detector()
    device.local_mqtt_only = True
    entity = object.__new__(XSenseBinarySensorEntity)
    entity.entity_description = SimpleNamespace(key="alarm_status", value_fn=lambda _: False)
    entity._station_id = "station"
    entity._dev_id = device.entity_id
    entity._entity_serial = device.sn
    entity._physical_identity = _serial_identity(device)
    entity._camera_identity = None
    entity.coordinator = SimpleNamespace(data={"devices": {device.entity_id: device}})
    entity._local_only = True
    entity._local_topic = _local_xs0b_topic(device, "alarm_status")
    entity._local_availability_topic = local_availability_topic(device)
    entity._local_online = True
    entity._local_state = prior_state
    assert entity.is_on is prior_state
    assert entity.available

    station = Station(None, category="SBS10", stationSn=device.station.sn)
    replacement = Device(
        station, deviceType=device.type, deviceSn=device.sn, deviceId=device.entity_id
    )
    replacement.local_mqtt_only = True
    entity.coordinator.data["devices"][device.entity_id] = replacement
    assert entity._current_entity() is replacement
    assert entity.is_on is None
    assert not entity.available

    monkeypatch.setattr(XSenseEntity, "_handle_coordinator_update", Mock())
    entity._handle_coordinator_update()
    entity.coordinator.data["devices"][device.entity_id] = device
    assert entity.is_on is None
    assert not entity.available


@pytest.mark.parametrize("model", ["XS0B-MR", "XS01-M", "XH02-M", "XC01-M"])
def test_only_newer_explicit_cloud_clear_recovers_missed_local_clear(monkeypatch, caplog, model):
    device = detector(model=model)
    entity = object.__new__(XSenseBinarySensorEntity)
    entity.coordinator = SimpleNamespace(last_update_success=True)
    entity.entity_description = next(sensor for sensor in SENSORS if sensor.key == "alarm_status")
    entity._current_entity = Mock(return_value=device)
    entity._local_topic = _local_xs0b_topic(device, "alarm_status")
    if model == "XC01-M":
        discovery = SBS50AlarmDiscovery.for_entity(device, "alarm_status")
        topic, config = _discovery_packet(
            discovery.node, model, "carbon_monoxide", "co", "Detected", "Cleared"
        )
        discovery.update(topic, json.dumps(config))
        entity._local_discovery = discovery
    entity._local_state = None
    entity._local_alarm_at = None
    entity.async_write_ha_state = Mock()
    monkeypatch.setattr(XSenseEntity, "_handle_coordinator_update", Mock())
    caplog.set_level("DEBUG", logger="custom_components.xsense.binary_sensor")

    def report(status):
        device.set_data(status)
        entity._handle_coordinator_update()

    def detect():
        message = SimpleNamespace(
            topic=config["state_topic"] if model == "XC01-M" else entity._local_topic,
            retain=False, payload='{"status":"Detected"}',
        )
        if model == "XC01-M":
            entity._local_discovered_state(message)
        else:
            entity._local_message(message)

    now = datetime.now(UTC).replace(microsecond=0)
    fresh = (now - timedelta(seconds=5)).strftime("%Y%m%d%H%M%S")
    older = (now - timedelta(seconds=20)).strftime("%Y%m%d%H%M%S")
    device.set_data({"status": {"alarmStatus": "0", "time": older}})
    detect()
    entity._local_alarm_at = now - timedelta(seconds=10)
    report({"status": {"alarmStatus": "0", "time": older}})
    assert entity.is_on is True
    report({"status": {"time": fresh}})
    assert entity.is_on is True
    report({"status": {"alarmStatus": "0"}, "time": fresh})
    assert entity.is_on is True
    report({"status": {"alarmStatus": "0", "time": fresh}})
    assert entity.is_on is False
    assert entity._local_alarm_at is None
    detect()
    entity._local_alarm_at = now - timedelta(seconds=10)
    detect()
    report({"status": {"alarmStatus": "0", "time": fresh}})
    assert entity.is_on is True
    assert "newer cloud alarm clear" in caplog.text
    assert device.station.sn not in caplog.text
    assert device.sn not in caplog.text


@pytest.mark.parametrize(
    ("model", "late", "local_only"),
    [
        (model, late, local_only)
        for model in ("XS0B-MR", "XS01-M", "XH02-M")
        for late in (False, True)
        for local_only in (False, True)
    ] + [
        pytest.param(None, False, False, id="station-discovery-independent-clears"),
        pytest.param(None, False, True, id="station-discovery-local-only-cold-start"),
        pytest.param("SC07-MR", False, True, id="sc07mr-discovery-local-only-cold-start"),
        pytest.param("SC07-MR", False, False, id="sc07mr-discovery-independent-clears"),
        pytest.param("native-parity", False, True, id="native-readings-and-controls"),
        pytest.param("XS0F-PMA", False, True, id="xs0fpma-native-alarm"),
        pytest.param("XC0C-MR", False, True, id="xc0cmr-native-alarm"),
    ],
)
async def test_captured_sbs50_topics_through_mosquitto(tmp_path, monkeypatch, model, late, local_only):
    """Use a private broker and HA's actual MQTT subscription path."""
    from homeassistant import auth, config_entries, loader
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers import device_registry, entity_registry
    from homeassistant.setup import async_setup_component

    broker = shutil.which("mosquitto")
    publisher = shutil.which("mosquitto_pub")
    if not broker or not publisher:
        pytest.skip("Mosquitto and mosquitto_pub are required")
    with socket.socket() as sock, socket.socket() as http_sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        http_sock.bind(("127.0.0.1", 0))
        http_port = http_sock.getsockname()[1]
    conf = tmp_path / "broker.conf"
    conf.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\n")
    (tmp_path / "configuration.yaml").write_text("{}\n")
    process = await asyncio.create_subprocess_exec(
        broker, "-c", str(conf), stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )

    async def restart_broker():
        nonlocal process
        process.terminate()
        await process.wait()
        process = await asyncio.create_subprocess_exec(
            broker, "-c", str(conf), stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
    hass = HomeAssistant(str(tmp_path))
    # Replay dependencies are preinstalled; never invoke pip inside the lab.
    hass.config.skip_pip = True
    loader.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    remove = []
    try:
        async with asyncio.timeout(5):
            while True:
                try:
                    _, writer = await asyncio.open_connection("127.0.0.1", port)
                    writer.close()
                    await writer.wait_closed()
                    break
                except ConnectionRefusedError:
                    await asyncio.sleep(0.02)

        await hass.config_entries.async_initialize()
        if hasattr(device_registry, "async_setup"):
            device_registry.async_setup(hass)
        await device_registry.async_load(hass)
        await entity_registry.async_load(hass)
        hass.auth = await auth.auth_manager_from_config(hass, [], [])
        assert await async_setup_component(
            hass, "mqtt", {"http": {"server_host": "127.0.0.1", "server_port": http_port}}
        )
        entry = config_entries.ConfigEntry(
            domain="mqtt", title="Replay broker", source="user",
            version=1, minor_version=1, options={},
            discovery_keys={}, subentries_data=(), unique_id=None,
            data={"broker": "127.0.0.1", "port": port, "protocol": "5",
                  "discovery": model is None or model in {"SC07-MR", "native-parity", "XS0F-PMA", "XC0C-MR"}},
        )
        if not late:
            await hass.config_entries.async_add(entry)
            assert entry.state is config_entries.ConfigEntryState.LOADED
        await hass.async_start()
        monkeypatch.setattr(XSenseEntity, "async_added_to_hass", AsyncMock())
        if model in {"XS0F-PMA", "XC0C-MR"}:
            await _exercise_native_alarm_model(hass, entry, port, publisher, remove, model)
            return
        if model == "native-parity":
            await _exercise_native_readings_and_controls(hass, entry, port, publisher, remove)
            return
        if model is None or model == "SC07-MR":
            if local_only:
                await _exercise_local_only_discovered_alarms(
                    hass, entry, port, publisher, remove,
                    combo_model="SC07-MR" if model == "SC07-MR" else "XP0A-MR",
                )
            else:
                await _exercise_discovered_alarms(
                    hass, entry, port, publisher, remove, monkeypatch, restart_broker,
                    combo_model="SC07-MR" if model == "SC07-MR" else "XP0A-MR",
                )
            return
        entities = {}
        updates = asyncio.Queue()
        heat = model == "XH02-M"
        station_sn, child_sn = ("15298924", "00000009") if heat else ("163988C7", "00000001")
        alarm_suffix = "heatalarm" if heat else "smokealarm"
        node = f"SBS50{station_sn}_{child_sn}"

        async def publish(suffix, status, *, retain=False):
            proc = await asyncio.create_subprocess_exec(
                publisher, "-h", "127.0.0.1", "-p", str(port), "-q", "1",
                *(("-r",) if retain else ()),
                "-t", f"homeassistant/binary_sensor/{node}/{node}_{suffix}/state",
                "-m", f'{{"status":"{status}"}}',
            )
            assert await proc.wait() == 0

        if local_only:
            await publish(alarm_suffix, "Detected", retain=True)
            await publish("online", "Online", retain=True)
        for label, device, key in (
            ("alarm", detector(station_sn, child_sn, model), "alarm_status"),
            ("life", detector(station_sn, child_sn, model), "is_life_end"),
            ("other_child", detector(station_sn, "00000002", model), "alarm_status"),
            ("other_station", detector("163988C8", child_sn, model), "alarm_status"),
            ("camera", detector(station_sn, child_sn, "SSC0A"), "alarm_status"),
            ("combo", detector(station_sn, child_sn, "XP0A-MR"), "alarm_status"),
        ):
            entity = object.__new__(XSenseBinarySensorEntity)
            entity.hass = hass
            device.data["cloud"] = False
            entity.entity_description = SimpleNamespace(
                key=key, value_fn=lambda current: current.data["cloud"]
            )
            entity._current_entity = Mock(return_value=device)
            entity._local_state = entity._local_topic = None
            if local_only and label in {"alarm", "life"}:
                device.local_mqtt_only = entity._local_only = True
            entity.async_on_remove = remove.append
            entity.async_write_ha_state = (
                lambda name=label, sensor=entity: updates.put_nowait((name, sensor.is_on))
            )
            await entity.async_added_to_hass()
            entities[label] = entity
        if late:
            assert entities["alarm"]._local_topic is None
            await hass.config_entries.async_add(entry)
            assert entry.state is config_entries.ConfigEntryState.LOADED
        assert entities["camera"]._local_topic is None
        assert entities["combo"]._local_topic is None
        if heat:
            assert entities["life"]._local_topic is None
        await hass.async_block_till_done()
        # XH02-M topic and state payloads: ioBroker.xsense b65e18d,
        # test/haTopics.test.js. Smoke models use their own alarm topic.
        if not local_only:
            async with asyncio.timeout(5):
                while updates.empty():
                    await publish(alarm_suffix, "Detected")
                    await asyncio.sleep(0.1)
        assert await asyncio.wait_for(updates.get(), 5) == ("alarm", True)
        if local_only:
            assert entities["alarm"].available
            entities["alarm"]._current_entity().data["cloud"] = True
        await publish(alarm_suffix, "Cleared")
        assert await asyncio.wait_for(updates.get(), 5) == ("alarm", False)
        if local_only:
            entities["alarm"]._current_entity().data["cloud"] = False
            await publish("online", "Offline")
            assert await asyncio.wait_for(updates.get(), 5) == ("alarm", None)
            assert not entities["alarm"].available
            await publish("online", "Online")
            await publish(alarm_suffix, "Cleared")
            assert await asyncio.wait_for(updates.get(), 5) == ("alarm", False)
            assert entities["alarm"].available
            if late and model == "XS01-M":
                await publish(alarm_suffix, "Cleared", retain=True)
                await publish("online", "Online", retain=True)
                assert await hass.config_entries.async_reload(entry.entry_id)
                assert await asyncio.wait_for(updates.get(), 8) == ("alarm", None)
                assert await asyncio.wait_for(updates.get(), 8) == ("alarm", False)
                assert entities["alarm"].available
                assert entities["alarm"].is_on is False
                while not updates.empty():
                    updates.get_nowait()
        if not heat:
            await publish("lifeend", "EOL")
            assert await asyncio.wait_for(updates.get(), 5) == ("life", True)
            await publish("lifeend", "Normal")
            assert await asyncio.wait_for(updates.get(), 5) == ("life", False)
        for label in ("other_child", "other_station", "camera", "combo"):
            assert entities[label].is_on is False
        assert all(entity._current_entity().data["cloud"] is False for entity in entities.values())
        assert updates.empty()
        if local_only:
            entities["alarm"]._current_entity().data["cloud"] = True
            process.terminate()
            await process.wait()
            async with asyncio.timeout(5):
                while entities["alarm"].available:
                    await asyncio.sleep(0.02)
            assert entities["alarm"].is_on is None
    finally:
        for unsubscribe in reversed(remove):
            unsubscribe()
        try:
            await hass.async_stop(force=True)
        finally:
            if process.returncode is None:
                process.terminate()
            await process.wait()


async def _exercise_native_alarm_model(hass, entry, port, publisher, remove, model):
    """Synthetic native discovery, not a captured firmware publishing claim."""
    from custom_components.xsense.native_mqtt import NativeMQTTEntity, binding, index, mark_device

    child = detector(model=model)
    node = "SBS501234ABCD_00000001"
    alarm_class = "smoke" if model == "XS0F-PMA" else "carbon_monoxide"

    async def publish(topic, payload, retain=False):
        proc = await asyncio.create_subprocess_exec(
            publisher, "-h", "127.0.0.1", "-p", str(port), "-q", "1",
            *(("-r",) if retain else ()), "-t", topic, "-m", payload,
        )
        assert await proc.wait() == 0

    async def wait_for(predicate):
        async with asyncio.timeout(10):
            while not predicate():
                await asyncio.sleep(0.02)

    # No model-specific topic or command is inferred: HA interprets discovery.
    assert local_device_key(mark_device(hass, child)) is None
    for field, device_class in (("alarm_status", alarm_class), ("connected", "connectivity")):
        config = {
            "name": field, "unique_id": f"{node}_{field}",
            "device_class": device_class, "state_topic": f"contract/{field}",
            "availability_topic": "contract/availability",
            "payload_on": "Raised", "payload_off": "Ended",
            "device": {"identifiers": [node], "model": model},
        }
        await publish(f"homeassistant/binary_sensor/{node}/{field}/config", json.dumps(config), True)
        await wait_for(lambda: index(hass).find(child, "binary_sensor", field) is not None)
        if field == "alarm_status":
            assert local_device_key(mark_device(hass, child)) is None

    assert local_device_key(mark_device(hass, child)) == "1234abcd:00000001"
    assert binding(hass, detector(model=model, child_sn="00000002"), "binary_sensor", "alarm_status") is None
    other_model = "XC0C-MR" if model == "XS0F-PMA" else "XS0F-PMA"
    assert binding(hass, detector(model=other_model), "binary_sensor", "alarm_status") is None
    identity = _serial_identity(child)
    saved = {CONF_LOCAL_MQTT_ONLY: {local_device_key(child): local_device_record(child)}}
    child = next(iter(restore_local_devices(saved).values()))
    assert _serial_identity(child) == identity
    assert child.local_mqtt_only
    assert child.data == {}  # A cold local-only start needs no cloud state.

    mirrors = {}
    for key in ("alarm_status", "connected"):
        entity = object.__new__(XSenseBinarySensorEntity)
        entity.hass = hass
        entity.entity_description = SimpleNamespace(key=key)
        entity._native_local_only = entity._local_only = True
        entity._local_only_discovery = entity._local_topic = entity._local_state = None
        entity._current_entity = lambda: child
        entity.async_write_ha_state = Mock()
        entity.async_on_remove = remove.append
        await NativeMQTTEntity.async_added_to_hass(entity)
        mirrors[key] = entity

    alarm, connected = mirrors["alarm_status"], mirrors["connected"]
    await publish("contract/alarm_status", "Raised", True)
    await publish("contract/connected", "Raised", True)
    assert not alarm.available
    await publish("contract/availability", "online", True)
    await wait_for(lambda: alarm.available and connected.available and alarm.is_on is True)
    await publish("contract/alarm_status", "Ended")
    await wait_for(lambda: alarm.is_on is False)
    await publish("contract/availability", "offline")
    await wait_for(lambda: not alarm.available and not connected.available)
    await publish("contract/availability", "online", True)
    await publish("contract/alarm_status", "Raised", True)
    await wait_for(lambda: alarm.available and alarm.is_on is True)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await wait_for(lambda: alarm.available and alarm.is_on is True)
    await publish("contract/alarm_status", "Ended")
    await wait_for(lambda: alarm.is_on is False)
    assert binding(hass, child, "button", "test") is None
    assert binding(hass, child, "button", "mute") is None


async def _exercise_native_readings_and_controls(hass, entry, port, publisher, remove):
    """Synthetic discovery contracts, interpreted by HA through a real broker."""
    from homeassistant.components import mqtt
    from custom_components.xsense.native_mqtt import binding, index, mark_device
    from custom_components.xsense.sensor import XSenseSensorEntity
    from custom_components.xsense.number import XSenseNumberEntity
    from custom_components.xsense.button import XSenseButtonEntity
    from custom_components.xsense.select import XSenseSelectEntity
    from custom_components.xsense.switch import XSenseSwitchEntity

    device = detector(model="STH0B")
    device.local_mqtt_only = True
    node = "SBS501234ABCD_00000001"

    async def publish(topic, payload, retain=False):
        proc = await asyncio.create_subprocess_exec(
            publisher, "-h", "127.0.0.1", "-p", str(port), "-q", "1",
            *(("-r",) if retain else ()), "-t", topic, "-m", payload,
        )
        assert await proc.wait() == 0

    async def wait_for(predicate):
        async with asyncio.timeout(10):
            while not predicate():
                await asyncio.sleep(0.02)

    mirrors = {}
    for domain, key, name, device_class, unit, value, extra in (
        ("sensor", "temperature", "Temperature", "temperature", "°F", "77", {}),
        ("sensor", "humidity", "Humidity", "humidity", "%", "43", {}),
        ("sensor", "battery", "Battery", "battery", "%", "90", {}),
        ("binary_sensor", "connected", "Connection", "connectivity", None, "ON", {}),
        ("binary_sensor", "battery_low", "Battery", "battery", None, "OFF", {}),
        ("number", "alarm_volume", "Alarm volume", None, "%", "4", {"min": 2, "max": 8, "step": 2}),
        ("select", "alarm_tone", "Alarm tone", None, None, "Chime", {"options": ["Chime", "Siren"]}),
        ("switch", "alarm_enabled", "Alarm enabled", None, None, "OFF", {}),
        ("button", "test", "Test", None, None, None, {}),
        ("button", "mute", "Mute", None, None, None, {}),
    ):
        topic = f"contract/{domain}/{key}"
        config = {"name": name, "unique_id": f"{node}_{domain}_{key}",
                  "device": {"identifiers": [node], "model": "STH0B", "name": "Climate"},
                  "availability_topic": "contract/availability", **extra}
        if domain != "button":
            config["state_topic"] = topic
        if domain in {"button", "number", "select", "switch"}:
            config["command_topic"] = topic + "/set"
        if unit:
            config["unit_of_measurement"] = unit
        if device_class:
            config["device_class"] = device_class
        await publish(f"homeassistant/{domain}/{node}/{domain}_{key}/config", json.dumps(config), True)
        await wait_for(lambda: index(hass).find(device, domain, key) is not None)
        if value is not None:
            await publish(topic, value, True)
        cls = {"sensor": XSenseSensorEntity, "binary_sensor": XSenseBinarySensorEntity,
               "number": XSenseNumberEntity, "select": XSenseSelectEntity,
               "switch": XSenseSwitchEntity, "button": XSenseButtonEntity}[domain]
        entity = object.__new__(cls)
        entity.hass = hass
        entity.entity_description = SimpleNamespace(key=key)
        entity._native_local_only = True
        entity._current_entity = lambda: device
        entity.async_write_ha_state = Mock()
        entity.async_on_remove = remove.append
        # Exercise the shared lifecycle without starting the legacy alarm subscription.
        from custom_components.xsense.native_mqtt import NativeMQTTEntity
        await NativeMQTTEntity.async_added_to_hass(entity)
        mirrors[domain, key] = entity

    await publish("contract/availability", "online", True)
    await wait_for(lambda: all(entity.available for entity in mirrors.values()))
    assert mirrors["sensor", "temperature"].native_value == 25
    assert mirrors["sensor", "humidity"].native_value == 43
    assert mirrors["sensor", "battery"].native_value == 90
    assert mirrors["binary_sensor", "battery_low"].is_on is False
    volume = mirrors["number", "alarm_volume"]
    assert (volume.native_min_value, volume.native_max_value, volume.native_step) == (2, 8, 2)
    assert mirrors["select", "alarm_tone"].options == ["Chime", "Siren"]
    assert mark_device(hass, device).native_mqtt_verified
    assert binding(hass, detector(child_sn="00000002", model="STH0B"), "sensor", "temperature") is None
    assert binding(hass, detector(model="SSC0A"), "sensor", "temperature") is None

    commands = asyncio.Queue()
    from homeassistant.core import callback
    @callback
    def received(msg):
        commands.put_nowait((msg.topic, msg.payload))
    remove.append(await mqtt.async_subscribe(hass, "contract/+/+/set", received, 1))
    await hass.async_block_till_done()
    await publish("contract/probe/ready/set", "ready", True)
    assert await asyncio.wait_for(commands.get(), 5) == ("contract/probe/ready/set", "ready")
    for domain, key, call, payload in (
        ("number", "alarm_volume", lambda e: e.async_set_native_value(6), "6"),
        ("select", "alarm_tone", lambda e: e.async_select_option("Siren"), "Siren"),
        ("switch", "alarm_enabled", lambda e: e.async_turn_on(), "ON"),
        ("switch", "alarm_enabled", lambda e: e.async_turn_off(), "OFF"),
        ("button", "test", lambda e: e.async_press(), "PRESS"),
        ("button", "mute", lambda e: e.async_press(), "PRESS"),
    ):
        await call(mirrors[domain, key])
        async with asyncio.timeout(5):
            actual = await commands.get()
        assert actual == (f"contract/{domain}/{key}/set", payload), (domain, key, actual)
    await publish("contract/sensor/humidity", "48")
    await wait_for(lambda: mirrors["sensor", "humidity"].native_value == 48)
    assert mirrors["sensor", "humidity"].async_write_ha_state.called
    await publish("contract/availability", "offline")
    await wait_for(lambda: all(not entity.available for entity in mirrors.values()))
    from homeassistant.exceptions import HomeAssistantError
    with pytest.raises(HomeAssistantError):
        await mirrors["button", "mute"].async_press()
    await publish("contract/availability", "online")
    await wait_for(lambda: all(entity.available for entity in mirrors.values()))
    assert await hass.config_entries.async_reload(entry.entry_id)
    await wait_for(lambda: all(entity.available for entity in mirrors.values()))
    assert mirrors["sensor", "temperature"].native_value == 25

    duplicate_topic = f"homeassistant/sensor/{node}/duplicate/config"
    await publish(duplicate_topic, json.dumps({
        "name": "Other temperature", "unique_id": "duplicate_temperature",
        "device_class": "temperature", "unit_of_measurement": "°C",
        "state_topic": "contract/duplicate", "device": {
            "identifiers": [node], "model": "STH0B", "name": "Climate",
        },
    }), True)
    await wait_for(lambda: binding(hass, device, "sensor", "temperature") is None)
    assert not mirrors["sensor", "temperature"].available
    await publish(duplicate_topic, "", True)
    await wait_for(lambda: mirrors["sensor", "temperature"].available)


@pytest.mark.parametrize("hub_type", ["SBS50", "SBS0A"])
def test_local_availability_topic_uses_hub_type(hub_type):
    station = Station(None, category=hub_type, stationSn="1234ABCD")
    device = Device(
        station, deviceType="XS0B-MR", deviceSn="00000001", deviceId="cloud-id"
    )
    node = f"{hub_type}1234ABCD_00000001"
    assert local_availability_topic(device) == (
        f"homeassistant/binary_sensor/{node}/{node}_online/state"
    )
    assert local_state_topic(device, "alarm_status") == (
        f"homeassistant/binary_sensor/{node}/{node}_smokealarm/state"
    )
