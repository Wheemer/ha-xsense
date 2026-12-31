"""XR0A-iR chart contract traced to APK 7657 Q5.v and P5.b."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from custom_components.xsense.python_xsense import async_xsense as api_module
from custom_components.xsense.python_xsense.exceptions import APIFailure, SessionExpired
from custom_components.xsense.python_xsense.environment import latest_environment_samples
from test_xc0mir_environment import api, page, sensor, station


@pytest.mark.asyncio
async def test_radon_chart_poll_creates_environment_entities_without_changing_alarm():
    client, device = api(), station("XR0A-iR")
    device.set_data({"online": True, "alarmStatus": "1", "day1Value": 72})
    client.api_call.return_value = page(temp="18.9", humidity="47.9")
    await client.get_state(device)
    client.api_call.assert_awaited_once_with(
        "104026", houseId="house", stationId="station", lastTime="0")
    for key, value in (("temperature", 18.9), ("humidity", 47.9)):
        entity = sensor(device, key)
        assert entity.entity_description.exists_fn(device)
        assert entity.native_value == value
        assert entity.extra_state_attributes["source"] == "history"
    assert device.online is True
    assert device.data["alarmStatus"] is True
    assert device.data["day1Value"] == 72


@pytest.mark.asyncio
async def test_radon_chart_pagination_stale_rows_and_failure_retry():
    client, device = api(), station("XR0A-iR")
    client.api_call.side_effect = [page(nextToken="older"), APIFailure("offline")]
    await client.get_state(device)
    assert device.data["temperature"] == 22.5
    client.api_call = AsyncMock(return_value=page("20261215120000", "10", "20"))
    await client.get_state(device)
    client.api_call.assert_awaited_once_with(
        "104026", houseId="house", stationId="station",
        lastTime="20261216120000", nextToken="older")
    assert device.data["temperature"] == 22.5
    assert device.data["humidity"] == 45


@pytest.mark.asyncio


@pytest.mark.asyncio
async def test_radon_chart_merge_rollups_from_104026():
    client, device = api(), station("XR0A-iR")
    client.api_call.return_value = {
        **page(),
        "day1Value": "88.0",
        "day7Value": "70.0",
        "longTermDay": "30",
    }
    await client.get_state(device)
    assert device.data["day1Value"] == 88.0
    assert device.data["day7Value"] == 70.0
    assert device.data["longTermDay"] == 30
    assert device.data["temperature"] == 22.5

async def test_radon_chart_columns_do_not_overwrite_live_radon_values():
    client, device = api(), station("XR0A-iR")
    device.set_data({"day1Value": 72, "alarmStatus": "1"})
    client.api_call.return_value = {
        "dataList": {"20261216": ["120000,18.9,47.9,999"]},
        "lastTime": "20261216120000",
    }
    await client.get_state(device)
    assert device.data["temperature"] == 18.9
    assert device.data["humidity"] == 47.9
    assert device.data["day1Value"] == 72
    assert device.data["alarmStatus"] is True


def test_radon_environment_ignores_older_history_and_equal_time_history():
    device = station("XR0A-iR")
    device.set_environment_history(latest_environment_samples(page()["dataList"]))
    device.set_data({"temperature": 24, "humidity": 60, "time": "20261216120100"})
    for timestamp in ("20261216120000", "20261216120100"):
        device.set_environment_history(latest_environment_samples(page(timestamp, "10", "20")["dataList"]))
    assert device.data["temperature"] == 24
    assert device.data["humidity"] == 60


@pytest.mark.asyncio
async def test_radon_backfill_is_bounded_and_resumes_without_blocking_shadow():
    client, device = api(), station("XR0A-iR")
    client.api_call.side_effect = [page(nextToken=f"page-{i}") for i in range(4)]
    await client.get_state(device)
    assert client.api_call.await_count == 4
    client.api_call = AsyncMock(return_value=page("20261217120000", "19", "50"))
    await client.get_state(device)
    assert client.api_call.await_args.kwargs["nextToken"] == "page-3"
    assert device.data["temperature"] == 19


@pytest.mark.asyncio
async def test_radon_timeout_keeps_cursor_and_live_alarm_updates(monkeypatch):
    monkeypatch.setattr(api_module, "XC0M_HISTORY_REFRESH_TIMEOUT", 0.01)
    client, device = api(), station("XR0A-iR")
    started = asyncio.Event()
    async def stalled(*args, **kwargs):
        if not started.is_set():
            started.set()
            return page(nextToken="continue")
        device.set_data({"online": True, "day1Value": 90, "alarmStatus": "1"})
        await asyncio.Event().wait()
    client.api_call.side_effect = stalled
    await asyncio.wait_for(client.get_state(device), 1)
    assert not device._environment_history_lock.locked()
    assert device._environment_history_cursor == ("20261216120000", "continue")
    assert device.data["day1Value"] == 90
    assert device.data["alarmStatus"] is True
    assert device.online is True
    client.api_call = AsyncMock(return_value=page("20261217120000", "19", "50"))
    await client.get_state(device)
    assert client.api_call.await_args.kwargs["nextToken"] == "continue"
    assert device.data["temperature"] == 19
    assert device.data["day1Value"] == 90
    assert device.data["alarmStatus"] is True
    device.set_data({"alarmStatus": "0"})
    assert device.data["alarmStatus"] is False


@pytest.mark.asyncio
async def test_radon_cancelled_fetch_releases_lock_and_can_retry():
    client, device = api(), station("XR0A-iR")
    started = asyncio.Event()
    async def stalled(*args, **kwargs):
        started.set()
        await asyncio.Event().wait()
    client.api_call.side_effect = stalled
    task = asyncio.create_task(client.get_state(device))
    await asyncio.wait_for(started.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not device._environment_history_lock.locked()
    assert device._environment_history_cursor == ("0", None)
    client.api_call = AsyncMock(return_value=page())
    await asyncio.wait_for(client.get_state(device), 1)
    assert device.data["humidity"] == 45


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [
    {"lastTime": "invalid"}, {"nextToken": {}}, {"dataList": []},
])
async def test_radon_bad_page_does_not_advance_or_destroy_good_samples(bad):
    client, device = api(), station("XR0A-iR")
    device.set_environment_history(latest_environment_samples(page()["dataList"]))
    client.api_call.return_value = {**page(), **bad}
    await client.get_state(device)
    assert device._environment_history_cursor == ("0", None)
    assert device.data["temperature"] == 22.5
    client.api_call.return_value = page("20261217120000", "19", "50")
    await client.get_state(device)
    assert client.api_call.await_args.kwargs["lastTime"] == "0"
    assert device.data["temperature"] == 19


@pytest.mark.asyncio
async def test_radon_session_expiry_reaches_normal_authentication_recovery():
    client, device = api(), station("XR0A-iR")
    client.api_call.side_effect = SessionExpired("expired")
    with pytest.raises(SessionExpired):
        await client.get_state(device)
    assert not device._environment_history_lock.locked()


@pytest.mark.asyncio
async def test_radon_repeated_cursor_stops_and_empty_final_page_keeps_readings():
    client, device = api(), station("XR0A-iR")
    client.api_call.return_value = page(nextToken="same")
    await client.get_state(device)
    assert client.api_call.await_count == 2
    client.api_call = AsyncMock(return_value={"dataList": None, "lastTime": "20261216120000"})
    await client.get_state(device)
    assert device._environment_history_cursor == ("20261216120000", None)
    assert device.data["humidity"] == 45


def test_radon_restart_backfill_rebuilds_metadata_without_synthesizing_alarm():
    device = station("XR0A-iR")
    assert device.data == {}
    assert device.online is None
    device.set_environment_history(latest_environment_samples(page()["dataList"]))
    assert sensor(device, "temperature").extra_state_attributes == {
        "sample_time": "2026-12-16T12:00:00+00:00", "source": "history"}
    assert device.online is None
    assert "alarmStatus" not in device.data
