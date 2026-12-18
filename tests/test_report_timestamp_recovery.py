"""APK main-page timestamps must not become poll receipt timestamps."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from unittest.mock import AsyncMock

from custom_components.xsense.python_xsense.station import Station
from custom_components.xsense.python_xsense.async_xsense import AsyncXSense
from custom_components.xsense.sensor import has_report_time


def station(model):
    return Station(SimpleNamespace(house_id="house"), stationId="station", stationSn="serial", category=model)


@pytest.mark.parametrize("model", ["XS0E-iR", "XC0M-iR"])
def test_report_time_recovers_from_online_time_after_reload(model):
    for _ in range(2):
        device = station(model)
        device.set_data({"onlineTime": "20261216080000", "status": {"alarmStatus": "0"}})
        assert has_report_time(device)
        assert device.data["time"] == "20261216080000"
        assert device.data["alarmStatus"] is False


@pytest.mark.parametrize("model", ["XS0E-iR", "XC0M-iR"])
def test_explicit_timestamp_wins_and_absent_time_is_not_fabricated(model):
    device = station(model)
    device.set_data({"alarmStatus": "0"})
    assert not has_report_time(device)
    device.set_data({"onlineTime": "invalid"})
    assert not has_report_time(device)
    device.set_data({"onlineTime": "20261216080000", "status": {"time": "20261216090000"}})
    assert device.data["time"] == "20261216090000"


def test_unrelated_models_do_not_gain_synthetic_report_time():
    device = station("SBS50")
    device.set_data({"onlineTime": "20261216080000"})
    assert "time" not in device.data


def test_compact_xc0mir_timestamp_wins_over_online_time():
    device = station("XC0M-iR")
    device.set_data({"onlineTime": "20261216080000", "t": "20261216100000", "b": 23, "c": 46})
    assert device.data["time"] == "20261216100000"
    device.set_environment_history({
        "temperature": (datetime(2026, 12, 16, 9, tzinfo=UTC), 22),
        "humidity": (datetime(2026, 12, 16, 9, tzinfo=UTC), 45),
    })
    assert (device.data["temperature"], device.data["humidity"]) == (23, 46)


def test_old_shadow_does_not_block_newer_environment_history():
    device = station("XC0M-iR")
    device.set_data({"online": True, "onlineTime": "20261216080000", "status": {
        "temperature": 21, "humidity": 40, "alarmStatus": "1",
    }})
    timestamp = datetime(2026, 12, 16, 9, tzinfo=UTC)
    device.set_environment_history({"temperature": (timestamp, 22), "humidity": (timestamp, 45)})
    assert device.data["temperature"] == 22
    assert device.data["humidity"] == 45
    device.set_data({"onlineTime": "20261216080000", "temperature": 21, "humidity": 40})
    assert device.data["temperature"] == 22
    assert device.data["humidity"] == 45
    assert device.data["alarmStatus"] is True
    assert device.online is True


@pytest.mark.parametrize("model", ["XS0E-iR", "XC0M-iR"])
def test_report_time_does_not_regress_while_alarm_transitions_still_apply(model):
    device = station(model)
    device.set_data({"time": "20261216100000", "alarmStatus": "0"})
    device.set_data({"onlineTime": "20261216080000", "alarmStatus": "1"})
    assert device.data["time"] == "20261216100000"
    assert device.data["alarmStatus"] is True
    device.set_data({"time": "20261216090000", "alarmStatus": "0"})
    assert device.data["time"] == "20261216100000"
    assert device.data["alarmStatus"] is False


def test_environment_channels_keep_their_own_timestamps():
    device = station("XC0M-iR")
    device.set_data({"time": "20261216100000", "temperature": 23})
    device.set_data({"onlineTime": "20261216090000", "temperature": 21, "humidity": 45})
    assert device.data["temperature"] == 23
    assert device.data["humidity"] == 45
    device.set_environment_history({
        "humidity": (datetime(2026, 12, 16, 9, 30, tzinfo=UTC), 46),
        "temperature": (datetime(2026, 12, 16, 9, 30, tzinfo=UTC), 22),
    })
    assert device.data["temperature"] == 23
    assert device.data["humidity"] == 46


@pytest.mark.asyncio
async def test_actual_history_refresh_recovers_both_channels_and_rejects_older_page():
    device = station("XC0M-iR")
    device.set_data({"onlineTime": "20261216080000", "temperature": 21, "humidity": 40})
    client = object.__new__(AsyncXSense)
    client.api_call = AsyncMock(side_effect=[
        {"dataList": {"20261216": ["090000,22,45"]}, "lastTime": "20261216090000", "nextToken": "older"},
        {"dataList": {"20261216": ["070000,19,35"]}, "lastTime": "20261216070000"},
        {"dataList": {"20261216": ["100000,23,46"]}, "lastTime": "20261216100000"},
    ])
    await client.refresh_xc0mir_environment(device)
    assert (device.data["temperature"], device.data["humidity"]) == (22, 45)
    await client.refresh_xc0mir_environment(device)
    assert (device.data["temperature"], device.data["humidity"]) == (23, 46)
    assert client.api_call.call_args.kwargs["lastTime"] == "20261216070000"
