"""Bounded discovery refresh preserves newer state and stable physical objects."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.xsense import coordinator as module
from custom_components.xsense.python_xsense.async_xsense import AsyncXSense
from custom_components.xsense.python_xsense.exceptions import APIFailure


def station(identifier="station", child="child", **extra):
    return {"stationId": identifier, "stationSn": "163988C7", "category": "SBS50",
            "stationName": "Hall", "devices": [
                {"deviceId": child, "deviceSn": "00000001", "deviceType": "XS0B-MR",
                 "deviceName": "Smoke", "alarmStatus": "0", "online": "1"},
            ], **extra}


def api():
    client = AsyncXSense()
    client.get_houses = AsyncMock(return_value=[{
        "houseId": "house", "houseName": "Home", "houseRegion": "EU",
        "mqttRegion": "eu-central-1", "mqttServer": "mqtt.example",
    }])
    client.get_rooms = AsyncMock(return_value={})
    client.get_stations = AsyncMock(return_value={"stations": [station()]})
    return client


def coordinator(client):
    c = object.__new__(module.XSenseDataUpdateCoordinator)
    c.xsense = client
    c._initialized = True
    c._next_inventory_refresh = 0
    c._camera_station_cache = {}
    c._camera_initialized = False
    c._local_only_devices = {}
    c.active_intrusion_sensors = {}
    c.mqtt_servers = {}
    c.entry = SimpleNamespace(options={})
    return c


@pytest.mark.asyncio
async def test_periodic_inventory_adds_child_and_preserves_alarm_identity_and_newer_disconnect(monkeypatch):
    client = api()
    await client.load_all()
    parent = client.houses["house"].stations["station"]
    child = parent.devices["child"]
    child.set_data({"alarmStatus": "1", "time": "20261220120000"})
    c = coordinator(client)
    now = 1000.0
    monkeypatch.setattr(module, "monotonic", lambda: now)
    started, resume = asyncio.Event(), asyncio.Event()
    async def inventory(_):
        started.set()
        await resume.wait()
        fresh = station("new-station", "new-child")
        fresh["devices"].append({
            "deviceId": "added", "deviceSn": "00000002", "deviceType": "XC01-M",
        })
        return {"stations": [fresh]}
    client.get_stations = AsyncMock(side_effect=inventory)
    task = asyncio.create_task(c._async_refresh_inventory_if_due())
    await started.wait()
    parent._set_online(False)
    child._set_online(False)
    resume.set()
    await task
    refreshed = client.houses["house"].stations["new-station"]
    assert refreshed is parent
    assert refreshed.devices["new-child"] is child
    assert child.entity_id == "new-child" and parent.entity_id == "new-station"
    assert child.data["alarmStatus"] is True
    assert child.online is False and parent.online is False
    assert refreshed.devices["added"].type == "XC01-M"
    await c._async_refresh_inventory_if_due()
    client.get_stations.assert_awaited_once()
    now += module.INVENTORY_REFRESH_INTERVAL_SECONDS
    await c._async_refresh_inventory_if_due()
    assert client.get_stations.await_count == 2


@pytest.mark.asyncio
async def test_failed_inventory_is_atomic_and_retries_on_next_poll(monkeypatch):
    client = api()
    await client.load_all()
    original = client.houses
    c = coordinator(client)
    now = 1000.0
    monkeypatch.setattr(module, "monotonic", lambda: now)
    client.get_stations = AsyncMock(side_effect=APIFailure("cloud unavailable"))
    await c._async_refresh_inventory_if_due()
    assert client.houses is original
    await c._async_refresh_inventory_if_due()
    client.get_stations.assert_awaited_once()
    client.get_stations.side_effect = None
    client.get_stations.return_value = {"stations": [station()]}
    now += module.DEFAULT_SCAN_INTERVAL
    await c._async_refresh_inventory_if_due()
    assert client.get_stations.await_count == 2


@pytest.mark.asyncio
async def test_removed_station_retires_only_affected_broker():
    client = api()
    client.get_stations.return_value = {"stations": [
        station(),
        {"stationId": "keep", "stationSn": "keep-serial", "category": "XC0C-iR"},
    ]}
    await client.load_all()
    kept = client.houses["house"].stations["keep"]
    c = coordinator(client)
    c._async_disconnect_mqtt = AsyncMock()
    client.get_stations.return_value = {"stations": [
        {"stationId": "keep", "stationSn": "keep-serial", "category": "XC0C-iR"},
    ]}
    await c._async_refresh_inventory_if_due()
    assert set(client.houses["house"].stations) == {"keep"}
    assert client.houses["house"].stations["keep"] is kept
    c._async_disconnect_mqtt.assert_awaited_once_with({"mqtt.example"})


@pytest.mark.asyncio
@pytest.mark.parametrize("empty", [{"stations": []}, {"stations": [], "cameras": []}, {"cameras": []}])
async def test_valid_empty_inventory_removes_last_station(empty):
    client = api()
    await client.load_all()
    original = client.houses
    parent = original["house"].stations["station"]
    client.get_stations.return_value = empty
    c = coordinator(client)
    c._async_disconnect_mqtt = AsyncMock()
    await c._async_refresh_inventory_if_due()
    assert client.houses["house"].stations == {}
    c._async_disconnect_mqtt.assert_awaited_once_with({"mqtt.example"})
    assert client.get_stations.await_count == 3


@pytest.mark.asyncio
async def test_transient_empty_inventory_does_not_remove_live_station():
    client = api()
    await client.load_all()
    parent = client.houses["house"].stations["station"]
    child = parent.devices["child"]
    child.set_data({"alarmStatus": "1"})
    client.get_stations.side_effect = [{"stations": []}, {"stations": [station()]}]
    await client.refresh_inventory()
    assert client.houses["house"].stations["station"] is parent
    assert parent.devices["child"] is child
    assert child.data["alarmStatus"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [APIFailure("offline"), asyncio.CancelledError()])
async def test_empty_inventory_retry_failure_preserves_live_inventory(error):
    client = api()
    await client.load_all()
    original = client.houses
    client.get_stations.side_effect = [{"stations": []}, error]
    with pytest.raises(type(error)):
        await client.refresh_inventory()
    assert client.houses is original


@pytest.mark.parametrize("fresh", [
    SimpleNamespace(entity_id="old", sn="replacement", type="XS0B-MR"),
    SimpleNamespace(entity_id="old", sn="serial", type="XP0A-MR"),
])
def test_replacement_cannot_inherit_old_live_object(fresh):
    from custom_components.xsense.python_xsense.async_xsense import _match_inventory_item
    old = SimpleNamespace(entity_id="old", sn="serial", type="XS0B-MR")
    assert _match_inventory_item([old], fresh, set()) is None


def test_ambiguous_serial_with_changed_ids_is_not_matched():
    from custom_components.xsense.python_xsense.async_xsense import _match_inventory_item
    old = [SimpleNamespace(entity_id=i, sn="serial", type="XS0B-MR") for i in ("a", "b")]
    fresh = SimpleNamespace(entity_id="new", sn="serial", type="XS0B-MR")
    assert _match_inventory_item(old, fresh, set()) is None
    assert _match_inventory_item(old, fresh, {id(old[0])}) is None
    assert _match_inventory_item(old[:1], fresh, set(), [fresh, fresh]) is None


@pytest.mark.asyncio
async def test_duplicate_serial_refresh_keeps_the_live_device_object():
    client = api()
    await client.load_all()
    parent = client.houses["house"].stations["station"]
    child = parent.devices["child"]
    child.set_data({"alarmStatus": "1", "time": "20261220120000"})
    duplicate = station()
    duplicate["devices"].append({
        "deviceId": "child-copy", "deviceSn": "00000001", "deviceType": "XS0B-MR",
        "deviceName": "Smoke copy",
    })
    client.get_stations.return_value = {"stations": [duplicate]}
    await client.refresh_inventory()
    refreshed = client.houses["house"].stations["station"]
    assert refreshed is parent
    assert refreshed.devices["child"] is child
    assert child.data["alarmStatus"] is True
    assert refreshed.devices["child-copy"] is not child


@pytest.mark.asyncio
async def test_periodic_get_devices_discovers_added_station_without_reloading():
    client = api()
    await client.load_all()
    c = coordinator(client)
    client.get_house_state = AsyncMock()
    client.get_station_state = AsyncMock()
    client.get_state = AsyncMock()
    c._update_safe_mode = AsyncMock()
    fresh = station()
    extra = {"stationId": "standalone", "stationSn": "co-serial", "category": "XC0C-iR"}
    client.get_stations.return_value = {"stations": [fresh, extra]}
    result = await c.get_devices(include_camera_history=False, include_camera_update=False)
    assert "standalone" in result["stations"]
    assert client.get_stations.await_count == 2


@pytest.mark.asyncio
async def test_new_house_and_removed_house_are_discovered():
    client = api()
    await client.load_all()
    first_house = client.houses["house"]
    client.get_houses.return_value.append({
        "houseId": "new-house", "houseName": "Other", "houseRegion": "EU",
        "mqttRegion": "eu-central-1", "mqttServer": "other-mqtt.example",
    })
    await client.refresh_inventory()
    assert set(client.houses) == {"house", "new-house"}
    assert client.houses["house"] is first_house
    client.get_houses.return_value = client.get_houses.return_value[1:]
    await client.refresh_inventory()
    assert set(client.houses) == {"new-house"}


@pytest.mark.asyncio
async def test_partial_failure_and_cancellation_keep_all_previous_houses():
    client = api()
    await client.load_all()
    original = client.houses
    client.get_houses.return_value.append({
        "houseId": "second", "houseName": "Other", "houseRegion": "EU",
        "mqttRegion": "eu-central-1", "mqttServer": "other-mqtt.example",
    })
    client.get_stations.side_effect = [{"stations": [station()]}, APIFailure("second house failed")]
    with pytest.raises(APIFailure):
        await client.refresh_inventory()
    assert client.houses is original
    client.get_stations.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await client.refresh_inventory()
    assert client.houses is original


@pytest.mark.asyncio
async def test_inventory_keeps_local_exclusions_camera_state_and_environment_history():
    client = api()
    client.cloud_excluded_children = {"163988c7": {"00000001": "child"}}
    client.get_stations.return_value = {"stations": [
        station(),
        {"stationId": "environment", "stationSn": "env", "category": "XC0M-iR"},
        {"stationId": "camera", "stationSn": "cam", "category": "SSC0A"},
    ]}
    await client.load_all()
    house = client.houses["house"]
    parent = house.stations["station"]
    assert not parent.devices
    environment = house.stations["environment"]
    environment.set_data({"time": "20261220120000", "temperature": 24, "humidity": 50})
    environment._environment_history_cursor = ("20261220120000", "page")
    camera = house.stations["camera"]
    camera.set_data({"cameraModel": "SSC0A", "ledLight": True})
    await client.refresh_inventory()
    assert client.houses["house"].stations["camera"] is camera
    assert camera.data["ledLight"] is True
    assert client.houses["house"].stations["environment"] is environment
    assert environment.data["temperature"] == 24 and environment.data["humidity"] == 50
    assert environment._environment_history_cursor == ("20261220120000", "page")
    assert not parent.devices
    assert parent.cloud_excluded_children == {"00000001": "child"}


@pytest.mark.asyncio
@pytest.mark.parametrize("malformed", [None, {}, [], {"stations": None}, {"stations": "invalid"}])
async def test_malformed_inventory_cannot_be_mistaken_for_device_removal(malformed):
    client = api()
    await client.load_all()
    original = client.houses
    client.get_stations.return_value = malformed
    with pytest.raises(APIFailure, match="inventory stations"):
        await client.refresh_inventory()
    assert client.houses is original
    assert "station" in original["house"].stations
