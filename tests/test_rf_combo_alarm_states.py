"""APK 7657 RF combo alarm channels must work without local discovery."""

from types import SimpleNamespace

import pytest
from custom_components.xsense.python_xsense.device import Device

from custom_components.xsense.binary_sensor import (
    RF_COMBO_ALARM_MODELS,
    XSenseBinarySensorEntity,
    _ALL_SENSORS,
    alarm_status,
)


def channels(device):
    descriptions = {item.key: item for item in _ALL_SENSORS}
    result = []
    for key in ("smoke_alarm_status", "co_alarm_status"):
        description = descriptions[key]
        assert description.exists_fn(device)
        entity = object.__new__(XSenseBinarySensorEntity)
        entity.entity_description = description
        entity._current_entity = lambda: device
        entity._local_state = None
        entity._local_topic = None
        result.append(entity.is_on)
    return tuple(result)


@pytest.mark.parametrize("model", sorted(RF_COMBO_ALARM_MODELS))
@pytest.mark.parametrize("as_text", [False, True])
@pytest.mark.parametrize("sequence,expected", [
    ([0, 1, 3, 2, 0], [(False, False), (True, False), (True, True), (False, True), (False, False)]),
    ([0, 2, 3, 1, 0], [(False, False), (False, True), (True, True), (True, False), (False, False)]),
])
def test_cloud_combo_channels_clear_independently(model, as_text, sequence, expected):
    device = Device(SimpleNamespace(type="SBS50"), deviceType=model, deviceId="child", deviceSn="serial")
    for code, state in zip(sequence, expected, strict=True):
        device.set_data({"status": {"alarmStatus": str(code) if as_text else code, "co": 900}})
        assert device.data["alarmStatus"] is (code != 0)
        assert device.data["alarmStatusCode"] == (str(code) if as_text else code)
        assert channels(device) == state
        assert alarm_status(device) == any(state)


@pytest.mark.parametrize("value", [None, True, False, -1, 4, "unknown", "", [], {}])
def test_unreported_or_invalid_combo_alarm_is_not_a_clear(value):
    device = SimpleNamespace(type="XP0A-MR", data={"alarmStatus": value})
    assert channels(device) == (None, None)


def test_missing_combo_alarm_does_not_infer_state_from_ppm():
    assert channels(SimpleNamespace(type="XP0A-MR", data={"co": 999})) == (None, None)


def test_local_only_does_not_read_cloud_channel_values():
    device = SimpleNamespace(type="XP0A-MR", data={"alarmStatus": 3}, local_mqtt_only=True)
    assert channels(device) == (None, None)


@pytest.mark.parametrize("model", sorted(RF_COMBO_ALARM_MODELS))
@pytest.mark.parametrize("first_clear,remaining", [(1, (True, False)), (2, (False, True))])
def test_cloud_channels_rebuild_from_fresh_reports_after_restart(model, first_clear, remaining):
    previous = Device(SimpleNamespace(type="SBS50"), deviceType=model, deviceId="child", deviceSn="serial")
    previous.set_data({"alarmStatus": 3})
    assert channels(previous) == (True, True)
    restarted = Device(SimpleNamespace(type="SBS50"), deviceType=model, deviceId="child", deviceSn="serial")
    # Do not invent a clear while the new runtime waits for its first report.
    assert channels(restarted) == (None, None)
    restarted.set_data({"status": {"alarmStatus": 3}})
    assert channels(restarted) == (True, True)
    restarted.set_data({"status": {"alarmStatus": first_clear}})
    assert channels(restarted) == remaining
    restarted.set_data({"batInfo": 3})
    assert channels(restarted) == remaining
    restarted.set_data({"status": {"alarmStatus": 0}})
    assert channels(restarted) == (False, False)
