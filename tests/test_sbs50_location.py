"""Keep the existing SBS50 diagnostic identity across fresh discovery."""

from types import SimpleNamespace

import pytest

from custom_components.xsense.sensor import _ALL_SENSORS, XSenseSensorEntity


LOCATION = next(item for item in _ALL_SENSORS if item.key == "location")


def test_sbs50_location_exists_before_first_report_and_accepts_late_values():
    station = SimpleNamespace(type="SBS50", data={})
    assert LOCATION.exists_fn(station)
    assert LOCATION.value_fn(station) is None
    entity = object.__new__(XSenseSensorEntity)
    entity.entity_description = LOCATION
    entity._current_entity = lambda: station
    assert entity.native_value is None
    station.data["location"] = "17"
    assert entity.native_value == "17"
    assert LOCATION.exists_fn(SimpleNamespace(type="SBS50", data={}))


@pytest.mark.parametrize("model", ["XS01-M", "XP0A-MR", "XC0M-iR", "SSC0A", "SBS0A"])
def test_other_products_still_require_their_own_reported_location(model):
    assert not LOCATION.exists_fn(SimpleNamespace(type=model, data={}))
    assert LOCATION.exists_fn(SimpleNamespace(type=model, data={"location": "reported"}))
