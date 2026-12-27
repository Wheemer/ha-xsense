"""Sensor-family coverage for every model in the APK 7657 audit.

These are protocol replay tests, not claims of hardware testing. The widget
factory P1.c0 supplies the model groups; individual sources are in the audit.
"""

from types import SimpleNamespace

import pytest

from custom_components.xsense.binary_sensor import SENSORS as BINARY
from custom_components.xsense.python_xsense.async_xsense import _camera_data
from custom_components.xsense.python_xsense.entity_map import entities
from custom_components.xsense.python_xsense.station import Station
from custom_components.xsense.sensor import SENSORS

FAMILIES = {
    "listener": "SAL51 SAL100",
    "station": "SBS10 SBS50 SBS0A",
    "gas_co": "XCG0A-iA",
    "camera": "SSC0A SSC0B",
    "combi": "SC01-MN SC01-MR SC06-WX SC07-MR SC07-WX SC07-iA CB0Z-3S LP/N-SCA-0A XP0A-MR CB0T-3B LP/R-SCA(VL)-0G XP0A-iR CB0T-4B W/R-SCA(VL)-0G XP0H-MR XP0H-iR XP0J-iA XP0S-iA XP0T-iA XP0V-iA XP0W-iA XP0P-MR",
    "smoke": "SD11-MR SD19-MN XS0AD-MN SK0Z-3S LP/N-SA-0B XS0X-MN XP02S-MR XS01-M XS01-WX XS0B-MR XS03-iWX XS03-WX XS0D-MR XS0B-iR XS0E-iR XS0F-PMA XS0R-iA XS0AA-iA XS0AB-iA XS0AE-iA",
    "alarm": "SDA51",
    "door": "SDS0A SES01",
    "remote": "SKF01",
    "keypad": "SKP01 SKP0A",
    "mailbox": "SMA51 SMA0A",
    "motion": "SMS0A SMS01",
    "light": "SPL51 group-L SSL51 SWL51",
    "smartdrop": "SSD01",
    "temperature": "STH0A STH0B STH0C STH51",
    "water": "SWS0A SWS0B SWS51",
    "co": "XC0C-iA XC0C-iR XC0M-iR XC01-M XC04-WX XC0C-MR XC0M-MR",
    "heat": "XH02-M",
    "radon": "XR0A-iR",
}
MODELS = [model for group in FAMILIES.values() for model in group.split()]
NUMERIC = {item.key: item for item in SENSORS}
STATUS = {item.key: item for item in BINARY}


def device(model):
    return Station(SimpleNamespace(house_id="house"), category=model, stationId="id", stationSn="serial")


def test_every_supported_product_has_an_explicit_audited_family():
    assert len(MODELS) == len(set(MODELS)) == 81
    assert set(MODELS) == set(entities)
    for family, models in FAMILIES.items():
        assert all(entities[model]["type"].value == family for model in models.split())


@pytest.mark.parametrize("model", MODELS)
def test_reported_readings_are_late_discovered_without_invented_climate(model):
    current = device(model)
    assert not NUMERIC["temperature"].exists_fn(current)
    assert not NUMERIC["humidity"].exists_fn(current)
    assert not STATUS["fault_status"].exists_fn(current)
    # The shared APK status parser preserves diagnostics even for older models.
    current.set_data({"status": {"batInfo": "3", "rfLevel": "3"}})
    assert NUMERIC["battery"].exists_fn(current)
    assert NUMERIC["battery"].value_fn(current) == 100
    assert NUMERIC["rf_level"].value_fn(current) == "good"


@pytest.mark.parametrize("model", (FAMILIES["co"] + " " + FAMILIES["combi"] + " " + FAMILIES["gas_co"]).split())
def test_co_reading_and_peak_do_not_depend_on_alarm_being_active(model):
    current = device(model)
    assert NUMERIC["co"].exists_fn(current)
    assert NUMERIC["co"].value_fn(current) is None
    current.set_data({"status": {"coPpm": "12"}, "peak": {"coPpmPeak": "80", "time": "20261216120000"}})
    assert NUMERIC["co"].value_fn(current) == 12
    assert NUMERIC["co_peak"].value_fn(current) == 80
    current.set_data({"coPpm": "0"})
    assert NUMERIC["co"].value_fn(current) == 0
    assert NUMERIC["co_peak"].value_fn(current) == 80


