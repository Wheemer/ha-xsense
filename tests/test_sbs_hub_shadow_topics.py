"""Second-generation hub shadow topic routing (SBS50 and SBS0A)."""

from types import SimpleNamespace

from custom_components.xsense.python_xsense.async_xsense import _shadow_config_topic
from custom_components.xsense.python_xsense.device import Device
from custom_components.xsense.python_xsense.station import Station


def test_shadow_config_topic_uses_2nd_cfg_for_sbs0a_child():
    house = SimpleNamespace(house_id="house", room_name=lambda room: None)
    station = Station(house, category="SBS0A", stationId="hub", stationSn="station-sn")
    device = Device(
        station,
        deviceId="child",
        deviceSn="device-sn",
        deviceType="XS0AD-MN",
    )
    assert _shadow_config_topic(device) == "2nd_cfg_device-sn"
