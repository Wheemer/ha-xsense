"""XR0A-iR hourly backfill, separate from live entities and alarm state."""

import asyncio
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.xsense import history_statistics as history
from custom_components.xsense.python_xsense import async_xsense as api_module
from test_xc0mir_environment import api, page, station

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)


@pytest.fixture
def importer(monkeypatch):
    disk = {}
    class MemoryStore:
        def __init__(self, hass, version, key):
            self.key = key
        async def async_load(self):
            return deepcopy(disk.get(self.key))
        async def async_save(self, data):
            disk[self.key] = deepcopy(data)
    async def executor(func, *args):
        return func(*args)
    monkeypatch.setattr(history, "Store", MemoryStore)
    clock = Mock(wraps=datetime)
    clock.now.return_value = NOW
    monkeypatch.setattr(history, "datetime", clock)
    monkeypatch.setattr(history, "async_get_translations", AsyncMock(return_value={}))
    calls = Mock()
    monkeypatch.setattr(history, "async_add_external_statistics", calls)
    recorder = NS(async_block_till_done=AsyncMock())
    recorder.async_add_executor_job = AsyncMock(return_value={})
    monkeypatch.setattr(history, "get_instance", lambda _: recorder)
    hass = NS(config=NS(language="en"), async_add_executor_job=executor)
    return history.XSenseHistoryStatistics(hass), calls, disk, recorder


def test_utc_hours_invalid_samples_and_no_interpolation():
    rows = {"20261025": ["005900,18,40,37", "010000,20,50,74", "030000,0,0,0",
                         "040000,nan,101,-1", "050000,21,55"],
            "20261024": ["235959,16,35,20"],
            "20260230": ["120000,99,99,99"], "20261227": ["120000,99,99,99"]}
    hours, changed = history.merge_samples({}, rows, NOW)
    values = history.summarize(hours, changed, NOW)
    assert [row["mean"] for row in values["temperature"]] == [16, 18, 20, 0, 21]
    assert [row["mean"] for row in values["radon"]] == [20, 37, 74, 0]
    assert all(row["start"].tzinfo is UTC for row in values["humidity"])
    assert history.statistic_ids("SERIAL") == history.statistic_ids("serial")
    assert history.statistic_ids("other") != history.statistic_ids("serial")


@pytest.mark.asyncio
async def test_overlapping_pages_restart_corrections_and_deduplication(importer):
    sink, calls, disk, _ = importer
    device = station("XR0A-iR")
    await sink.async_import_page(device, {"20261216": ["120000,18,40,37"]})
    calls.reset_mock()
    sink = history.XSenseHistoryStatistics(sink.hass)
    await sink.async_import_page(device, {"20261216": ["123000,22,60,111", "120000,18,40,37"]})
    by_id = {args[1]["statistic_id"]: args[2] for args, _ in calls.call_args_list}
    for key, mean in (("temperature", 20), ("humidity", 50), ("radon", 74)):
        stat = by_id[history.statistic_ids(device.sn)[key]][0]
        assert stat["mean"] == mean
        assert stat["mean_weight"] == 2
    calls.reset_mock()
    await sink.async_import_page(device, {"20261216": ["123000,22,60,111"]})
    calls.assert_not_called()
    await sink.async_import_page(device, {"20261216": ["120000,20,40,37"]})
    assert calls.call_args_list[0].args[2][0]["mean"] == 21
    assert device.data == {}
    assert device.online is None


@pytest.mark.asyncio
async def test_current_hour_waits_until_complete(importer, monkeypatch):
    sink, calls, _, _ = importer
    await sink.async_import_page(station("XR0A-iR"), {"20261226": ["120000,18,40,37"]})
    calls.assert_not_called()
    history.datetime.now.return_value = NOW.replace(hour=13)
    sink = history.XSenseHistoryStatistics(sink.hass)
    await sink.async_import_page(station("XR0A-iR"), {})
    assert calls.call_count == 3


def test_missing_hours_detects_partial_and_stale_recorder_rows():
    hours, changed = history.merge_samples({}, {"20261216": ["120000,18,40,37"]}, NOW)
    expected = history.summarize(hours, changed, NOW)
    ids = history.statistic_ids("serial")
    existing = {ids[key]: [{**row, "start": row["start"].timestamp()} for row in rows]
                for key, rows in expected.items()}
    assert history.missing_hours(expected, existing, ids) == set()
    existing[ids["radon"]] = []
    assert history.missing_hours(expected, existing, ids) == {"20261216120000"}
    existing[ids["radon"]] = [{**expected["radon"][0], "start": expected["radon"][0]["start"].timestamp(), "mean": 99}]
    assert history.missing_hours(expected, existing, ids) == {"20261216120000"}