@pytest.mark.parametrize("model", ["STH0A", "STH0B", "STH51", "XC0M-iR"])
def test_compact_climate_reports_expose_both_measurements(model):
    current = device(model)
    current.set_data({"status": {"b": "21.5", "c": "45", "t": "20261216120000"}})
    assert NUMERIC["temperature"].value_fn(current) == 21.5
    assert NUMERIC["humidity"].value_fn(current) == 45


@pytest.mark.parametrize("model", ["SDS0A", "SES01", "SSD01"])
def test_open_state_clears_without_losing_diagnostics(model):
    current = device(model)
    for raw, expected in [("1", True), ("0", False)]:
        current.set_data({"isOpen": raw})
        assert STATUS["door"].exists_fn(current)
        assert STATUS["door"].value_fn(current) is expected


def test_sws0b_has_separate_water_and_temperature_alarms_not_a_numeric_thermometer():
    current = device("SWS0B")
    current.set_data({"waterAlarmStatus": "1", "tempAlarmStatus": "1"})
    current.set_data({"waterAlarmStatus": "0"})
    assert STATUS["water_alarm_status"].value_fn(current) is False
    assert STATUS["temperature_alarm_status"].value_fn(current) is True
    current.set_data({"tempAlarmStatus": "0"})
    assert STATUS["temperature_alarm_status"].value_fn(current) is False
    assert not NUMERIC["temperature"].exists_fn(current)


@pytest.mark.parametrize("model", ["SSC0A", "SSC0B"])
def test_camera_normalization_preserves_separate_ipc_readings(model):
    current = device(model)
    current.set_data(_camera_data({"batteryLevel": 73, "signalStrength": -61,
        "isCharging": 1, "sdCard": {"formatStatus": 0, "total": 128000, "used": 64000}}))
    for key, value in [("camera_battery", 73), ("camera_signal_strength", -61),
                       ("camera_sd_card_total", 128000), ("camera_sd_card_used", 64000)]:
        assert NUMERIC[key].exists_fn(current)
        assert NUMERIC[key].value_fn(current) == value
    assert STATUS["charging"].value_fn(current) is True


@pytest.mark.parametrize("model", ["XC0C-MR", "XC0M-MR", "XC0M-iR"])
@pytest.mark.parametrize("channel", ["warnShort", "warnLong"])
def test_low_co_warning_reports_and_clears_independently(model, channel):
    current = device(model)
    description = STATUS["low_co_warning"]
    assert not description.exists_fn(current)
    assert description.value_fn(current) is None
    current.set_data({"online": True, "alarmStatus": "0", "muteStatus": "0", channel: "1"})
    assert description.exists_fn(current)
    assert description.value_fn(current) is True
    other = "warnShort" if channel == "warnLong" else "warnLong"
    current.set_data({other: "1", channel: "0"})
    assert description.value_fn(current) is True
    current.set_data({other: "0"})
    assert description.value_fn(current) is False
    assert current.data["alarmStatus"] is False and current.online is True
    current.set_data({channel: "1", "alarmStatus": "1", "muteStatus": "1"})
    assert description.value_fn(current) is False  # APK prioritizes full alarm.
    current.set_data({"muteStatus": "0"})
    assert description.value_fn(current) is True
    assert current.data["alarmStatus"] is True


@pytest.mark.parametrize("model", ["XC01-M", "XC04-WX", "XC0C-iR", "SC07-WX"])
def test_warning_fields_do_not_imply_unverified_model_support(model):
    current = device(model)
    current.set_data({"warnShort": "1", "warnLong": "1"})
    assert not STATUS["low_co_warning"].exists_fn(current)


@pytest.mark.parametrize("value", [None, "bad", "2"])
def test_invalid_low_co_warning_remains_unknown(value):
    current = device("XC0M-iR")
    current.set_data({"warnShort": value})
    assert STATUS["low_co_warning"].value_fn(current) is None
