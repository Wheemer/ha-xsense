"""XS01-M drill contracts traced to APK 7358 AlarmDrillActivity/C3669h."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import yaml
from homeassistant.exceptions import HomeAssistantError

from custom_components.xsense import button
from custom_components.xsense.python_xsense.async_xsense import (
    FIRE_DRILL_DURATIONS,
    AsyncXSense,
)
from custom_components.xsense.python_xsense.device import Device
from custom_components.xsense.python_xsense.exceptions import XSenseError
from custom_components.xsense.python_xsense.station import Station

vol = button.vol


def test_action_ui_lists_exactly_the_apk_durations_and_existing_button_target():
    services = yaml.safe_load((Path(button.__file__).parent / "services.yaml").read_text())
    start = services["start_fire_drill"]
    assert start["target"]["entity"] == {"integration": "xsense", "domain": "button"}
    assert start["fields"]["duration"]["selector"]["select"]["options"] == [
        str(duration) for duration in FIRE_DRILL_DURATIONS
    ]
    assert services["stop_fire_drill"]["target"] == start["target"]


def setup_drill():
    station = Station(SimpleNamespace(mqtt_server="example.invalid", house_id="house-id"),
                      stationId="station-id", stationSn="12345678", category="SBS50")
    station.set_data({"sw": "1.8.7", "isFireDrill": "1", "online": "1"})
    device = Device(station, deviceId="child-id", deviceSn="00000001",
                    deviceType="XS01-M", deviceName="Smoke")
    device.set_data({"online": "1"})
    api = AsyncXSense()
    api.user_id_code = "account-code"
    api.do_thing = AsyncMock(return_value={"accepted": True})
    api.get_station_state = AsyncMock()
    api.get_stations = AsyncMock(return_value={"stations": []})
    return api, station, device


@pytest.mark.asyncio
@pytest.mark.parametrize("duration", FIRE_DRILL_DURATIONS)
@pytest.mark.parametrize("flag", [None, "0", "1"])
async def test_xs01m_device_route_uses_firmware_not_station_list_flag(duration, flag):
    api, station, device = setup_drill()
    station.data["sw"] = "v1.8.7"
    if flag is None:
        station.data.pop("isFireDrill")
    else:
        station.set_data({"isFireDrill": flag})
    # Even a fresh station-list response would omit the field, as in the report.
    api.get_stations.return_value = {"stations": [{"stationSn": station.sn}]}
    await api.request_xs01m_drill(device, duration=duration)
    api.get_stations.assert_not_called()
    api.get_station_state.assert_not_called()
    assert api.do_thing.call_args.args[2]["state"]["desired"]["drillTime"] == str(duration)


@pytest.mark.asyncio
async def test_stop_with_missing_capability_does_not_query_station_list():
    api, station, device = setup_drill()
    station.data.pop("isFireDrill")
    await api.request_xs01m_drill(device, active=False)
    api.get_stations.assert_not_called()
    assert api.do_thing.call_args.args[2]["state"]["desired"]["drill"] == "0"


@pytest.mark.asyncio
@pytest.mark.parametrize("duration", FIRE_DRILL_DURATIONS)
@pytest.mark.parametrize("active", [True, False])
async def test_apk_start_stop_payloads_and_all_six_durations(duration, active):
    api, station, device = setup_drill()
    before = dict(station.data), dict(device.data)
    await api.request_xs01m_drill(device, duration=duration, active=active)
    target, topic, payload = api.do_thing.call_args.args
    assert target is station
    assert topic == "2nd_firedrill"
    desired = payload["state"]["desired"]
    assert desired == {
        "stationSN": station.sn, "deviceSN": station.sn, "shadow": "appFireDrill",
        "userId": "account-code", "time": desired["time"], "drill": "1" if active else "0",
        "drillTime": str(duration), "alarmType": "1", "alarmVol": "75",
        "alarmTone": "1", "location": "17",
    }
    assert len(desired["time"]) == 14 and desired["time"].isdigit()
    reported_time = datetime.strptime(desired["time"], "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    assert abs((datetime.now(UTC) - reported_time).total_seconds()) < 5
    assert (station.data, device.data) == before  # Never infer sounding from HTTP success.


@pytest.mark.asyncio
@pytest.mark.parametrize("duration", [0, 29, 31, 150, 240, 301, True, 60.5, "60", None])
async def test_unadvertised_durations_never_send(duration):
    api, _, device = setup_drill()
    with pytest.raises(XSenseError):
        await api.request_xs01m_drill(device, duration=duration)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("firmware", ["1.4.6", None, "unknown"])
async def test_start_checks_apk_firmware(firmware):
    api, station, device = setup_drill()
    station.data.update(sw=firmware)
    with pytest.raises(XSenseError):
        await api.request_xs01m_drill(device)
    api.do_thing.assert_not_called()
    # Standalone stop must remain possible if capability metadata disappears.
    await api.request_xs01m_drill(device, active=False)
    assert api.do_thing.call_args.args[2]["state"]["desired"]["drill"] == "0"


@pytest.mark.asyncio
@pytest.mark.parametrize("cached", [None, "unknown", "1.4.6"])
async def test_apk_fresh_station_info_recovers_missing_or_stale_firmware(cached):
    api, station, device = setup_drill()
    station.data["sw"] = cached
    api.get_station_state.side_effect = lambda current: current.set_data({"sw": "v1.8.7"})
    await api.request_xs01m_drill(device, duration=120)
    api.get_station_state.assert_awaited_once_with(station)
    assert api.do_thing.call_args.args[2]["state"]["desired"]["drillTime"] == "120"


@pytest.mark.asyncio
async def test_transport_change_during_firmware_refresh_blocks_start():
    api, station, device = setup_drill()
    station.data["sw"] = None
    def refresh(current):
        current.set_data({"sw": "1.8.7"})
        device.local_mqtt_only = True
    api.get_station_state.side_effect = refresh
    with pytest.raises(XSenseError):
        await api.request_xs01m_drill(device)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_failed_firmware_refresh_never_sends_start():
    api, station, device = setup_drill()
    station.data["sw"] = None
    api.get_station_state.side_effect = TimeoutError("station info unavailable")
    with pytest.raises(TimeoutError):
        await api.request_xs01m_drill(device)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_device_route_ignores_station_list_flag_during_firmware_refresh():
    api, station, device = setup_drill()
    station.data["sw"] = None
    api.get_station_state.side_effect = lambda current: current.set_data({
        "sw": "1.8.7", "isFireDrill": "0",
    })
    await api.request_xs01m_drill(device)
    assert api.do_thing.call_args.args[2]["state"]["desired"]["drill"] == "1"


@pytest.mark.asyncio
async def test_known_supported_firmware_and_standalone_stop_do_not_poll():
    api, _, device = setup_drill()
    await api.request_xs01m_drill(device)
    await api.request_xs01m_drill(device, active=False)
    api.get_station_state.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["XS0B-MR", "SSC0A", "XP0A-MR", "XS01-WX"])
async def test_other_models_do_not_acquire_unverified_commands(model):
    api, _, device = setup_drill()
    device.type = model
    with pytest.raises(XSenseError):
        await api.request_xs01m_drill(device)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_local_only_never_uses_cloud_commands():
    api, _, device = setup_drill()
    device.local_mqtt_only = True
    for active in (True, False):
        with pytest.raises(XSenseError):
            await api.request_xs01m_drill(device, active=active)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_existing_button_still_uses_unchanged_30_second_action():
    api, _, device = setup_drill()
    await api.request_xs01m_drill(device, duration=300)
    await api.action(device, "firedrill")
    assert api.do_thing.call_args.args[2]["state"]["desired"]["drillTime"] == "30"


@pytest.mark.asyncio
async def test_concurrent_commands_do_not_mutate_shared_action_definitions():
    api, _, device = setup_drill()
    await asyncio.gather(
        api.request_xs01m_drill(device, duration=60),
        api.request_xs01m_drill(device, duration=300),
        api.request_xs01m_drill(device, active=False),
    )
    sent = [call.args[2]["state"]["desired"] for call in api.do_thing.call_args_list]
    assert [(value["drill"], value["drillTime"]) for value in sent] == [
        ("1", "60"), ("1", "300"), ("0", "30"),
    ]
    assert api.action_definition(device, "firedrill")["data"](device)["drillTime"] == "30"


@pytest.mark.asyncio
async def test_request_errors_propagate_without_an_optimistic_alarm_state():
    api, station, device = setup_drill()
    before = dict(station.data), dict(device.data)
    api.do_thing.side_effect = TimeoutError("cloud unavailable")
    with pytest.raises(TimeoutError):
        await api.request_xs01m_drill(device, duration=60)
    assert (station.data, device.data) == before


def make_button(api, station, device, key="fire_drill"):
    coordinator = SimpleNamespace(
        data={"stations": {station.entity_id: station}, "devices": {device.entity_id: device}},
        last_update_success=True, xsense=api,
    )
    return button.XSenseButtonEntity(
        coordinator, device, next(d for d in button.BUTTONS if d.key == key),
        station_id=station.entity_id,
    )


@pytest.mark.asyncio
async def test_button_entity_actions_keep_identity_and_reject_unavailable_devices():
    api, station, device = setup_drill()
    control = make_button(api, station, device)
    unique_id = control.unique_id
    await control.async_start_fire_drill(180)
    await control.async_stop_fire_drill()
    assert control.unique_id == unique_id
    assert api.do_thing.call_count == 2
    station._set_online(False)
    with pytest.raises(HomeAssistantError):
        await control.async_start_fire_drill(60)
    assert api.do_thing.call_count == 2


@pytest.mark.asyncio
async def test_other_buttons_cannot_be_used_to_trigger_drills():
    api, station, device = setup_drill()
    with pytest.raises(HomeAssistantError):
        await make_button(api, station, device, "test").async_start_fire_drill()
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_service_registration_duration_schema_and_standalone_stop(monkeypatch):
    platform = Mock()
    monkeypatch.setattr(button, "setup_dynamic_entities", Mock())
    token = button.entity_platform.current_platform.set(platform)
    try:
        await button.async_setup_entry(
            SimpleNamespace(data={"xsense": {"entry": SimpleNamespace()}}),
            SimpleNamespace(entry_id="entry"), Mock(),
        )
    finally:
        button.entity_platform.current_platform.reset(token)
    services = {args[0]: (args[1], args[2]) for args, _ in platform.async_register_entity_service.call_args_list}
    schema, method = services["start_fire_drill"]
    assert method == "async_start_fire_drill"
    validate = vol.Schema(schema)
    assert validate({}) == {"duration": 30}
    for duration in FIRE_DRILL_DURATIONS:
        assert validate({"duration": duration}) == {"duration": duration}
        assert validate({"duration": str(duration)}) == {"duration": duration}
    for invalid in [150, 60.5, True, "120.0", "forever"]:
        with pytest.raises(vol.Invalid):
            validate({"duration": invalid})
    assert services["stop_fire_drill"] == ({}, "async_stop_fire_drill")
