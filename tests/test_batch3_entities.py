"""Batch 3: alarm panel identity, camera/event availability, MQTT queue,
dynamic device info, blueprint duplication."""

from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from test_audit_repairs import make_coordinator, make_station

from custom_components.xsense import alarm_control_panel as alarm
from custom_components.xsense.camera import CAMERA_DESCRIPTION, XSenseCameraEntity
from custom_components.xsense.entity import _entity_unique_id
from custom_components.xsense.event import (
    MAILBOX_ALARM_DESCRIPTION,
    MOTION_DESCRIPTION,
    XSenseMailboxAlarmEventEntity,
    XSenseMotionEventEntity,
)
from custom_components.xsense.python_xsense.station import Station

ROOT = Path(__file__).resolve().parent.parent


# ---------- Item 1: alarm panel ----------

def _panel_station():
    station = make_station(serial="BASESN", category="SBS50")
    station.house.house_id = "house"
    return station


def test_alarm_panel_new_unique_id_and_device_info():
    station = _panel_station()
    coordinator = make_coordinator(station)
    panel = alarm.XSenseAlarmControlPanel(coordinator, station)
    assert panel.unique_id == _entity_unique_id(station.entity_id, "alarm")
    assert panel.unique_id == "basesn-alarm"
    assert not panel.unique_id.endswith("_alarm")
    info = panel.device_info
    assert info["identifiers"] == {("xsense", station.entity_id)}
    assert info["model"] == "SBS50"
    station.set_data({"sw": "v2.3"})
    assert panel.device_info["sw_version"] == "2.3"


def test_alarm_panel_serial_fallback_lookup():
    station = _panel_station()
    coordinator = make_coordinator(station)
    panel = alarm.XSenseAlarmControlPanel(coordinator, station)
    replacement = make_station(serial="BASESN", category="SBS50")
    replacement.house.house_id = "house"
    replacement.entity_id = "rolled-over-id"
    coordinator.data["stations"] = {"rolled-over-id": replacement}
    assert panel._station is replacement


def test_alarm_panel_availability_matches_children():
    station = _panel_station()
    coordinator = make_coordinator(station)
    panel = alarm.XSenseAlarmControlPanel(coordinator, station)
    # Unknown online state: children are available, so the panel is too.
    assert panel.available
    station._set_online(False)
    assert not panel.available
    station._set_online(True)
    assert panel.available


@pytest.mark.asyncio
async def test_alarm_registry_migration_renames_and_skips_collisions(tmp_path):
    from types import MappingProxyType

    from homeassistant.config_entries import ConfigEntries, ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er
    from homeassistant.loader import async_setup as async_setup_loader

    from custom_components.xsense import _migrate_alarm_panel_unique_ids

    hass = HomeAssistant(str(tmp_path))
    async_setup_loader(hass)
    hass.config_entries = ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    dr.async_setup(hass)
    await dr.async_load(hass)
    await er.async_load(hass)
    devices = dr.async_get(hass)
    entities = er.async_get(hass)
    entry = ConfigEntry(
        version=2, minor_version=1, domain="xsense", title="Account",
        data={}, options={}, source="ignore", unique_id="acct",
        discovery_keys=MappingProxyType({}), subentries_data=[],
    )
    await hass.config_entries.async_add(entry)
    device = devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("xsense", "station-1")}
    )
    old = entities.async_get_or_create(
        "alarm_control_panel", "xsense", "BASESN_alarm",
        config_entry=entry, device_id=device.id,
    )
    # Collision case: a second panel whose new ID already exists.
    device2 = devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("xsense", "station-2")}
    )
    entities.async_get_or_create(
        "alarm_control_panel", "xsense", "station-2-alarm",
        config_entry=entry, device_id=device2.id,
    )
    colliding = entities.async_get_or_create(
        "alarm_control_panel", "xsense", "OTHERSN_alarm",
        config_entry=entry, device_id=device2.id,
    )
    _migrate_alarm_panel_unique_ids(hass, entry)
    renamed = entities.async_get(old.entity_id)
    assert renamed.unique_id == "station-1-alarm"
    assert entities.async_get(colliding.entity_id).unique_id == "OTHERSN_alarm"
    # Idempotent second run.
    _migrate_alarm_panel_unique_ids(hass, entry)
    assert entities.async_get(old.entity_id).unique_id == "station-1-alarm"