@pytest.mark.asyncio
async def test_recorder_failure_retries_saved_pending_hours(importer):
    sink, calls, disk, _ = importer
    calls.side_effect = HomeAssistantError("Recorder not ready")
    assert await sink.async_import_page(station("XR0A-iR"), page()["dataList"]) is False
    assert next(iter(disk.values()))["pending"] == ["20261216120000"]
    calls.side_effect = None
    sink = history.XSenseHistoryStatistics(sink.hass)
    assert await sink.async_import_page(station("XR0A-iR"), {}) is True
    assert next(iter(disk.values()))["pending"] == []


@pytest.mark.asyncio
async def test_failed_statistics_page_retries_cursor_without_changing_alarm():
    client, device = api(), station("XR0A-iR")
    device.set_data({"online": True, "alarmStatus": "1", "day1Value": 74})
    client.api_call.return_value = page()
    client.environment_history_callback = AsyncMock(return_value=False)
    await client.get_state(device)
    assert device._environment_history_cursor == ("0", None)
    assert device.data["temperature"] == 22.5
    assert device.data["day1Value"] == 74 and device.data["alarmStatus"] is True
    client.environment_history_callback.return_value = True
    await client.get_state(device)
    assert client.api_call.await_args.kwargs["lastTime"] == "0"
    assert device._environment_history_cursor == ("20261216120000", None)


@pytest.mark.asyncio
async def test_backfilled_pages_cannot_replace_newer_live_readings_or_alarm(importer):
    sink, calls, _, _ = importer
    client, device = api(), station("XR0A-iR")
    device.set_data({"temperature": 30, "humidity": 60, "time": "20261216130000",
                     "alarmStatus": "1", "day1Value": 74})
    client.api_call.return_value = page()
    client.environment_history_callback = sink.async_import_page
    before = dict(device.data)
    await client.get_state(device)
    assert device.data == before
    assert calls.call_args_list[0].args[2][0]["mean"] == 22.5


@pytest.mark.asyncio
async def test_restart_after_partial_channel_import_retries_all_channels(importer):
    sink, calls, disk, _ = importer
    count = 0
    def fail_second(*args):
        nonlocal count
        count += 1
        if count == 2:
            raise HomeAssistantError("interrupted")
    calls.side_effect = fail_second
    assert not await sink.async_import_page(station("XR0A-iR"), {"20261216": ["120000,18,40,37"]})
    assert next(iter(disk.values()))["pending"] == ["20261216120000"]
    calls.reset_mock(side_effect=True)
    sink = history.XSenseHistoryStatistics(sink.hass)
    assert await sink.async_import_page(station("XR0A-iR"), {})
    assert calls.call_count == 3
    assert next(iter(disk.values()))["pending"] == []


@pytest.mark.asyncio
async def test_slow_recorder_cannot_hold_history_lock_or_advance_cursor(importer, monkeypatch):
    sink, calls, _, recorder = importer
    monkeypatch.setattr(api_module, "XC0M_HISTORY_REFRESH_TIMEOUT", 0.01)
    async def stalled():
        await asyncio.Event().wait()
    recorder.async_block_till_done.side_effect = stalled
    client, device = api(), station("XR0A-iR")
    client.environment_history_callback = sink.async_import_page
    client.api_call.return_value = page()
    await asyncio.wait_for(client.get_state(device), 1)
    assert not device._environment_history_lock.locked()
    assert device._environment_history_cursor == ("0", None)
    assert device.data["humidity"] == 45
    recorder.async_block_till_done.side_effect = None
    await client.get_state(device)
    assert device._environment_history_cursor == ("20261216120000", None)


@pytest.mark.asyncio
async def test_only_xr0air_uses_statistics_hook():
    client, device = api(), station("XC0M-iR")
    client.api_call.return_value = page()
    client.environment_history_callback = AsyncMock()
    await client.get_state(device)
    client.environment_history_callback.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("recorder_enabled", [False, True])
async def test_coordinator_attaches_importer_only_when_recorder_is_loaded(importer, monkeypatch, recorder_enabled):
    from custom_components.xsense.coordinator import XSenseDataUpdateCoordinator
    sink, calls, _, _ = importer
    coordinator = object.__new__(XSenseDataUpdateCoordinator)
    coordinator.hass = NS(config=NS(components={"recorder"} if recorder_enabled else set()))
    coordinator.active_intrusion_sensors = {}
    coordinator.xsense = api()
    coordinator.xsense.api_call.return_value = page()
    monkeypatch.setattr(history, "XSenseHistoryStatistics", lambda hass: sink)
    await coordinator._async_refresh_station_state(station("XR0A-iR"))
    assert calls.called is recorder_enabled


