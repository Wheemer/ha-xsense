"""Identity and capability regression tests for the native discovery bridge."""

from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from custom_components.xsense import native_mqtt as native
from custom_components.xsense.local_transport import (
    CONF_LOCAL_MQTT_ONLY,
    local_device_key,
    local_device_record,
    restore_local_devices,
)
from custom_components.xsense.python_xsense.device import Device
from custom_components.xsense.python_xsense.station import Station


def device(model="STH0B"):
    return Device(
        Station(None, category="SBS50", stationSn="1234ABCD"),
        deviceType=model,
        deviceSn="00000001",
        deviceId="child",
    )


def manager(monkeypatch, model, fields):
    node = "SBS501234ABCD_00000001"
    entries = {
        f"{domain}.source_{i}": NS(
            entity_id=f"{domain}.source_{i}",
            platform="mqtt",
            device_id="device",
            disabled_by=None,
            original_device_class=cls,
            original_name=name,
        )
        for i, (domain, cls, name) in enumerate(fields)
    }
    registry = NS(entities=entries, async_get=entries.get)
    dr = NS(async_get=lambda _: NS(model=model, identifiers={("mqtt", node)}))
    monkeypatch.setattr(native.er, "async_get", lambda _: registry)
    monkeypatch.setattr(native.dr, "async_get", lambda _: dr)
    hass = NS(data={}, bus=NS(async_listen=Mock()))
    return hass, native.index(hass), entries


@pytest.mark.parametrize(
    "model,fields",
    [
        (
            "STH0B",
            [
                ("sensor", "temperature", "Temperature"),
                ("sensor", "humidity", "Humidity"),
            ],
        ),
        ("SWS0A", [("binary_sensor", "moisture", "Water")]),
        ("SDS0A", [("binary_sensor", "door", "Door")]),
        ("SMS0A", [("binary_sensor", "motion", "Motion")]),
        ("SMA51", [("binary_sensor", "opening", "Mailbox")]),
        ("XS0F-PMA", [("binary_sensor", "smoke", "Smoke")]),
        ("XC0C-MR", [("binary_sensor", "carbon_monoxide", "CO")]),
    ],
)
def test_only_discovered_family_with_connectivity_can_be_persisted(
    monkeypatch, model, fields
):
    hass, index, entries = manager(monkeypatch, model, fields)
    child = device(model)
    native.mark_device(hass, child)
    assert local_device_key(child) is None
    entries["binary_sensor.link"] = NS(
        entity_id="binary_sensor.link",
        platform="mqtt",
        device_id="device",
        disabled_by=None,
        original_device_class="connectivity",
        original_name="Online",
    )
    index._index = None
    native.mark_device(hass, child)
    assert local_device_key(child) == "1234abcd:00000001"
    record = local_device_record(child)
    restored = restore_local_devices(
        {CONF_LOCAL_MQTT_ONLY: {local_device_key(child): record}}
    )
    assert restored["child"].native_mqtt_verified
    assert restored["child"].local_mqtt_only


def test_matching_ignores_custom_name_and_rejects_disabled_or_duplicate_sources(
    monkeypatch,
):
    hass, index, entries = manager(
        monkeypatch, "STH0B", [("sensor", "temperature", "Temperature")]
    )
    entry = entries["sensor.source_0"]
    entry.name = "User renamed this"
    assert native.binding(hass, device(), "sensor", "temperature") == entry.entity_id
    entry.disabled_by = "user"
    index._index = None
    assert native.binding(hass, device(), "sensor", "temperature") is None
    entry.disabled_by = None
    entries["sensor.second"] = NS(**(vars(entry) | {"entity_id": "sensor.second"}))
    index._index = None
    assert native.binding(hass, device(), "sensor", "temperature") is None
    assert native.binding(hass, device("SSC0A"), "sensor", "temperature") is None


def test_combo_alarm_channels_never_bypass_existing_replay_guards(monkeypatch):
    hass, _, _ = manager(monkeypatch, "SC07-MR", [("binary_sensor", "smoke", "Smoke")])
    for key in ("alarm_status", "smoke_alarm_status", "co_alarm_status"):
        assert native.binding(hass, device("SC07-MR"), "binary_sensor", key) is None


