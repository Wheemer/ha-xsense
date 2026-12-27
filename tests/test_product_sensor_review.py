"""Cross-path regressions from the final APK sensor audit review."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from test_product_sensor_history import client, station

from custom_components.xsense.python_xsense.device import Device
from custom_components.xsense.python_xsense.environment import (
    latest_environment_samples,
)
from custom_components.xsense.python_xsense.exceptions import SessionExpired


def paired_station():
    parent = station("SBS50")
    parent.house.room_name = lambda _: None
    parent.set_devices({"devices": [
        {"deviceId": "one", "deviceSn": "00000001", "deviceType": "STH0A"},
        {"deviceId": "two", "deviceSn": "00000002", "deviceType": "STH0B"},
    ]})
    api = client()
    api._lastres = NS(status=200)
    api.get_thing = AsyncMock(return_value={"state": {"reported": {"alarmStatus": "1"}}})
    api._get_sbs50_child_info_state = AsyncMock()
    return api, parent


@pytest.mark.asyncio
async def test_station_alarm_is_parsed_before_optional_child_chart():
    api, parent = paired_station()
    original = api.api_call.return_value

    async def chart(*args, **kwargs):
        api.get_thing.assert_awaited_once_with(parent, "2nd_mainpage")
        assert parent.data["alarmStatus"] is True
        return original

    api.api_call.side_effect = chart
    assert await api.get_state(parent) == {"alarmStatus": "1"}
    assert api.api_call.await_count == 2


@pytest.mark.asyncio
async def test_child_history_timeout_has_shared_budget_and_next_poll_reaches_sibling(monkeypatch):
    api, parent = paired_station()
    monkeypatch.setattr("custom_components.xsense.python_xsense.async_xsense.XC0M_HISTORY_REFRESH_TIMEOUT", 0.02)
    calls = []

    async def chart(code, **payload):
        calls.append(payload["deviceId"])
        if payload["deviceId"] == "one":
            await asyncio.Event().wait()
        return {"dataList": {"20261216": ["120000,22,50,11,1.2"]}, "lastTime": "20261216120000"}

    api.api_call.side_effect = chart
    await asyncio.wait_for(api.get_state(parent), 0.5)
    assert calls == ["one"]
    assert parent.data["alarmStatus"] is True
    assert not parent.devices["one"]._environment_history_lock.locked()
    await asyncio.wait_for(api.get_state(parent), 0.5)
    assert calls == ["one", "two", "one"]
    assert parent.devices["two"].data["dew_point"] == 11


@pytest.mark.asyncio
async def test_missing_station_does_not_poll_old_child_inventory():
    api, parent = paired_station()
    api._lastres.status = 404
    assert await api.get_state(parent) is None
    api.api_call.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["STH0A", "STH0B", "STH0C"])
async def test_history_cannot_commit_after_switch_to_local_only(model):
    api = client()
    current = station() if model == "STH0C" else Device(station("SBS50"), deviceId="child", deviceType=model)
    original = api.api_call.return_value

    async def chart(*args, **kwargs):
        current.local_mqtt_only = True
        return original

    api.api_call.side_effect = chart
    await api.refresh_xc0mir_environment(current)
    assert current.data == {}
    assert current._environment_history_cursor == ("0", None)


@pytest.mark.asyncio
async def test_queued_history_request_rechecks_local_only_after_lock():
    api, current = client(), station()
    lock = current._environment_history_lock = asyncio.Lock()
    await lock.acquire()
    task = asyncio.create_task(api.refresh_xc0mir_environment(current))
    await asyncio.sleep(0)
    current.local_mqtt_only = True
    lock.release()
    await asyncio.wait_for(task, 0.5)
    api.api_call.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["STH0A", "STH0B", "STH0C"])
async def test_new_shadow_during_history_request_wins_per_channel_without_hiding_alarm(model):
    api = client()
    current = station() if model == "STH0C" else Device(station("SBS50"), deviceId="child", deviceType=model)
    current.set_data({"online": True, "alarmStatus": "1"})
    original = api.api_call.return_value

    async def chart(*args, **kwargs):
        current.set_data({"temperature": 24, "time": "20261216120100", "alarmStatus": "0"})
        return original

    api.api_call.side_effect = chart
    await api.refresh_xc0mir_environment(current)
    assert current.data["temperature"] == 24
    assert current.data["humidity"] == 50
    assert current.data["dew_point"] == 11
    assert current.data["alarmStatus"] is False and current.online is True
    assert current._environment_samples["temperature"] == (datetime(2026, 12, 16, 12, 1, tzinfo=UTC), "shadow")
    current.set_data({"temperature": 5, "humidity": 10, "time": "20261216115900", "alarmStatus": "1"})
    assert current.data["temperature"] == 24 and current.data["humidity"] == 50
    assert current.data["alarmStatus"] is True


@pytest.mark.parametrize("model", ["STH0A", "STH0B", "STH0C"])
def test_duplicate_history_at_utc_midnight_cannot_overwrite_newer_channel(model):
    current = station() if model == "STH0C" else Device(station("SBS50"), deviceId="child", deviceType=model)
    current.set_environment_history(latest_environment_samples({
        "20261217": ["000000,22,50,11,1.2", "000000,99,99,99,99"],
        "20261216": ["235959,10,20,0,0"],
    }, derived=True))
    current.set_data({"temperature": 24, "time": "20261217000000"})
    current.set_environment_history(latest_environment_samples({"20261217": ["000000,23,51,12,1.3"]}, derived=True))
    assert current.data == {"temperature": 24, "humidity": 50, "dew_point": 11, "vapor_pressure_deficit": 1.2, "time": "20261217000000"}


@pytest.mark.asyncio
async def test_paired_chart_auth_failure_is_not_hidden_as_optional_missing_data():
    api, parent = paired_station()
    api.api_call.side_effect = SessionExpired("expired")
    with pytest.raises(SessionExpired):
        await api.get_state(parent)
    assert parent.data["alarmStatus"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["SSC0A", "SSC0B", "XP0A-MR", "XS01-M", "XC01-M", "STH51"])
async def test_other_devices_never_trigger_new_climate_history(model, monkeypatch):
    api, current = client(), station(model)
    api.refresh_xc0mir_environment = AsyncMock()
    monkeypatch.setattr("custom_components.xsense.python_xsense.async_xsense._station_state_shadow_names", lambda _: ())
    await api.get_state(current)
    api.api_call.assert_not_awaited()
    api.refresh_xc0mir_environment.assert_not_awaited()


@pytest.mark.parametrize("model", ["STH0A", "STH0B"])
def test_local_climate_reading_does_not_inherit_cloud_history_metadata(model):
    from custom_components.xsense.sensor import SENSORS, XSenseSensorEntity

    current = Device(station("SBS50"), deviceId="child", deviceType=model)
    current.set_environment_history(latest_environment_samples({"20261216": ["120000,22,50,11,1.2"]}, derived=True))
    current.local_mqtt_only = True
    entity = object.__new__(XSenseSensorEntity)
    entity.entity_description = next(item for item in SENSORS if item.key == "temperature")
    entity._current_entity = lambda: current
    entity._native_local_only = True
    entity._native_value = lambda: 26
    assert entity.native_value == 26
    assert entity.extra_state_attributes is None