@pytest.mark.asyncio
async def test_statistics_use_native_metadata_units_and_home_assistant_language(importer):
    sink, calls, _, _ = importer
    sink.hass.config.language = "de"
    history.async_get_translations.return_value = {
        "component.xsense.entity.sensor.humidity.name": "Luftfeuchtigkeit"}
    await sink.async_import_page(station("XR0A-iR"), {"20261216": ["120000,18,40,37"]})
    metadata = [call.args[1] for call in calls.call_args_list]
    assert metadata[1]["name"].endswith("Luftfeuchtigkeit")
    assert [item["unit_class"] for item in metadata] == ["temperature", "unitless", "radiation_concentration"]
    assert [item["unit_of_measurement"] for item in metadata] == ["°C", "%", "Bq/m³"]
    assert all(item["source"] == "xsense" and item["mean_type"] == history.StatisticMeanType.ARITHMETIC
               and item["has_sum"] is False for item in metadata)


@pytest.mark.asyncio
async def test_failed_sample_cache_save_keeps_page_retryable(importer, monkeypatch):
    sink, calls, disk, _ = importer
    save = history.Store.async_save
    monkeypatch.setattr(history.Store, "async_save", AsyncMock(side_effect=OSError("disk unavailable")))
    assert await sink.async_import_page(station("XR0A-iR"), page()["dataList"]) is False
    assert disk == {}
    calls.assert_not_called()
    monkeypatch.setattr(history.Store, "async_save", save)
    assert await sink.async_import_page(station("XR0A-iR"), page()["dataList"]) is True
    assert calls.call_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("recreated_database", [False, True])
async def test_real_recorder_import_upsert_restart_and_live_state_preservation(tmp_path, monkeypatch, recreated_database):
    from homeassistant.config_entries import ConfigEntries
    from homeassistant.core import HomeAssistant
    from homeassistant.loader import async_setup as setup_loader
    from homeassistant.setup import async_setup_component
    from homeassistant.components.recorder import get_instance
    from homeassistant.helpers.recorder import async_initialize_recorder
    from homeassistant.components.recorder.statistics import statistics_during_period

    monkeypatch.setattr(history, "async_get_translations", AsyncMock(return_value={}))
    (tmp_path / "configuration.yaml").write_text("{}\n")
    hour = (datetime.now(UTC) - timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
    date = hour.strftime("%Y%m%d")
    time = hour.strftime("%H")
    device = station("XR0A-iR")
    ids = history.statistic_ids(device.sn)

    async def start(database="history.db"):
        hass = HomeAssistant(str(tmp_path))
        hass.config.skip_pip = True
        setup_loader(hass)
        async_initialize_recorder(hass)
        hass.config_entries = ConfigEntries(hass, {})
        await hass.config_entries.async_initialize()
        assert await async_setup_component(hass, "recorder", {"recorder": {
            "db_url": f"sqlite:///{tmp_path / database}", "commit_interval": 0,
        }})
        await hass.async_start()
        return hass

    async def read(hass):
        return await get_instance(hass).async_add_executor_job(
            statistics_during_period, hass, hour, hour + timedelta(hours=1),
            set(ids.values()), "hour", None, {"mean", "min", "max"})

    hass = await start()
    try:
        hass.states.async_set("sensor.existing_radon", "74")
        hass.states.async_set("binary_sensor.existing_alarm", "on")
        sink = history.XSenseHistoryStatistics(hass)
        assert await sink.async_import_page(device, {date: [f"{time}0000,18,40,37"]})
        assert await sink.async_import_page(device, {date: [f"{time}3000,22,60,111"]})
        values = await read(hass)
        for key, mean in (("temperature", 20), ("humidity", 50), ("radon", 74)):
            assert len(values[ids[key]]) == 1
            assert values[ids[key]][0]["mean"] == mean
        assert values[ids["radon"]][0]["min"] == 37
        assert values[ids["radon"]][0]["max"] == 111
        assert hass.states.get("sensor.existing_radon").state == "74"
        assert hass.states.get("binary_sensor.existing_alarm").state == "on"
    finally:
        await hass.async_stop(force=True)
    hass = await start("recreated.db" if recreated_database else "history.db")
    try:
        sink = history.XSenseHistoryStatistics(hass)
        assert await sink.async_import_page(device, {date: [f"{time}0000,18,40,37"]})
        assert (await read(hass))[ids["temperature"]][0]["mean"] == 20
        assert await sink.async_import_page(device, {date: [f"{time}0000,20,40,37"]})
        values = await read(hass)
        assert len(values[ids["temperature"]]) == 1
        assert values[ids["temperature"]][0]["mean"] == 21
    finally:
        await hass.async_stop(force=True)