# ---------- Item 2: camera / event ----------

def _camera_record(online=True, data=None):
    record = NS(
        type="SSC0A", entity_id="cam-1", sn="CAMSERIAL", name="Cam",
        online=online, data=data or {}, entity_type=None,
    )
    return record


def _camera_coordinator(record):
    coordinator = NS(
        data={"stations": {record.entity_id: record}, "devices": {}},
        last_update_success=True,
        xsense=NS(get_camera_thumbnail=AsyncMock(return_value=None)),
    )
    coordinator.camera_event_snapshot = lambda current: None
    coordinator.async_add_listener = lambda *a, **k: (lambda: None)
    return coordinator


@pytest.mark.asyncio
async def test_offline_camera_unavailable_and_no_stale_image():
    record = _camera_record(online=True)
    coordinator = _camera_coordinator(record)
    cam = XSenseCameraEntity(coordinator, record, CAMERA_DESCRIPTION)
    cam._last_camera_image = b"cached"
    cam._last_camera_image_at = 1000.0
    assert cam.available
    record.online = False
    assert not cam.available
    assert await cam.async_camera_image() is None


@pytest.mark.asyncio
async def test_camera_image_age_bound(monkeypatch):
    from custom_components.xsense import camera as camera_module

    record = _camera_record(online=True)
    coordinator = _camera_coordinator(record)
    coordinator.xsense.get_camera_thumbnail = AsyncMock(return_value=b"fresh")
    cam = XSenseCameraEntity(coordinator, record, CAMERA_DESCRIPTION)
    now = [5000.0]
    monkeypatch.setattr(camera_module, "_time_monotonic", lambda: now[0])
    assert await cam.async_camera_image() == b"fresh"
    assert cam.extra_state_attributes["thumbnail_age_seconds"] == 0
    coordinator.xsense.get_camera_thumbnail = AsyncMock(return_value=None)
    now[0] += 100
    assert await cam.async_camera_image() == b"fresh"  # within bound: cached served
    now[0] += camera_module.CAMERA_SCAN_INTERVAL
    assert await cam.async_camera_image() is None  # stale: not served


def test_camera_status_11_exception_stays_available():
    from custom_components.xsense.python_xsense.entity_map import EntityType

    record = _camera_record(online=False, data={"deviceStatus": 11})
    record.entity_type = EntityType.CAMERA
    coordinator = _camera_coordinator(record)
    cam = XSenseCameraEntity(coordinator, record, CAMERA_DESCRIPTION)
    assert cam.available


def test_event_entity_unavailable_offline():
    record = _camera_record(online=True)
    coordinator = _camera_coordinator(record)
    entity = XSenseMotionEventEntity(coordinator, record, MOTION_DESCRIPTION)
    assert entity.available
    record.online = False
    assert not entity.available


def test_mailbox_event_unavailable_offline():
    house = NS(house_id="house", mqtt_server="fixture", room_name=lambda _: None)
    parent = Station(house, category="SBS50", stationId="parent", stationSn="1234ABCD", onLine=1)
    coordinator = make_coordinator(parent)
    parent.set_devices({"devices": [{"deviceId": "child", "deviceSn": "00000001", "deviceType": "SPL0A"}]})
    child = parent.devices["child"]
    child.entity_type = None
    from custom_components.xsense.python_xsense.entity_map import EntityType
    child.entity_type = EntityType.MAILBOX
    coordinator.data["devices"] = dict(parent.devices)
    entity = XSenseMailboxAlarmEventEntity(coordinator, child, MAILBOX_ALARM_DESCRIPTION, parent.entity_id)
    child._set_online(True)
    assert entity.available
    child._set_online(False)
    assert not entity.available


# ---------- Item 3: MQTT queue + logging ----------

def _mqtt_client_stub():
    from custom_components.xsense.mqtt import XSenseMQTT

    client = XSenseMQTT.__new__(XSenseMQTT)
    from collections import deque
    client._message_queue = deque()
    client._queue_overflow_count = 0
    client._queue_coalesced_count = 0
    client._last_overflow_log_at = None
    client.message_data_stale = False
    client._max_message_queue = 0
    client._reader_callback_count = 0
    client._application_message_count = 0
    client._max_messages_per_read = 0
    client._max_reader_duration = 0.0
    client._max_dispatch_duration = 0.0
    client.on_data = lambda topic, payload: None
    return client


