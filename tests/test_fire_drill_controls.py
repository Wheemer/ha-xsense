"""Station drill contracts traced to APK 7657 AlarmDrillActivity/C3669h."""

import asyncio
import json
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
    assert start["fields"]["alarm_type"]["selector"]["select"]["options"] == ["smoke", "co", "gas"]


def test_drill_mode_labels_and_fields_exist_in_all_home_assistant_languages():
    root = Path(button.__file__).parent
    for path in [root / "strings.json", *sorted((root / "translations").glob("*.json"))]:
        data = json.loads(path.read_text())
        options = data["selector"]["drill_alarm_type"]["options"]
        assert set(options) == {"smoke", "co", "gas"}
        assert all(isinstance(value, str) and value.strip() for value in options.values())
        for service in ("start_fire_drill", "stop_fire_drill"):
            assert data["services"][service]["fields"]["alarm_type"]["name"].strip()
            assert "XS01-M" not in data["services"][service]["description"]


APK_SMOKE_MODELS = (
    "XS01-M", "XS0D-MR", "SD11-MR", "SD19-MN", "XS0AD-MN", "XS0X-MN",
    "SK0Z-3S", "LP/N-SA-0B", "XS0B-MR", "XP02S-MR", "XS0F-PMA", "XH02-M",
)
APK_CO_MODELS = ("XC01-M", "XC0C-MR", "XC0M-MR")
APK_COMBO_MODELS = (
    "XP0A-MR", "CB0T-3B", "LP/R-SCA(VL)-0G", "XP0H-MR", "SC01-MN",
    "CB0Z-3S", "LP/N-SCA-0A", "SC01-MR", "XP0P-MR", "SC07-MR",
)
APK_STATION_MODELS = APK_SMOKE_MODELS + APK_CO_MODELS + APK_COMBO_MODELS
APK_WIFI_SMOKE_MODELS = ("XS0R-iA", "XS0AA-iA", "XS0AB-iA", "XS0AE-iA")
APK_WIFI_COMBO_MODELS = ("SC07-iA", "XP0J-iA", "XP0S-iA", "XP0T-iA", "XP0V-iA", "XP0W-iA")


def test_every_mapped_drill_model_has_matching_parameterized_controls_and_route():
    from custom_components.xsense.python_xsense import async_xsense, entity_map

    station_models = set(APK_STATION_MODELS)
    wifi_models = set(APK_WIFI_SMOKE_MODELS + APK_WIFI_COMBO_MODELS) | {"XCG0A-iA"}
    mapped = {model for model, definition in entity_map.entities.items()
              if any(action.get("shadow") == "appFireDrill" for action in definition.get("actions", []))}
    assert len(station_models | wifi_models) == 36
    assert mapped == station_models | wifi_models
    assert async_xsense.STATION_DRILL_MODELS == station_models
    assert async_xsense.WIFI_DRILL_MODELS == entity_map._WIFI_FIRE_DRILL_TYPES == wifi_models


def setup_drill(model="XS01-M", station_type="SBS50"):
    station = Station(SimpleNamespace(mqtt_server="example.invalid", house_id="house-id"),
                      stationId="station-id", stationSn="12345678", category=station_type)
    station.set_data({"sw": "1.8.7", "isFireDrill": "1", "online": "1"})
    device = Device(station, deviceId="child-id", deviceSn="00000001",
                    deviceType=model, deviceName="Smoke")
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
    await api.request_fire_drill(device, duration=duration)
    api.get_stations.assert_not_called()
    api.get_station_state.assert_not_called()
    assert api.do_thing.call_args.args[2]["state"]["desired"]["drillTime"] == str(duration)


@pytest.mark.asyncio
async def test_stop_with_missing_capability_does_not_query_station_list():
    api, station, device = setup_drill()
    station.data.pop("isFireDrill")
    await api.request_fire_drill(device, active=False)
    api.get_stations.assert_not_called()
    assert api.do_thing.call_args.args[2]["state"]["desired"]["drill"] == "0"


