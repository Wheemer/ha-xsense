"""APK inventory defaults must not strand SBS50 child controls offline."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.xsense.button import BUTTONS, XSenseButtonEntity
from custom_components.xsense.python_xsense.async_xsense import AsyncXSense
from custom_components.xsense.python_xsense.station import Station


def make_station(index):
    station = Station(SimpleNamespace(house_id="house", room_name=lambda _: None), stationId=f"station{index}",
                      stationSn=f"serial{index}", category="SBS50", onLine=1)
    station.set_data({"sw": "1.8.7"})
    return station


def inventory(index, *, online=0, serial=None):
    return {"deviceId": f"child{index}", "deviceSn": serial or f"serial-child{index}",
            "deviceType": "XP0A-MR", "deviceName": f"Combo {index}", "online": online}


def controls(stations):
    coordinator = SimpleNamespace(
        data={"stations": {s.entity_id: s for s in stations},
              "devices": {key: d for s in stations for key, d in s.devices.items()}},
        last_update_success=True, xsense=AsyncXSense(),
    )
    result = {}
    for station in stations:
        for child in station.devices.values():
            result[child.entity_id] = [
                XSenseButtonEntity(coordinator, child, description, station_id=station.entity_id)
                for description in BUTTONS if description.key in {"test", "mute", "fire_drill"}
            ]
    return result


def test_two_station_nine_combo_inventory_does_not_strand_five_controls():
    stations = [make_station(0), make_station(1)]
    for station, indices in zip(stations, (range(3), range(3, 9)), strict=True):
        station.set_devices({"devices": [inventory(i, online=0 if i < 5 else 1) for i in indices]})
        AsyncXSense().parse_get_state(station, {"devs": {
            d.sn: {"status": {"alarmStatus": "0"}, "batInfo": "3", "coPpm": "0"}
            for d in station.devices.values()
        }})
    buttons = controls(stations)
    assert len(buttons) == 9
    assert all(button.available for group in buttons.values() for button in group)
    # Explicit shadow disconnects remain authoritative, even with fresh readings.
    for station in stations:
        affected = {d.sn: {"online": 0, "batInfo": "3"}
                    for d in station.devices.values() if int(d.entity_id[5:]) < 5}
        AsyncXSense().parse_get_state(station, {"devs": affected})
        AsyncXSense().parse_get_state(station, {"devs": {
            d.sn: {"status": {"alarmStatus": "0"}, "batInfo": "3"}
            for d in station.devices.values()
        }})
    assert sum(all(button.available for button in group) for group in buttons.values()) == 4
    for station in stations:
        AsyncXSense().parse_get_state(station, {"devs": {d.sn: {"online": 1} for d in station.devices.values()}})
    assert all(button.available for group in buttons.values() for button in group)
    stations[0].set_data({"onLine": 0})
    assert sum(all(button.available for button in group) for group in buttons.values()) == 6


@pytest.mark.parametrize("online", [0, 1])
def test_inventory_refresh_preserves_explicit_child_shadow_state(online):
    station = make_station(0)
    source = {"devices": [inventory(0, online=1-online)]}
    station.set_devices(source)
    AsyncXSense().parse_get_state(station, {"devs": {"serial-child0": {"online": online}}})
    station.set_devices(source)
    assert station.devices["child0"].online is bool(online)
    assert source["devices"][0]["online"] == 1-online
    assert all(button.available is bool(online) for button in controls([station])["child0"])


def test_inventory_replacement_does_not_inherit_previous_serial_offline_flag():
    station = make_station(0)
    station.set_devices({"devices": [inventory(0)]})
    AsyncXSense().parse_get_state(station, {"devs": {"serial-child0": {"online": 0}}})
    station.set_devices({"devices": [inventory(0, serial="replacement-serial")]})
    assert station.devices["child0"].online is True


def test_non_sbs50_inventory_connectivity_is_unchanged():
    station = make_station(0)
    station.type = "OTHER"
    station.set_devices({"devices": [inventory(0, online=0)]})
    assert station.devices["child0"].online is False


@pytest.mark.asyncio
async def test_recovered_combo_buttons_keep_correct_station_and_child_command_targets():
    stations = [make_station(0), make_station(1)]
    for station, indices in zip(stations, (range(3), range(3, 9)), strict=True):
        station.set_devices({"devices": [inventory(i) for i in indices]})
    buttons = controls(stations)
    api = next(iter(buttons.values()))[0].coordinator.xsense
    api.userid = "synthetic-user"
    api.do_thing = AsyncMock(return_value={})
    for station in stations:
        for child in station.devices.values():
            for button in buttons[child.entity_id]:
                assert button.available
                await button.async_press()
                target, topic, payload = api.do_thing.call_args.args
                assert target is station
                desired = payload["state"]["desired"]
                assert desired["stationSN"] == station.sn
                assert desired["deviceSN"] == (station.sn if button.entity_description.key == "fire_drill" else child.sn)
                assert topic == ({"test": f"2nd_selftest_{child.sn}", "mute": "2nd_appmute", "fire_drill": "2nd_firedrill"}[button.entity_description.key])
    assert api.do_thing.await_count == 27


def test_inventory_default_does_not_enable_unbound_local_only_buttons():
    station = make_station(0)
    station.set_devices({"devices": [inventory(0)]})
    station.devices["child0"].local_mqtt_only = True
    assert not any(button.available for button in controls([station])["child0"])


@pytest.mark.parametrize("parent_first", [False, True])
def test_real_shadow_disconnects_survive_inventory_and_require_both_reconnects(parent_first):
    station = make_station(0)
    station.set_devices({"devices": [inventory(0), inventory(1)]})
    buttons = controls([station])
    coordinator = buttons["child0"][0].coordinator
    identities = [button.unique_id for button in buttons["child0"]]
    api = coordinator.xsense
    api.parse_get_state(station, {"devs": {"serial-child0": {"online": "0"}}})
    assert not any(button.available for button in buttons["child0"])
    assert all(button.available for button in buttons["child1"])
    station.set_data({"onLine": "0"})
    # An optimistic inventory response must not undo the child's disconnect.
    station.set_devices({"devices": [inventory(0, online=1), inventory(1, online=1)]})
    coordinator.data["devices"] = dict(station.devices)
    assert not any(button.available for group in buttons.values() for button in group)
    assert station.devices["child0"].online is False
    if parent_first:
        station.set_data({"onLine": "1"})
        assert not any(button.available for button in buttons["child0"])
        assert all(button.available for button in buttons["child1"])
        api.parse_get_state(station, {"devs": {"serial-child0": {"online": "1"}}})
    else:
        api.parse_get_state(station, {"devs": {"serial-child0": {"online": "1"}}})
        assert not any(button.available for group in buttons.values() for button in group)
        station.set_data({"onLine": "1"})
    assert all(button.available for group in buttons.values() for button in group)
    assert [button.unique_id for button in buttons["child0"]] == identities