def test_mqtt_queue_bound_coalesce_and_alarm_retention():
    from custom_components.xsense.mqtt import MAX_MESSAGE_QUEUE

    client = _mqtt_client_stub()
    # Coalescing: second shadow update for same topic replaces the first.
    client._enqueue_message("topic/shadow/update", b"one")
    client._enqueue_message("topic/shadow/update", b"two")
    assert len(client._message_queue) == 1
    assert client._message_queue[0][2] == b"two"
    client._message_queue.clear()
    # Fill beyond cap with telemetry, then an alarm must be retained.
    for i in range(MAX_MESSAGE_QUEUE + 50):
        client._enqueue_message(f"topic/telemetry/{i}", b"x")
    assert len(client._message_queue) <= MAX_MESSAGE_QUEUE
    client._enqueue_message("topic/alarm/event", b"alarm-payload")
    topics = [t for _cb, t, _p in client._message_queue]
    assert "topic/alarm/event" in topics
    assert client._queue_overflow_count > 0
    assert client.message_data_stale is True
    assert client.callback_diagnostics["queue_overflow_count"] > 0


def test_mqtt_dispatch_prioritizes_alarm():
    client = _mqtt_client_stub()
    received = []
    client.on_data = lambda topic, payload: received.append(topic)
    client._message_dispatch_idle = None
    client._message_dispatch_stopped = False
    client._message_stopping_drains = 0
    client._message_dispatch_handle = None
    client._max_dispatch_duration = 0.0
    client._message_read_deferred = False
    client._has_buffered_socket_data = lambda: False
    import asyncio as _asyncio
    client.loop = _asyncio.new_event_loop()
    client._enqueue_message("topic/telemetry/1", b"x")
    client._enqueue_message("topic/alarm/event", b"y")
    client._async_dispatch_message()
    assert received == ["topic/alarm/event"]


def test_mqtt_logs_do_not_contain_payload_sentinel(caplog):
    from custom_components.xsense.mqtt import XSenseMQTT, _payload_summary

    client = _mqtt_client_stub()
    sentinel = "SENTINEL-PAYLOAD-VALUE-12345"
    msg = NS(topic="secret/topic/SERIALSENTINEL", payload=f'{{"key": "{sentinel}"}}'.encode())
    text = client._exception_message(lambda msg: None, msg) if False else XSenseMQTT._exception_message(client, lambda m: None, msg)
    assert sentinel not in text
    assert "SERIALSENTINEL" not in text
    keys, size = _payload_summary(msg.payload)
    assert keys == ["key"] and size == len(msg.payload)


# ---------- Item 4: dynamic device info ----------

def test_device_info_reflects_rename_and_firmware_without_recreation():
    station = _panel_station()
    coordinator = make_coordinator(station)
    # Use a plain XSenseEntity probe on the station record.
    from custom_components.xsense.entity import XSenseEntity

    class Probe(XSenseEntity):
        entity_description = NS(key="probe")

    probe = Probe(coordinator, station)
    assert probe.device_info["name"] == station.name
    station.name = "Renamed Base"
    station.set_data({"sw": "v9.9"})
    info = probe.device_info
    assert info["name"] == "Renamed Base"
    assert info["sw_version"] == "9.9"
    assert info["serial_number"] == station.sn
    assert info["model_id"]


# ---------- Item 5: blueprints ----------

def test_duplicated_blueprints_are_byte_identical():
    pairs = [
        "camera_ai_notification.yaml",
        "keypad_code_action.yaml",
        "keypad_code_router.yaml",
    ]
    for name in pairs:
        a = (ROOT / "blueprints/automation/xsense" / name).read_bytes()
        b = (ROOT / "custom_components/xsense/blueprints" / name).read_bytes()
        assert a == b, name


def test_camera_blueprint_fallback_and_event_type_text():
    text = (ROOT / "blueprints/automation/xsense/camera_ai_notification.yaml").read_text()
    assert "Recording is not ready yet" in text
    assert "{{ xsense_event_type }} detected by" in text
    assert "Motion detected by" not in text


def test_keypad_blueprints_warn_about_plaintext_code():
    for name in ("keypad_code_action.yaml", "keypad_code_router.yaml"):
        text = (ROOT / "blueprints/automation/xsense" / name).read_text()
        assert "plain text" in text
        assert "traces" in text
