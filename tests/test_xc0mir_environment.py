"""APK 7657 XC0M-iR 104020 chart data and shadow/history ordering."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiohttp
import pytest

from custom_components.xsense.python_xsense.async_xsense import AsyncXSense
from custom_components.xsense.python_xsense import async_xsense as api_module
from custom_components.xsense.python_xsense.environment import latest_environment_samples, sample_time
from custom_components.xsense.python_xsense.exceptions import APIFailure, SessionExpired
from custom_components.xsense.python_xsense.station import Station
from custom_components.xsense.sensor import XSenseSensorEntity, _ALL_SENSORS


def station(model="XC0M-iR"):
    return Station(SimpleNamespace(house_id="house"), stationId="station", stationSn="serial", category=model)


def api():
    result = object.__new__(AsyncXSense)
    result.api_call = AsyncMock()
    return result


def page(time="20261216120000", temp="22.5", humidity="45", **kwargs):
    return {"dataList": {time[:8]: [f"{time[8:]},{temp},{humidity}"]}, "lastTime": time, **kwargs}


def sensor(device, key):
    entity = object.__new__(XSenseSensorEntity)
    entity.entity_description = next(item for item in _ALL_SENSORS if item.key == key)
    entity._current_entity = lambda: device
    return entity


def test_apk_csv_samples_select_latest_per_channel_not_iteration_order():
    samples = latest_environment_samples({
        "20261216": ["120100,0,0,4,0.5", "120000,21,41", "120200,nan,52"],
        "20261215": ["235959,99,99"],
    })
    assert samples == {
        "temperature": (datetime(2026, 12, 16, 12, 1, tzinfo=UTC), 0),
        "humidity": (datetime(2026, 12, 16, 12, 2, tzinfo=UTC), 52),
    }


@pytest.mark.parametrize("data", [None, [], {"20260230": ["120000,20,50"]},
    {"20261216": [None, {}, "120000,20", "120000,nan,inf", "250000,20,50"]},
    {"20261216": "120000,20,50"}, {1: ["120000,20,50"]}])
def test_invalid_history_does_not_invent_zeroes(data):
    assert latest_environment_samples(data) == {}


@pytest.mark.parametrize("value", [None, True, "2026121612000", "20260230120000", "20261216250000"])
def test_history_timestamp_is_strict_utc(value):
    assert sample_time(value) is None


@pytest.mark.asyncio
async def test_poll_retrieves_chart_using_apk_house_station_and_cursor():
    client, device = api(), station()
    client.api_call.return_value = page()
    await client.get_state(device)
    client.api_call.assert_awaited_once_with("104020", houseId="house", stationId="station", lastTime="0")
    assert device.online is None
    assert device.data == {"temperature": 22.5, "humidity": 45}
    for key, value in (("temperature", 22.5), ("humidity", 45)):
        entity = sensor(device, key)
        assert entity.entity_description.exists_fn(device)
        assert entity.native_value == value
        assert entity.extra_state_attributes == {"sample_time": "2026-12-16T12:00:00+00:00", "source": "history"}
    await client.get_state(device)
    assert client.api_call.await_args.kwargs["lastTime"] == "20261216120000"


@pytest.mark.asyncio
async def test_pages_continue_without_reordering_values():
    client, device = api(), station()
    client.api_call.side_effect = [page(nextToken="next"), page("20261215120000", "19", "40")]
    await client.get_state(device)
    assert client.api_call.await_args.kwargs == {"houseId": "house", "stationId": "station", "lastTime": "20261216120000", "nextToken": "next"}
    assert device.data == {"temperature": 22.5, "humidity": 45}


@pytest.mark.asyncio
async def test_server_cursor_pair_is_not_rewritten_during_backfill():
    client, device = api(), station()
    client.api_call.side_effect = [page(nextToken="first"),
        page("20261215120000", "19", "40", nextToken="older"),
        {"dataList": None, "lastTime": "20261214120000"}]
    await client.get_state(device)
    assert client.api_call.await_args_list[2].kwargs == {
        "houseId": "house", "stationId": "station", "lastTime": "20261215120000", "nextToken": "older"
    }
    assert device._environment_history_cursor == ("20261214120000", None)
    assert device.data == {"temperature": 22.5, "humidity": 45}


@pytest.mark.asyncio
@pytest.mark.parametrize("empty", [{"dataList": None}, {}])
async def test_empty_final_page_clears_page_token_without_clearing_readings(empty):
    client, device = api(), station()
    client.api_call.side_effect = [page(nextToken="next"), {**empty, "lastTime": "20261216120000"}]
    await client.get_state(device)
    assert device._environment_history_cursor == ("20261216120000", None)
    assert device.data == {"temperature": 22.5, "humidity": 45}


def test_numeric_shadow_timestamp_does_not_turn_old_data_into_fresh_data():
    device = station()
    device.set_environment_history(latest_environment_samples(page()["dataList"]))
    device.set_data({"status": {"b": 10, "c": 20, "t": 20261215120000, "alarmStatus": "1"}})
    assert device.data["temperature"] == 22.5
    assert device.data["humidity"] == 45
    assert device.data["alarmStatus"] is True


@pytest.mark.asyncio
async def test_numeric_cursor_is_sent_as_apk_string():
    client, device = api(), station()
    client.api_call.return_value = {**page(), "lastTime": 20261216120000}
    await client.get_state(device)
    await client.get_state(device)
    assert client.api_call.await_args.kwargs["lastTime"] == "20261216120000"


@pytest.mark.asyncio
async def test_backfill_is_bounded_and_continues_on_next_poll():
    client, device = api(), station()
    client.api_call.side_effect = [page(f"20261216120{i}00", nextToken=f"page-{i}") for i in range(5)] + [
        {"dataList": {}, "lastTime": "20261216120400"}
    ]
    await client.get_state(device)
    assert client.api_call.await_count == 4
    await client.get_state(device)
    assert client.api_call.await_count == 6
    assert client.api_call.await_args_list[4].kwargs["nextToken"] == "page-3"
    assert device._environment_history_cursor == ("20261216120400", None)


@pytest.mark.asyncio
async def test_newer_shadow_during_request_wins_over_old_history():
    client, device = api(), station()
    device.set_data({"online": True, "alarmStatus": "1", "coPpm": 400})
    async def response(*args, **kwargs):
        device.set_data({"status": {"b": "24", "c": "60", "t": "20261216120100"}})
        return page()
    client.api_call.side_effect = response
    await client.get_state(device)
    assert device.data["temperature"] == 24
    assert device.data["humidity"] == 60
    assert device.data["alarmStatus"] is True
    assert device.data["coPpm"] == 400
    assert device.online is True


def test_stale_shadow_cannot_replace_newer_history_but_can_update_alarm():
    device = station()
    device.set_environment_history(latest_environment_samples(page()["dataList"]))
    device.set_data({"status": {"b": 10, "c": 20, "t": "20261216115900", "alarmStatus": "1"}})
    assert device.data["temperature"] == 22.5
    assert device.data["humidity"] == 45
    assert device.data["alarmStatus"] is True
    device.set_data({"status": {"b": 25, "t": "20261216120100"}})
    device.set_environment_history(latest_environment_samples(page("20261216120030", "23", "50")["dataList"]))
    assert device.data["temperature"] == 25
    assert device.data["humidity"] == 50


def test_equal_timestamp_prefers_shadow_not_history():
    device = station()
    values = latest_environment_samples(page()["dataList"])
    device.set_environment_history(values)
    device.set_data({"b": 24, "c": 60, "t": "20261216120000"})
    device.set_environment_history(values)
    assert device.data["temperature"] == 24
    assert device.data["humidity"] == 60


def test_untimed_live_reading_blocks_older_history_and_missing_values_do_not_advance():
    device = station()
    device.set_data({"temperature": 24})
    device.set_data({"time": "20991216120000", "coPpm": 10})
    device.set_environment_history(latest_environment_samples(page()["dataList"]))
    assert device.data["temperature"] == 24
    assert device.data["humidity"] == 45


@pytest.mark.asyncio
@pytest.mark.parametrize("result", [{}, {"dataList": None}, {"dataList": {}},
    APIFailure("unsupported"), TimeoutError(), aiohttp.ClientConnectionError()])
async def test_optional_history_failure_preserves_alarm_and_readings(result):
    client, device = api(), station()
    device.set_data({"online": True, "alarmStatus": "1", "temperature": 24, "humidity": 50})
    before = device.data.copy()
    if isinstance(result, Exception):
        client.api_call.side_effect = result
    else:
        client.api_call.return_value = result
    await client.get_state(device)
    assert device.data == before
    assert device.online is True


@pytest.mark.asyncio
async def test_session_expiry_is_not_swallowed_as_missing_history():
    client, device = api(), station()
    client.api_call.side_effect = SessionExpired("expired")
    with pytest.raises(SessionExpired):
        await client.get_state(device)


@pytest.mark.asyncio
async def test_other_models_are_not_polled_for_xc0mir_history():
    client = api()
    for model in ("XC0C-iR", "XP0A-iR", "STH0C", "SSC0A"):
        await client.refresh_xc0mir_environment(station(model))
    client.api_call.assert_not_awaited()


def test_restart_waits_for_samples_without_inventing_readings():
    device = station()
    assert not sensor(device, "temperature").entity_description.exists_fn(device)
    device.set_environment_history(latest_environment_samples(page()["dataList"]))
    assert sensor(device, "temperature").native_value == 22.5
    assert station().data == {}


@pytest.mark.asyncio
async def test_failed_page_retries_saved_cursor_without_losing_newer_values():
    client, device = api(), station()
    client.api_call.side_effect = [page(nextToken="next"), TimeoutError()]
    await client.get_state(device)
    assert device._environment_history_cursor == ("20261216120000", "next")
    client.api_call.side_effect = None
    client.api_call.return_value = page("20261216120200", "23", "46")
    await client.get_state(device)
    assert client.api_call.await_args.kwargs["nextToken"] == "next"
    assert device.data == {"temperature": 23, "humidity": 46}


@pytest.mark.asyncio
async def test_repeated_cursor_does_not_spin_or_drop_samples():
    client, device = api(), station()
    client.api_call.return_value = page(nextToken="same")
    await client.get_state(device)
    assert client.api_call.await_count == 2
    assert device.data == {"temperature": 22.5, "humidity": 45}


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [{"lastTime": "bad"}, {"nextToken": {}}, {"lastTime": 123}])
async def test_malformed_cursor_does_not_advance_or_crash(extra):
    client, device = api(), station()
    client.api_call.return_value = page(**extra) if "lastTime" not in extra else {
        **page(), **extra
    }
    await client.get_state(device)
    assert device._environment_history_cursor == ("0", None)


def test_unrelated_sensors_do_not_resolve_device_for_environment_metadata():
    entity = sensor(station(), "battery")
    entity._current_entity = lambda: pytest.fail("Unrelated sensor performed environment lookup")
    assert entity.extra_state_attributes is None
    assert not hasattr(station("SBS50"), "_environment_samples")


@pytest.mark.asyncio
async def test_cancelled_fetch_releases_lock_and_preserves_retry_cursor():
    client, device = api(), station()
    started = asyncio.Event()
    async def waiting(*args, **kwargs):
        started.set()
        await asyncio.Event().wait()
    client.api_call.side_effect = waiting
    task = asyncio.create_task(client.get_state(device))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not device._environment_history_lock.locked()
    assert device._environment_history_cursor == ("0", None)
    client.api_call.side_effect = None
    client.api_call.return_value = page()
    await asyncio.wait_for(client.get_state(device), 1)
    assert device.data["temperature"] == 22.5


@pytest.mark.asyncio
async def test_overlapping_polls_use_updated_cursor_under_lock():
    client, device = api(), station()
    started, release = asyncio.Event(), asyncio.Event()
    calls = []
    async def response(code, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            started.set()
            await release.wait()
        return page()
    client.api_call.side_effect = response
    first = asyncio.create_task(client.get_state(device))
    await started.wait()
    second = asyncio.create_task(client.get_state(device))
    await asyncio.sleep(0)
    assert len(calls) == 1
    release.set()
    await asyncio.wait_for(asyncio.gather(first, second), 1)
    assert calls[1]["lastTime"] == "20261216120000"


@pytest.mark.asyncio
async def test_alarm_and_other_station_updates_continue_during_failed_history():
    client, device, other = api(), station(), station("XP0A-iR")
    async def failing(*args, **kwargs):
        device.set_data({"online": True, "alarmStatus": "1", "coPpm": 400})
        other.set_data({"online": True, "alarmStatus": "1", "coPpm": 300})
        raise TimeoutError()
    client.api_call.side_effect = failing
    await client.get_state(device)
    assert device.online is True and device.data["alarmStatus"] is True
    assert other.online is True and other.data["alarmStatus"] is True
    device.set_data({"alarmStatus": "0", "coPpm": 0})
    other.set_data({"alarmStatus": "0", "coPpm": 0})
    assert device.data["alarmStatus"] is False
    assert other.data["alarmStatus"] is False


def test_invalid_humidity_does_not_discard_valid_temperature_or_clear_old_humidity():
    device = station()
    device.set_environment_history(latest_environment_samples(page()["dataList"]))
    device.set_environment_history(latest_environment_samples(page("20261216120100", "23", "101")["dataList"]))
    assert device.data == {"temperature": 23, "humidity": 45}


@pytest.mark.asyncio
async def test_optional_history_timeout_bounds_backfill_and_recovers(monkeypatch):
    monkeypatch.setattr(api_module, "XC0M_HISTORY_REFRESH_TIMEOUT", 0.01)
    client, device = api(), station()
    calls = 0
    async def stalled_page(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return page(nextToken="continue")
        await asyncio.Event().wait()
    client.api_call.side_effect = stalled_page
    await asyncio.wait_for(client.get_state(device), 1)
    assert not device._environment_history_lock.locked()
    assert device._environment_history_cursor == ("20261216120000", "continue")
    assert device.data == {"temperature": 22.5, "humidity": 45}
    client.api_call.side_effect = None
    client.api_call.return_value = page("20261216120100", "23", "46")
    await client.get_state(device)
    assert client.api_call.await_args.kwargs["nextToken"] == "continue"
    assert device.data == {"temperature": 23, "humidity": 46}