@pytest.mark.asyncio
@pytest.mark.parametrize("duration", FIRE_DRILL_DURATIONS)
@pytest.mark.parametrize("active", [True, False])
@pytest.mark.parametrize("model", APK_STATION_MODELS)
@pytest.mark.parametrize("station_type", ["SBS50", "SBS0A"])
async def test_apk_start_stop_payloads_and_all_six_durations(duration, active, model, station_type):
    api, station, device = setup_drill(model, station_type)
    station.data["sw"] = "1.4.7" if station_type == "SBS50" else "1.0.0"
    before = dict(station.data), dict(device.data)
    await api.request_fire_drill(device, duration=duration, active=active)
    target, topic, payload = api.do_thing.call_args.args
    assert target is station
    assert topic == "2nd_firedrill"
    desired = payload["state"]["desired"]
    assert desired == {
        "stationSN": station.sn, "deviceSN": station.sn, "shadow": "appFireDrill",
        "userId": "account-code", "time": desired["time"], "drill": "1" if active else "0",
        "drillTime": str(duration), "alarmType": "2" if model in APK_CO_MODELS else "1", "alarmVol": "75",
        "alarmTone": "1", "location": "17",
    }
    assert len(desired["time"]) == 14 and desired["time"].isdigit()
    reported_time = datetime.strptime(desired["time"], "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    assert abs((datetime.now(UTC) - reported_time).total_seconds()) < 5
    assert (station.data, device.data) == before  # Never infer sounding from HTTP success.
    api.get_station_state.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("duration", [0, 29, 31, 150, 240, 301, True, 60.5, "60", None])
async def test_unadvertised_durations_never_send(duration):
    api, _, device = setup_drill()
    with pytest.raises(XSenseError):
        await api.request_fire_drill(device, duration=duration)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("firmware", ["1.4.6", None, "unknown"])
async def test_start_checks_apk_firmware(firmware):
    api, station, device = setup_drill()
    station.data.update(sw=firmware)
    with pytest.raises(XSenseError):
        await api.request_fire_drill(device)
    api.do_thing.assert_not_called()
    # Standalone stop must remain possible if capability metadata disappears.
    await api.request_fire_drill(device, active=False)
    assert api.do_thing.call_args.args[2]["state"]["desired"]["drill"] == "0"


@pytest.mark.asyncio
@pytest.mark.parametrize("cached", [None, "unknown", "1.4.6"])
async def test_apk_fresh_station_info_recovers_missing_or_stale_firmware(cached):
    api, station, device = setup_drill()
    station.data["sw"] = cached
    api.get_station_state.side_effect = lambda current: current.set_data({"sw": "v1.8.7"})
    await api.request_fire_drill(device, duration=120)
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
        await api.request_fire_drill(device)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_failed_firmware_refresh_never_sends_start():
    api, station, device = setup_drill()
    station.data["sw"] = None
    api.get_station_state.side_effect = TimeoutError("station info unavailable")
    with pytest.raises(TimeoutError):
        await api.request_fire_drill(device)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_device_route_ignores_station_list_flag_during_firmware_refresh():
    api, station, device = setup_drill()
    station.data["sw"] = None
    api.get_station_state.side_effect = lambda current: current.set_data({
        "sw": "1.8.7", "isFireDrill": "0",
    })
    await api.request_fire_drill(device)
    assert api.do_thing.call_args.args[2]["state"]["desired"]["drill"] == "1"


@pytest.mark.asyncio
async def test_known_supported_firmware_and_standalone_stop_do_not_poll():
    api, _, device = setup_drill()
    await api.request_fire_drill(device)
    await api.request_fire_drill(device, active=False)
    api.get_station_state.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["SSC0A", "XS01-WX", "STH51", "unknown"])
async def test_other_models_do_not_acquire_unverified_commands(model):
    api, _, device = setup_drill()
    device.type = model
    with pytest.raises(XSenseError):
        await api.request_fire_drill(device)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_local_only_never_uses_cloud_commands():
    api, _, device = setup_drill()
    device.local_mqtt_only = True
    for active in (True, False):
        with pytest.raises(XSenseError):
            await api.request_fire_drill(device, active=active)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_existing_button_still_uses_unchanged_30_second_action():
    api, _, device = setup_drill()
    await api.request_fire_drill(device, duration=300)
    await api.action(device, "firedrill")
    assert api.do_thing.call_args.args[2]["state"]["desired"]["drillTime"] == "30"