@pytest.mark.parametrize("model", ["XC0C-MR", "XS0B-MR"])
def test_reported_cloud_fault_does_not_override_native_fault_source(monkeypatch, model):
    from custom_components.xsense.binary_sensor import SENSORS, XSenseBinarySensorEntity

    hass, _, _ = manager(monkeypatch, model, [("binary_sensor", "problem", "Fault")])
    child = device(model)
    child.local_mqtt_only = True
    child.set_data({"faultStatus": "1"})
    state = NS(state="off", attributes={})
    hass.states = NS(get=lambda _: state)
    entity = object.__new__(XSenseBinarySensorEntity)
    entity.hass = hass
    entity.entity_description = next(item for item in SENSORS if item.key == "fault_status")
    entity._current_entity = lambda: child
    entity._native_local_only = True
    assert entity.is_on is False
    child.set_data({"faultStatus": "0"})
    state.state = "on"
    assert entity.is_on is True
    state.state = "unavailable"
    assert entity.is_on is None


@pytest.mark.parametrize("model,alarm_class", [("XS0F-PMA", "smoke"), ("XC0C-MR", "carbon_monoxide")])
def test_additional_alarm_models_require_correct_unambiguous_alarm_class(monkeypatch, model, alarm_class):
    wrong_class = "carbon_monoxide" if alarm_class == "smoke" else "smoke"
    hass, index, entries = manager(monkeypatch, model, [
        ("binary_sensor", wrong_class, "Alarm"),
        ("binary_sensor", "connectivity", "Online"),
    ])
    child = device(model)
    assert local_device_key(native.mark_device(hass, child)) is None
    entries["binary_sensor.source_0"].original_device_class = alarm_class
    entries["binary_sensor.duplicate"] = NS(**(
        vars(entries["binary_sensor.source_0"]) | {"entity_id": "binary_sensor.duplicate"}))
    index._index = None
    assert local_device_key(native.mark_device(hass, child)) is None
    del entries["binary_sensor.duplicate"]
    entries["binary_sensor.source_0"].disabled_by = "user"
    index._index = None
    assert local_device_key(native.mark_device(hass, child)) is None
    entries["binary_sensor.source_0"].disabled_by = None
    index._index = None
    assert local_device_key(native.mark_device(hass, child)) == "1234abcd:00000001"


@pytest.mark.parametrize("model,alarm_class", [("XS0F-PMA", "smoke"), ("XC0C-MR", "carbon_monoxide")])
def test_station_setup_includes_discovery_verified_models(monkeypatch, model, alarm_class):
    from custom_components.xsense import config_flow

    hass, _, _ = manager(monkeypatch, model, [
        ("binary_sensor", alarm_class, "Alarm"),
        ("binary_sensor", "connectivity", "Online"),
    ])
    child = device(model)
    coordinator = NS(data={"devices": {"child": child}})
    monkeypatch.setattr(config_flow, "get_entry_coordinator", lambda *_: coordinator)
    flow = object.__new__(config_flow.XSenseOptionsFlow)
    flow.hass = hass
    flow._entry_id = "account"
    assert flow._local_mqtt_devices() == {"1234abcd:00000001": child}


@pytest.mark.parametrize("wrong_class", ["smoke", "motion", "carbon_monoxide"])
def test_wrong_alarm_class_cannot_admit_water_detector(monkeypatch, wrong_class):
    hass, index, entries = manager(
        monkeypatch,
        "SWS0A",
        [
            ("binary_sensor", wrong_class, "Alarm"),
            ("binary_sensor", "connectivity", "Online"),
        ],
    )
    child = device("SWS0A")
    assert native.binding(hass, child, "binary_sensor", "alarm_status") is None
    native.mark_device(hass, child)
    assert local_device_key(child) is None
    entries["binary_sensor.source_0"].original_device_class = "moisture"
    index._index = None
    native.mark_device(hass, child)
    assert local_device_key(child) == "1234abcd:00000001"


def test_timestamp_class_alone_is_not_a_last_report(monkeypatch):
    hass, index, entries = manager(
        monkeypatch,
        "STH0B",
        [
            ("sensor", "timestamp", "Last self test time"),
            ("sensor", "timestamp", "Some other timestamp"),
        ],
    )
    assert native.binding(hass, device(), "sensor", "time") is None
    assert (
        native.binding(hass, device(), "sensor", "last_self_test_time")
        == "sensor.source_0"
    )
    entries["sensor.source_1"].original_name = "Report time"
    index._index = None
    assert native.binding(hass, device(), "sensor", "time") == "sensor.source_1"


