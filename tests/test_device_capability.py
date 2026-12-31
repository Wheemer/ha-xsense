"""APK-aligned local HA MQTT capability parsing."""
from types import SimpleNamespace

from custom_components.xsense.local_transport import local_device_key
from custom_components.xsense.python_xsense.device_capability import (
    ha_supported_from_reported,
    hub_supports_ha_firmware,
    is_capability_shadow_supported,
    supports_ha_or_firmware,
)


def test_ha_capability_tri_state():
    assert ha_supported_from_reported({"ha": {"supported": "1"}}) is True
    assert ha_supported_from_reported({"ha": {"supported": "0"}}) is False
    assert ha_supported_from_reported({"ha": {}}) is None


def test_hub_firmware_gate():
    sbs50 = SimpleNamespace(type="SBS50", data={"sw": "v1.7.0"})
    sbs0a = SimpleNamespace(type="SBS0A", data={"sw": "v1.0.0"})
    assert hub_supports_ha_firmware(sbs50)
    assert hub_supports_ha_firmware(sbs0a)


def test_link_child_eligible_without_model_whitelist():
    station = SimpleNamespace(type="SBS50", sn="AABBCCDD", data={"sw": "v1.7.1"})
    device = SimpleNamespace(
        type="XS0AD-MN",
        sn="11223344",
        station=station,
        ha_mqtt_supported=None,
        native_mqtt_verified=False,
    )
    assert not is_capability_shadow_supported("XS0AD-MN")
    assert supports_ha_or_firmware("XS0AD-MN", None, station)
    assert local_device_key(device) == "aabbccdd:11223344"


def test_ha_false_blocks_local_key():
    station = SimpleNamespace(type="SBS0A", sn="AABBCCDD", data={"sw": "v1.0.1"})
    device = SimpleNamespace(
        type="XCG0A-iA",
        sn="11223344",
        station=station,
        ha_mqtt_supported=False,
        native_mqtt_verified=False,
    )
    assert local_device_key(device) is None