@pytest.mark.asyncio
async def test_concurrent_commands_do_not_mutate_shared_action_definitions():
    api, _, device = setup_drill()
    await asyncio.gather(
        api.request_fire_drill(device, duration=60),
        api.request_fire_drill(device, duration=300),
        api.request_fire_drill(device, active=False),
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
        await api.request_fire_drill(device, duration=60)
    assert (station.data, device.data) == before


def make_button(api, station, device, key="fire_drill"):
    coordinator = SimpleNamespace(
        data={"stations": {station.entity_id: station}, "devices": {device.entity_id: device}},
        last_update_success=True, xsense=api,
    )
    return button.XSenseButtonEntity(
        coordinator, device, next(d for d in button.BUTTONS if d.key == key),
        station_id=station.entity_id if device is not station else None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("model", APK_STATION_MODELS)
async def test_button_entity_actions_keep_identity_and_reject_unavailable_devices(model):
    api, station, device = setup_drill(model)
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


ALL_MODEL_MODE_CASES = (
    [(model, "fire_drill", "1", {"smoke"}, False) for model in APK_SMOKE_MODELS]
    + [(model, "fire_drill", "2", {"co"}, False) for model in APK_CO_MODELS]
    + [(model, "fire_drill", "1", {"smoke", "co"}, False) for model in APK_COMBO_MODELS]
    + [(model, "fire_drill", "1", {"smoke"}, True) for model in APK_WIFI_SMOKE_MODELS]
    + [(model, "fire_drill", "1", {"smoke", "co"}, True) for model in APK_WIFI_COMBO_MODELS]
    + [("XCG0A-iA", "gas_drill", "3", {"gas", "co"}, True),
       ("XCG0A-iA", "co_drill", "2", {"gas", "co"}, True)]
)


@pytest.mark.asyncio
@pytest.mark.parametrize("model,key,default,modes,wifi", ALL_MODEL_MODE_CASES)
async def test_every_model_defaults_and_channel_restrictions(model, key, default, modes, wifi):
    api, station, device = setup_drill(model)
    if wifi:
        station = Station(station.house, stationId="wifi", stationSn="ABCDEF12", category=model)
        station.set_data({"online": "1"})
        device = station
    control = make_button(api, station, device, key)
    before = dict(device.data)
    await control.async_start_fire_drill()
    desired = api.do_thing.call_args.args[2]["state"]["desired"]
    assert desired["drillTime"] == "30" and desired["alarmType"] == default
    await control.async_stop_fire_drill()
    desired = api.do_thing.call_args.args[2]["state"]["desired"]
    assert desired["drill"] == "0" and desired["alarmType"] == default
    await control.async_press()
    desired = api.do_thing.call_args.args[2]["state"]["desired"]
    assert desired["drill"] == "1" and desired["drillTime"] == "30" and desired["alarmType"] == default
    for mode in {"smoke", "co", "gas"} - modes:
        api.do_thing.reset_mock()
        for active in (True, False):
            with pytest.raises(HomeAssistantError) as error:
                if active:
                    await control.async_start_fire_drill(alarm_type=mode)
                else:
                    await control.async_stop_fire_drill(alarm_type=mode)
            assert error.value.translation_key == "unsupported_option"
            assert error.value.translation_placeholders == {"option": f"alarm_type={mode}"}
        api.do_thing.assert_not_called()
    assert device.data == before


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
    stop_schema, stop_method = services["stop_fire_drill"]
    assert stop_method == "async_stop_fire_drill"
    assert vol.Schema(stop_schema)({}) == {}
    assert vol.Schema(stop_schema)({"alarm_type": "co"}) == {"alarm_type": "co"}
    assert validate({"duration": 120, "alarm_type": "co"}) == {"duration": 120, "alarm_type": "co"}
    with pytest.raises(vol.Invalid):
        validate({"alarm_type": "water"})


@pytest.mark.asyncio
@pytest.mark.parametrize("model", APK_COMBO_MODELS)
@pytest.mark.parametrize("alarm_type,wire", [("smoke", "1"), ("co", "2")])
@pytest.mark.parametrize("duration", FIRE_DRILL_DURATIONS)
async def test_combo_channel_selection_matches_apk_without_changing_default(model, alarm_type, wire, duration):
    api, station, device = setup_drill(model)
    control = make_button(api, station, device)
    await control.async_start_fire_drill(duration, alarm_type=alarm_type)
    sent = api.do_thing.call_args.args[2]["state"]["desired"]
    assert sent["alarmType"] == wire and sent["drillTime"] == str(duration)
    assert sent["deviceSN"] == station.sn
    await control.async_stop_fire_drill(alarm_type=alarm_type)
    stopped = api.do_thing.call_args.args[2]["state"]["desired"]
    assert stopped["drill"] == "0" and stopped["alarmType"] == wire
    await api.action(device, "firedrill")
    default = api.do_thing.call_args.args[2]["state"]["desired"]
    assert default["alarmType"] == "1" and default["drillTime"] == "30"


@pytest.mark.asyncio
@pytest.mark.parametrize("model", APK_STATION_MODELS)
async def test_each_model_keeps_firmware_refresh_and_local_only_restrictions(model):
    api, station, device = setup_drill(model)
    station.data["sw"] = None
    api.get_station_state.side_effect = lambda current: current.set_data({"sw": "1.8.7"})
    await api.request_fire_drill(device, duration=120)
    api.get_station_state.assert_awaited_once_with(station)
    api.do_thing.reset_mock()
    device.local_mqtt_only = True
    for active in (True, False):
        with pytest.raises(XSenseError):
            await api.request_fire_drill(device, active=active)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("model,mode", [("XS0B-MR", "co"), ("XC01-M", "smoke"),
                                         ("XP0A-MR", "gas"), ("XP0A-MR", []), ("XP0A-MR", True)])
async def test_unsupported_channel_does_not_send(model, mode):
    api, _, device = setup_drill(model)
    with pytest.raises(XSenseError):
        await api.request_fire_drill(device, alarm_type=mode)
    api.do_thing.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("firmware,supported", [("1.0.0", True), ("0.9.9", False), (None, False)])
async def test_sbs0a_uses_its_own_apk_firmware_threshold(firmware, supported):
    api, station, device = setup_drill("XS0AD-MN")
    station.type = "SBS0A"
    station.data["sw"] = firmware
    if supported:
        await api.request_fire_drill(device, duration=180)
        assert api.do_thing.call_args.args[0] is station
    else:
        with pytest.raises(XSenseError):
            await api.request_fire_drill(device)
        api.do_thing.assert_not_called()


APK_WIFI_DRILL_CASES = ([(model, "fire_drill", "smoke", "1") for model in APK_WIFI_SMOKE_MODELS]
                       + [(model, "fire_drill", mode, code) for model in APK_WIFI_COMBO_MODELS
                          for mode, code in (("smoke", "1"), ("co", "2"))]
                       + [("XCG0A-iA", "gas_drill", "gas", "3"), ("XCG0A-iA", "co_drill", "co", "2")])


@pytest.mark.asyncio
@pytest.mark.parametrize("model,key,mode,wire", APK_WIFI_DRILL_CASES)
@pytest.mark.parametrize("duration", FIRE_DRILL_DURATIONS)
async def test_wifi_and_gas_drills_use_verified_route_without_station_firmware_gate(model, key, mode, wire, duration):
    api, _, _ = setup_drill()
    device = Station(SimpleNamespace(mqtt_server="example.invalid", house_id="house-id"),
                     stationId="wifi", stationSn="ABCDEF12", category=model)
    device.set_data({"online": "1", "sw": "0.0.1"})
    coordinator = SimpleNamespace(data={"stations": {device.entity_id: device}, "devices": {}},
                                  last_update_success=True, xsense=api)
    control = button.XSenseButtonEntity(coordinator, device, next(d for d in button.BUTTONS if d.key == key))
    before = dict(device.data)
    for active in (True, False):
        if active:
            await control.async_start_fire_drill(duration, alarm_type=mode)
        else:
            await control.async_stop_fire_drill(alarm_type=mode)
        target, topic, payload = api.do_thing.call_args.args
        assert target.shadow_name == f"{model}-{device.sn}"
        assert topic == "2nd_firedrill"
        desired = payload["state"]["desired"]
        assert desired["stationSN"] == desired["deviceSN"] == device.sn
        assert desired["deviceType"] == model and desired["alarmType"] == wire
        assert desired["drill"] == ("1" if active else "0")
        assert desired["drillTime"] == (str(duration) if active else "30")
    api.get_station_state.assert_not_called()
    assert device.data == before
    api.do_thing.reset_mock()
    device.local_mqtt_only = True
    with pytest.raises(HomeAssistantError):
        await control.async_start_fire_drill(duration)
    api.do_thing.assert_not_called()