def test_explicit_peak_co_is_not_current_concentration(monkeypatch):
    hass, _, _ = manager(
        monkeypatch,
        "XC01-M",
        [
            ("sensor", "carbon_monoxide", "CO concentration"),
            ("sensor", "carbon_monoxide", "Peak CO level"),
        ],
    )
    assert native.binding(hass, device("XC01-M"), "sensor", "co") == "sensor.source_0"
    assert (
        native.binding(hass, device("XC01-M"), "sensor", "co_peak") == "sensor.source_1"
    )


def test_number_capabilities_render_before_source_state_and_after_removal():
    from custom_components.xsense.number import NUMBERS, XSenseNumberEntity

    number = object.__new__(XSenseNumberEntity)
    number.entity_description = next(
        item for item in NUMBERS if item.key == "alarm_volume"
    )
    number._native_local_only = True
    current = None
    number._native_state = lambda: current
    assert number.capability_attributes == {}
    current = NS(attributes={"min": 2, "max": 8, "step": 2, "unit_of_measurement": "%"})
    assert number.capability_attributes["min"] == 2
    assert number.capability_attributes["max"] == 8
    assert number.capability_attributes["step"] == 2
    current = None
    assert number.capability_attributes == {}


def test_unrelated_states_do_not_fan_out_and_listener_unsubscribes(monkeypatch):
    hass, index, _ = manager(
        monkeypatch, "STH0B", [("sensor", "temperature", "Temperature")]
    )
    listener = Mock()
    remove = index.listen(listener)
    index._state_changed(NS(data={"entity_id": "sensor.unrelated"}))
    listener.assert_not_called()
    index._state_changed(NS(data={"entity_id": "sensor.source_0"}))
    listener.assert_called_once_with("sensor.source_0")
    listener.reset_mock()
    remove()
    index._state_changed(NS(data={"entity_id": "sensor.source_0"}))
    listener.assert_not_called()


def test_other_mqtt_manufacturers_never_enter_source_dispatch(monkeypatch):
    hass, index, _ = manager(
        monkeypatch, "Other sensor", [("sensor", "temperature", "Temperature")]
    )
    monkeypatch.setattr(
        native.dr,
        "async_get",
        lambda _: NS(
            async_get=lambda _: NS(
                model="Other sensor", identifiers={("mqtt", "other_device")}
            )
        ),
    )
    listener = Mock()
    index.listen(listener)
    index._state_changed(NS(data={"entity_id": "sensor.source_0"}))
    listener.assert_not_called()
    assert not index._source_ids


@pytest.mark.parametrize(
    "domain,method,args,service,data",
    [
        ("button", "async_press", (), "press", None),
        ("number", "async_set_native_value", (6,), "set_value", {"value": 6.0}),
        (
            "select",
            "async_select_option",
            ("Siren",),
            "select_option",
            {"option": "Siren"},
        ),
        ("switch", "async_turn_on", (), "turn_on", None),
        ("switch", "async_turn_off", (), "turn_off", None),
        ("switch", "_async_set_state", (True,), "turn_on", None),
    ],
)
async def test_missing_or_replaced_local_record_never_routes_command_to_cloud(
    domain, method, args, service, data
):
    from homeassistant.exceptions import HomeAssistantError

    from custom_components.xsense import button, number, select, switch

    cls = {
        "button": button.XSenseButtonEntity,
        "number": number.XSenseNumberEntity,
        "select": select.XSenseSelectEntity,
        "switch": switch.XSenseSwitchEntity,
    }[domain]
    for current in (None, device()):
        control = NS(
            _native_local_only=True,
            _current_entity=lambda: current,
            _native_command=AsyncMock(side_effect=HomeAssistantError("Unavailable")),
        )
        with pytest.raises(HomeAssistantError, match="Unavailable"):
            await getattr(cls, method)(control, *args)
        if data is None:
            control._native_command.assert_awaited_once_with(service)
        else:
            control._native_command.assert_awaited_once_with(service, data)
