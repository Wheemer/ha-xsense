"""APK 7657 climate chart routes and independently timestamped readings."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.xsense.binary_sensor import SENSORS
from custom_components.xsense.python_xsense.async_xsense import AsyncXSense
from custom_components.xsense.python_xsense.device import Device
from custom_components.xsense.python_xsense.environment import (
    latest_environment_samples,
)
from custom_components.xsense.python_xsense.station import Station
from custom_components.xsense.sensor import _ALL_SENSORS


def station(model="STH0C"):
    return Station(SimpleNamespace(house_id="house"), stationId="parent", stationSn="parent-sn", category=model)


def client():
    api = object.__new__(AsyncXSense)
    api.api_call = AsyncMock(return_value={
        "dataList": {"20261216": ["120000,22,50,11,1.2"]}, "lastTime": "20261216120000",
    })
    return api


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["STH0A", "STH0B", "STH0C"])
async def test_verified_chart_routes_and_readings(model):
    api = client()
    parent = station("SBS50")
    device = station() if model == "STH0C" else Device(parent, deviceId="child", deviceSn="child-sn", deviceType=model)
    await api.refresh_xc0mir_environment(device)
    expected = {"houseId": "house", "stationId": "parent", "lastTime": "0"}
    if model != "STH0C":
        expected["deviceId"] = "child"
    api.api_call.assert_awaited_once_with("104020" if model == "STH0C" else "104013", **expected)
    assert device.data == {"temperature": 22, "humidity": 50, "dew_point": 11, "vapor_pressure_deficit": 1.2}
    assert device.online is None
    for key in device.data:
        description = next(item for item in _ALL_SENSORS if item.key == key)
        assert description.exists_fn(device)
        assert description.value_fn(device) == device.data[key]


@pytest.mark.asyncio
async def test_station_poll_fetches_each_cloud_child_but_not_local_only(monkeypatch):
    api, parent = client(), station("SBS50")
    one = Device(parent, deviceId="one", deviceType="STH0A")
    two = Device(parent, deviceId="two", deviceType="STH0B")
    local = Device(parent, deviceId="local", deviceType="STH0B")
    local.local_mqtt_only = True
    parent.devices = {"one": one, "two": two, "local": local}
    monkeypatch.setattr("custom_components.xsense.python_xsense.async_xsense._station_state_shadow_names", lambda _: ())
    await api.get_state(parent)
    assert [call.kwargs["deviceId"] for call in api.api_call.await_args_list] == ["one", "two"]
    assert one.data == two.data and not local.data
    assert not parent.data


@pytest.mark.parametrize("row", ["120000,22,50", "120000,22,50,,", "120000,22,50,nan,-1"])
def test_missing_or_invalid_derived_columns_never_invent_values(row):
    values = latest_environment_samples({"20261216": [row]}, derived=True)
    assert set(values) == {"temperature", "humidity"}


def test_zero_values_and_independent_timestamps_preserve_alarms():
    device = station()
    device.set_data({"online": True, "alarmStatus": "1"})
    device.set_environment_history(latest_environment_samples({"20261216": ["120100,22,50,0,0"]}, derived=True))
    device.set_environment_history(latest_environment_samples({"20261216": ["120000,20,40,10,2"]}, derived=True))
    assert device.data["dew_point"] == device.data["vapor_pressure_deficit"] == 0
    device.set_data({"temperature": 24, "time": "20261216120200", "alarmStatus": "0"})
    device.set_environment_history(latest_environment_samples({"20261216": ["120130,23,51,1,1"]}, derived=True))
    assert device.data["temperature"] == 24
    assert device.data["humidity"] == 51
    assert device.data["dew_point"] == 1
    assert device.data["alarmStatus"] is False
    assert device.online is True
    assert station().data == {}  # Reload does not invent or retain untimestamped samples.


@pytest.mark.parametrize("model", ["XC0M-iR", "XR0A-iR", "STH51"])
def test_other_history_formats_do_not_gain_derived_sensors(model):
    device = station(model)
    device.set_environment_history(latest_environment_samples({"20261216": ["120000,22,50,100,2"]}, derived=True))
    assert "dew_point" not in device.data and "vapor_pressure_deficit" not in device.data


@pytest.mark.parametrize("raw,expected", [("0", False), (0, False), ("1", True), ("2", True), (None, None), ("", None)])
def test_reported_fault_and_clear_do_not_change_alarm(raw, expected):
    device = station("XS0E-iR")
    description = next(item for item in SENSORS if item.key == "fault_status")
    assert not description.exists_fn(device)
    device.set_data({"alarmStatus": "1", "faultStatus": raw})
    assert description.value_fn(device) is expected
    assert device.data["alarmStatus"] is True


def test_new_sensor_names_exist_in_every_supported_catalog():
    root = Path(__file__).parents[1] / "custom_components/xsense"
    for path in [root / "strings.json", *(root / "translations").glob("*.json")]:
        catalog = json.loads(path.read_text())
        for platform, key in [("sensor", "dew_point"), ("sensor", "vapor_pressure_deficit"), ("binary_sensor", "fault_status")]:
            assert catalog["entity"][platform][key]["name"].strip(), path


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["STH0A", "STH0B", "STH0C"])
async def test_failed_page_resumes_without_clearing_readings_or_alarms(model):
    api, parent = client(), station("SBS50")
    current = station() if model == "STH0C" else Device(parent, deviceId="child", deviceType=model)
    current.set_data({"online": True, "alarmStatus": "1"})
    first = api.api_call.return_value
    api.api_call.side_effect = [{**first, "nextToken": "next"}, TimeoutError()]
    await api.refresh_xc0mir_environment(current)
    assert current._environment_history_cursor == ("20261216120000", "next")
    assert current.data["dew_point"] == 11
    api.api_call.side_effect = None
    api.api_call.return_value = {"dataList": {"20261216": ["120100,23,51,12,1.3"]}, "lastTime": "20261216120100"}
    await api.refresh_xc0mir_environment(current)
    assert api.api_call.await_args.kwargs["nextToken"] == "next"
    assert current.data["dew_point"] == 12
    assert current.data["alarmStatus"] is True and current.online is True


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["STH0A", "STH0B", "STH0C"])
async def test_local_only_history_never_uses_cloud(model):
    api, parent = client(), station("SBS50")
    current = station() if model == "STH0C" else Device(parent, deviceId="child", deviceType=model)
    current.local_mqtt_only = True
    await api.refresh_xc0mir_environment(current)
    api.api_call.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["STH0A", "STH0B", "STH0C"])
async def test_late_history_creates_real_platform_entities_once(model):
    from custom_components.xsense import sensor as platform

    parent = station("SBS50")
    current = station() if model == "STH0C" else Device(parent, deviceId="child", deviceSn="child-sn", deviceType=model)
    children = {} if model == "STH0C" else {"child": current}
    parent.devices = children
    stations = {"parent": current if model == "STH0C" else parent}
    callbacks, added = [], []
    coordinator = SimpleNamespace(
        data={"stations": stations, "devices": children}, xsense=AsyncXSense(),
        last_update_success=True, async_add_listener=lambda cb: callbacks.append(cb) or (lambda: None),
    )
    hass = SimpleNamespace(data={"xsense": {"entry": coordinator}})
    entry = SimpleNamespace(entry_id="entry", async_on_unload=lambda _: None)
    await platform.async_setup_entry(hass, entry, added.extend)
    assert not any(item.entity_description.key in {"dew_point", "vapor_pressure_deficit"} for item in added)
    current.set_environment_history(latest_environment_samples({"20261216": ["120000,22,50,11,1.2"]}, derived=True))
    for _ in range(2):
        for callback in callbacks:
            callback()
    for key, value in [("dew_point", 11), ("vapor_pressure_deficit", 1.2)]:
        matches = [item for item in added if item.entity_description.key == key]
        assert len(matches) == 1
        assert matches[0].native_value == value
        assert matches[0].extra_state_attributes == {"sample_time": "2026-12-16T12:00:00+00:00", "source": "history"}
