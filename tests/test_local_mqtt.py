"""APK 1420 local MQTT provisioning contract."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import aiohttp
import pytest
from homeassistant.components import mqtt as ha_mqtt
from homeassistant.config_entries import ConfigEntryState, OptionsFlowManager
from homeassistant.exceptions import HomeAssistantError
from test_audit_repairs import make_coordinator, make_station

from custom_components.xsense import coordinator as coordinator_module
from custom_components.xsense.config_flow import XSenseOptionsFlow
from custom_components.xsense.mqtt import XSenseMQTT
from custom_components.xsense.python_xsense import AsyncXSense
from custom_components.xsense.python_xsense.device import Device
from custom_components.xsense.python_xsense.exceptions import FeatureUnavailable, XSenseError


@pytest.mark.asyncio
async def test_local_mqtt_apk_payload():
    client = AsyncXSense.__new__(AsyncXSense)
    client.user_id_code = "account-code"
    client.do_thing = AsyncMock()
    station = SimpleNamespace(type="SBS50", sn="station")
    await client.configure_local_mqtt(
        station, enabled=True, host="192.168.1.10", port=1883,
        username="broker-user", password="secret",
    )
    target, topic, body = client.do_thing.call_args.args
    assert target is station
    assert topic == "2nd_haparam"
    desired = body["state"]["desired"]
    assert desired == {
        "shadow": "appHaParam", "stationSN": "station", "deviceSN": "station",
        "userId": "account-code", "userParam": "source=1", "haEnable": "1",
        "haIp": "192.168.1.10", "haMqttPort": "1883",
        "haUserName": "broker-user", "haPassword": "secret", "time": desired["time"],
    }
    assert len(desired["time"]) == 14


@pytest.mark.asyncio
async def test_local_mqtt_distinct_readback_shadows():
    client = AsyncXSense.__new__(AsyncXSense)
    client.get_thing = AsyncMock()
    station = SimpleNamespace(type="SBS50")
    await client.get_local_mqtt_settings(station)
    client.get_thing.assert_awaited_with(station, "2nd_haparamup")
    await client.get_local_mqtt_status(station)
    client.get_thing.assert_awaited_with(station, "2nd_halinkup")


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [
    {"enabled": "1"}, {"host": "broker.local"}, {"host": "::1"}, {"host": 123},
    {"port": 0}, {"port": 65536}, {"port": True},
    {"username": None}, {"password": None},
])
async def test_local_mqtt_invalid_input_never_writes(changes):
    client = AsyncXSense.__new__(AsyncXSense)
    client.user_id_code = "account-code"
    client.do_thing = AsyncMock()
    values = {"enabled": True, "host": "192.168.1.10", "port": 1883,
              "username": "user", "password": "secret"}
    values.update(changes)
    with pytest.raises(XSenseError):
        await client.configure_local_mqtt(SimpleNamespace(type="SBS50", sn="s"), **values)
    client.do_thing.assert_not_called()


@pytest.mark.asyncio


@pytest.mark.asyncio
async def test_local_mqtt_sbs0a_provisioning():
    client = AsyncXSense.__new__(AsyncXSense)
    client.user_id_code = "user"
    client.do_thing = AsyncMock()
    client._utc_timestamp = lambda: "2026-01-01T00:00:00Z"
    station = SimpleNamespace(type="SBS0A", sn="aabbccdd", data={"sw": "v1.0.1"})
    await client.configure_local_mqtt(
        station, enabled=True, host="192.168.1.2", port=1883, username="u", password="p",
    )
    client.do_thing.assert_awaited_once()
    payload = client.do_thing.await_args.args[2]
    assert payload["state"]["desired"]["shadow"] == "appHaParam"


@pytest.mark.asyncio
async def test_local_mqtt_sbs0a_old_firmware_rejected():
    client = AsyncXSense.__new__(AsyncXSense)
    client.user_id_code = "user"
    client.do_thing = AsyncMock()
    with pytest.raises(FeatureUnavailable, match="1.0.0"):
        await client.configure_local_mqtt(
            SimpleNamespace(type="SBS0A", sn="s", data={"sw": "v0.9.9"}),
            enabled=True, host="192.168.1.2", port=1883, username="u", password="p",
        )
    client.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_local_mqtt_node_includes_sbs0a_prefix():
    station = SimpleNamespace(type="SBS0A", sn="11223344")
    device = SimpleNamespace(type="XS01-M", sn="55667788", station=station)
    from custom_components.xsense.local_transport import _sbs50_node

    assert _sbs50_node(device) == "SBS0A11223344_55667788"

async def test_local_mqtt_other_models_rejected():
    client = AsyncXSense.__new__(AsyncXSense)
    client.get_thing = AsyncMock()
    client.do_thing = AsyncMock()
    station = SimpleNamespace(type="SSC0A", sn="camera")
    with pytest.raises(XSenseError):
        await client.get_local_mqtt_settings(station)
    with pytest.raises(XSenseError):
        await client.get_local_mqtt_status(station)
    with pytest.raises(XSenseError):
        await client.configure_local_mqtt(station, enabled=True, host="192.168.1.2",
                                         port=1883, username="u", password="p")
    client.get_thing.assert_not_called()
    client.do_thing.assert_not_called()


@pytest.fixture(autouse=True)
def connected_home_assistant_mqtt(monkeypatch):
    monkeypatch.setattr(ha_mqtt, "is_connected", lambda _hass: True)


def make_flow(*, enabled=False, station_endpoint=None):
    entry = SimpleNamespace(entry_id="local", options={"existing": "kept"})
    client = SimpleNamespace(configure_local_mqtt=AsyncMock())
    station = SimpleNamespace(type="SBS50", sn="1234ABCD", name="Base")
    coordinator = SimpleNamespace(async_configure_local_mqtt=client.configure_local_mqtt,
                                  async_local_mqtt_connected=AsyncMock(return_value=True),
                                  async_local_mqtt_configuration=AsyncMock(return_value=(
                                      (enabled, station_endpoint) if enabled is not None else None
                                  )),
                                  data={"stations": {"s": station}, "devices": {}})
    flow = XSenseOptionsFlow(entry)
    flow.hass = SimpleNamespace(data={"xsense": {"local": coordinator}})
    return flow, entry, client, coordinator


@pytest.mark.asyncio
async def test_local_mqtt_form_and_success_do_not_store_credentials():
    flow, entry, client, _ = make_flow()
    form = await flow.async_step_local_mqtt()
    assert form["data_schema"]({"station": "s"}) == {
        "station": "s", "local_only": True, "change_broker": False,
    }
    form = await flow.async_step_local_mqtt({"station": "s"})
    assert form["step_id"] == "local_mqtt_broker"
    values = form["data_schema"]({
        "host": "192.168.1.2", "port": 1883, "username": "user", "password": "secret"})
    result = await flow.async_step_local_mqtt_broker(values)
    assert result["step_id"] == "local_mqtt_done"
    assert "secret" not in repr(result)
    assert entry.options == {"existing": "kept"}
    assert client.configure_local_mqtt.await_args.kwargs["enabled"] is True
    result = await flow.async_step_local_mqtt_done({})
    assert result["type"] == "create_entry"
    assert result["data"]["local_mqtt_stations"] == ["1234abcd"]


@pytest.mark.asyncio
async def test_local_mqtt_matching_broker_skips_form_without_reading_credentials():
    flow, entry, client, coordinator = make_flow(enabled=True, station_endpoint=("192.168.1.9", 1883))

    class NonsecretSettings(dict):
        def get(self, key, default=None):
            assert key not in {"username", "password"}
            return super().get(key, default)

    set_ha_broker(flow, data=NonsecretSettings(broker="192.168.1.9", port=1883, password="secret"))
    result = await flow.async_step_local_mqtt({"station": "s"})
    assert result["type"] == "create_entry"
    assert result["data"]["local_mqtt_stations"] == ["1234abcd"]
    coordinator.async_local_mqtt_configuration.assert_awaited_once_with(coordinator.data["stations"]["s"])
    client.configure_local_mqtt.assert_not_awaited()
    assert entry.options == {"existing": "kept"}


@pytest.mark.asyncio
async def test_saved_broker_without_link_keeps_cloud_transport():
    flow, entry, client, coordinator = make_flow(
        enabled=True, station_endpoint=("192.168.1.9", 1883)
    )
    station = make_station("1234ABCD")
    detector = Device(station, deviceId="detector", deviceSn="00000001", deviceType="XS01-M")
    coordinator.data["stations"] = {"s": station}
    coordinator.data["devices"] = {"detector": detector}
    coordinator.async_local_mqtt_connected.return_value = False
    set_ha_broker(flow, data={"broker": "192.168.1.9", "port": 1883})
    result = await flow.async_step_local_mqtt({"station": "s"})
    assert result["reason"] == "local_mqtt_station_not_connected"
    assert entry.options == {"existing": "kept"}
    client.configure_local_mqtt.assert_not_awaited()


@pytest.mark.asyncio
async def test_station_link_switches_all_supported_children_together():
    flow, entry, _, coordinator = make_flow(
        enabled=True, station_endpoint=("192.168.1.9", 1883)
    )
    station = make_station("1234ABCD")
    coordinator.data["stations"] = {"s": station}
    coordinator.data["devices"] = {
        "smoke": Device(station, deviceId="smoke", deviceSn="00000001", deviceType="XS01-M"),
        "co": Device(station, deviceId="co", deviceSn="00000002", deviceType="XC01-M"),
        "unsupported": Device(station, deviceId="unsupported", deviceSn="00000003", deviceType="SWS51"),
    }
    set_ha_broker(flow, data={"broker": "192.168.1.9", "port": 1883})
    result = await flow.async_step_local_mqtt({"station": "s"})
    assert result["type"] == "create_entry"
    assert set(result["data"]["local_mqtt_only"]) == {
        "1234abcd:00000001", "1234abcd:00000002",
    }
    assert entry.options == {"existing": "kept"}


@pytest.mark.asyncio
@pytest.mark.parametrize(("report", "connected"), [
    ({"state": {"reported": {"stationSN": "1234ABCD", "linkStatus": "0"}}}, True),
    ({"state": {"reported": {"stationSN": "1234ABCD", "linkStatus": "1"}}}, False),
    ({"state": {"reported": {"stationSN": "other", "linkStatus": "0"}}}, False),
    ({}, False),
])
async def test_station_link_status_matches_apk_and_selected_station(report, connected):
    coordinator, station = make_provisioning_coordinator()
    coordinator.xsense.get_local_mqtt_status = AsyncMock(return_value=report)
    assert await coordinator.async_local_mqtt_connected(station) is connected
    coordinator.xsense.get_local_mqtt_status.assert_awaited_once_with(station)


def set_ha_broker(flow, *, data):
    flow.hass.config_entries = SimpleNamespace(async_entries=Mock(return_value=[
        SimpleNamespace(state=ConfigEntryState.LOADED, data=data, options={}),
    ]),
        async_get_entry=lambda _: flow._entry,
        async_get_known_entry=lambda _: flow._entry,
        async_update_entry=lambda entry, *, options: setattr(entry, "options", options) or True,
    )


async def open_options_step(flow, entry, step):
    manager = OptionsFlowManager(flow.hass)
    manager.async_create_flow = AsyncMock(return_value=flow)
    initial = await manager.async_init(entry.entry_id, context={"source": "init"})
    flow_id = initial["flow_id"]
    result = await manager.async_configure(flow_id, {"next_step_id": step})
    return manager, flow_id, result


@pytest.mark.asyncio
@pytest.mark.parametrize("saved_endpoint", [("192.168.1.9", 1883), None])
@pytest.mark.parametrize("choice", ["local_mqtt_existing", "local_mqtt_broker"])
async def test_options_manager_accepts_unverifiable_broker_menu(saved_endpoint, choice):
    flow, entry, client, _ = make_flow(enabled=True, station_endpoint=saved_endpoint)
    set_ha_broker(flow, data={"broker": "core-mosquitto", "port": 1883})
    manager, flow_id, form = await open_options_step(flow, entry, "local_mqtt")
    assert form["step_id"] == "local_mqtt"
    menu = await manager.async_configure(flow_id, {"station": "s"})
    assert menu["step_id"] == "local_mqtt_path"
    assert menu["menu_options"] == ["local_mqtt_existing", "local_mqtt_broker"]
    assert (await manager.async_configure(flow_id))["step_id"] == "local_mqtt_path"
    result = await manager.async_configure(flow_id, {"next_step_id": choice})
    if choice == "local_mqtt_existing":
        assert result["type"] == "create_entry"
        assert entry.options["local_mqtt_stations"] == ["1234abcd"]
    else:
        assert result["step_id"] == "local_mqtt_broker"
    client.configure_local_mqtt.assert_not_awaited()


@pytest.mark.asyncio
async def test_options_manager_explicit_reconfigure_does_not_read_saved_broker():
    flow, entry, client, coordinator = make_flow(enabled=True, station_endpoint=("192.168.1.9", 1883))
    set_ha_broker(flow, data={"broker": "192.168.1.9", "port": 1883})
    manager, flow_id, _ = await open_options_step(flow, entry, "local_mqtt")
    broker = await manager.async_configure(flow_id, {"station": "s", "change_broker": True})
    assert broker["step_id"] == "local_mqtt_broker"
    coordinator.async_local_mqtt_configuration.assert_not_awaited()
    client.configure_local_mqtt.assert_not_awaited()

    values = {"host": "192.168.1.9", "port": 1883, "username": "broker", "password": "test-only"}
    result = await manager.async_configure(flow_id, values)
    assert result["step_id"] == "local_mqtt_done"
    client.configure_local_mqtt.assert_awaited_once()
    assert (await manager.async_configure(flow_id, {}))["type"] == "create_entry"
    assert entry.options["existing"] == "kept"
    assert entry.options["local_mqtt_stations"] == ["1234abcd"]
    assert "test-only" not in repr(result)


@pytest.mark.asyncio
async def test_options_manager_broker_disconnect_before_submit_does_not_save(monkeypatch):
    flow, entry, client, _ = make_flow(enabled=False)
    manager, flow_id, _ = await open_options_step(flow, entry, "local_mqtt")
    broker = await manager.async_configure(flow_id, {"station": "s"})
    assert broker["step_id"] == "local_mqtt_broker"
    monkeypatch.setattr(ha_mqtt, "is_connected", lambda _hass: False)
    values = {"host": "192.168.1.9", "port": 1883, "username": "broker", "password": "test-only"}
    result = await manager.async_configure(flow_id, values)
    assert result["reason"] == "local_mqtt_unavailable"
    client.configure_local_mqtt.assert_not_awaited()


@pytest.mark.asyncio
async def test_options_manager_matching_broker_never_opens_credentials_form():
    flow, entry, client, _ = make_flow(enabled=True, station_endpoint=("192.168.1.9", 1883))
    set_ha_broker(flow, data={"broker": "192.168.1.9", "port": 1883})
    manager, flow_id, _ = await open_options_step(flow, entry, "local_mqtt")
    result = await manager.async_configure(flow_id, {"station": "s"})
    assert result["type"] == "create_entry"
    assert entry.options["existing"] == "kept"
    assert entry.options["local_mqtt_stations"] == ["1234abcd"]
    client.configure_local_mqtt.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["XC01-M", "XP0A-MR", "SC07-MR"])
async def test_station_setup_selects_eligible_detector_without_other_station(model):
    flow, entry, client, coordinator = make_flow()
    entry.data = {}
    station = make_station("1234ABCD")
    device = Device(station, deviceId="detector", deviceSn="00000001", deviceType=model)
    other_station = make_station("87654321")
    other = Device(other_station, deviceId="other", deviceSn="00000002", deviceType=model)
    coordinator.data["stations"] = {"s": station, "other": other_station}
    coordinator.data["devices"] = {"detector": device}
    coordinator.data["devices"]["other"] = other
    flow.hass.config_entries = SimpleNamespace(
        async_get_entry=lambda _: entry,
        async_get_known_entry=lambda _: entry,
        async_update_entry=lambda current, *, options: setattr(current, "options", options) or True,
    )
    menu = await flow.async_step_init()
    assert menu["menu_options"] == ["backup", "homes", "local_mqtt"]
    manager, flow_id, form = await open_options_step(flow, entry, "local_mqtt")
    assert form["step_id"] == "local_mqtt"
    broker = await manager.async_configure(flow_id, {"station": "s"})
    assert broker["step_id"] == "local_mqtt_broker"
    result = await manager.async_configure(flow_id, {
        "host": "192.168.1.9", "port": 1883, "username": "broker", "password": "secret",
    })
    assert result["step_id"] == "local_mqtt_done"
    result = await manager.async_configure(flow_id, {})
    assert result["type"] == "create_entry"
    saved = entry.options["local_mqtt_only"]
    assert list(saved) == ["1234abcd:00000001"]
    assert saved["1234abcd:00000001"]["model"] == model
    assert entry.options["existing"] == "kept"
    client.configure_local_mqtt.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("saved_broker", [("192.168.1.30", 1883), ("192.168.1.9", 1884)])
async def test_local_mqtt_different_saved_address_or_port_opens_broker_form(saved_broker):
    flow, _, client, _ = make_flow(enabled=True, station_endpoint=saved_broker)
    set_ha_broker(flow, data={"broker": "192.168.1.9", "port": 1883})
    form = await flow.async_step_local_mqtt({"station": "s"})
    assert form["step_id"] == "local_mqtt_broker"
    assert _broker_form_suggestions(form) == {"host": "192.168.1.9", "port": 1883}
    client.configure_local_mqtt.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(("ha_host", "saved_broker"), [
    ("core-mosquitto", ("192.168.1.9", 1883)),
    ("192.168.1.9", None),
])
async def test_local_mqtt_enabled_with_unverifiable_endpoint_requires_confirmation(ha_host, saved_broker):
    flow, _, client, _ = make_flow(enabled=True, station_endpoint=saved_broker)
    set_ha_broker(flow, data={"broker": ha_host, "port": 1883})
    response = await flow.async_step_local_mqtt({"station": "s"})
    assert response["menu_options"] == ["local_mqtt_existing", "local_mqtt_broker"]
    assert (await flow.async_step_local_mqtt_existing())["type"] == "create_entry"
    client.configure_local_mqtt.assert_not_awaited()


@pytest.mark.asyncio
async def test_local_mqtt_unknown_offers_choice_without_showing_credentials():
    flow, _, client, _ = make_flow(enabled=None)
    result = await flow.async_step_local_mqtt({"station": "s"})
    assert result["menu_options"] == ["local_mqtt_existing", "local_mqtt_broker"]
    assert (await flow.async_step_local_mqtt_existing())["type"] == "create_entry"
    client.configure_local_mqtt.assert_not_awaited()


def _broker_form_suggestions(form):
    return {
        key.schema: key.description["suggested_value"]
        for key in form["data_schema"].schema
        if key.description and "suggested_value" in key.description
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("reconfigure", [False, True])
async def test_local_mqtt_prefills_just_the_lan_endpoint(reconfigure):
    flow, _, client, _ = make_flow(enabled=reconfigure)

    class NonsecretSettings(dict):
        def get(self, key, default=None):
            assert key not in {"username", "password"}
            return super().get(key, default)

    flow.hass.config_entries = SimpleNamespace(async_entries=Mock(return_value=[
        SimpleNamespace(
            state=ConfigEntryState.LOADED,
            data=NonsecretSettings(broker="192.168.1.9", port=1883, username="private", password="secret"),
            options=NonsecretSettings(port=1885),
        ),
    ]))
    form = await flow.async_step_local_mqtt({"station": "s", "change_broker": reconfigure})
    assert form["step_id"] == "local_mqtt_broker"
    assert _broker_form_suggestions(form) == {"host": "192.168.1.9", "port": 1885}
    flow.hass.config_entries.async_entries.assert_called_once_with("mqtt")
    client.configure_local_mqtt.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(("host", "options"), [
    ("core-mosquitto", {}),
    ("127.0.0.1", {}),
    ("8.8.8.8", {}),
    ("192.0.2.10", {}),
    ("fe80::1", {}),
    ("192.168.1.9", {"transport": "websockets"}),
    ("192.168.1.9", {"certificate": "auto"}),
])
async def test_local_mqtt_does_not_suggest_unusable_endpoints(host, options):
    flow, _, _, _ = make_flow()
    flow.hass.config_entries = SimpleNamespace(async_entries=Mock(return_value=[
        SimpleNamespace(
            state=ConfigEntryState.LOADED, data={"broker": host, "port": 1884}, options=options,
        ),
    ]))
    form = await flow.async_step_local_mqtt({"station": "s"})
    assert form["step_id"] == "local_mqtt_broker"
    assert _broker_form_suggestions(form) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("host", ["core-mosquitto", "mqtt://192.168.1.2", "2001:db8::1"])
async def test_local_mqtt_non_ipv4_address_fails_before_station_write(host):
    flow, _, client, _ = make_flow()
    await flow.async_step_local_mqtt({"station": "s"})
    form = await flow.async_step_local_mqtt_broker({
        "host": host, "port": 1883, "username": "broker", "password": "secret",
    })
    assert form["errors"] == {"host": "local_mqtt_invalid_host"}
    assert _broker_form_suggestions(form) == {"host": host, "port": 1883}
    client.configure_local_mqtt.assert_not_awaited()


@pytest.mark.asyncio
async def test_local_mqtt_disconnected_does_not_read_or_write_station(monkeypatch):
    flow, _, client, coordinator = make_flow()
    monkeypatch.setattr(ha_mqtt, "is_connected", lambda _hass: False)
    result = await flow.async_step_local_mqtt({"station": "s"})
    assert result["errors"] == {"base": "local_mqtt_unavailable"}
    coordinator.async_local_mqtt_configuration.assert_not_awaited()
    client.configure_local_mqtt.assert_not_awaited()


@pytest.mark.asyncio
async def test_local_mqtt_replaced_station_cannot_receive_broker_credentials():
    flow, _, client, coordinator = make_flow()
    await flow.async_step_local_mqtt({"station": "s"})
    coordinator.data["stations"]["s"] = SimpleNamespace(type="SBS50", sn="other", name="Replacement")
    result = await flow.async_step_local_mqtt_broker({
        "host": "192.168.1.2", "port": 1883, "username": "user", "password": "secret",
    })
    assert result["step_id"] == "local_mqtt"
    client.configure_local_mqtt.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [XSenseError("secret"), TimeoutError("secret"), aiohttp.ClientError("secret"), HomeAssistantError("secret")])
async def test_local_mqtt_failed_write_stays_in_form_without_secrets(failure, caplog):
    flow, entry, client, _ = make_flow()
    client.configure_local_mqtt.side_effect = failure
    caplog.set_level("DEBUG")
    await flow.async_step_local_mqtt({"station": "s"})
    result = await flow.async_step_local_mqtt_broker({
        "host": "192.168.1.2", "port": 1883, "username": "user", "password": "secret"})
    assert result["errors"] == {"base": "local_mqtt_failed"}
    assert _broker_form_suggestions(result) == {"host": "192.168.1.2", "port": 1883}
    assert "secret" not in repr(result)
    assert "SBS50 broker provisioning did not complete" in caplog.text
    assert "secret" not in caplog.text
    assert entry.options == {"existing": "kept"}


@pytest.mark.asyncio
async def test_local_mqtt_removed_station_does_not_write():
    flow, _, client, _ = make_flow()
    result = await flow.async_step_local_mqtt({"station": "removed"})
    assert result["errors"] == {"station": "local_mqtt_failed"}
    client.configure_local_mqtt.assert_not_called()


@pytest.mark.asyncio
async def test_local_mqtt_menu_preserves_recording_options():
    flow, _, _, coordinator = make_flow()
    coordinator.data["devices"]["camera"] = SimpleNamespace(type="SSC0A")
    menu = await flow.async_step_init()
    assert menu["menu_options"] == ["recordings", "backup", "homes", "local_mqtt"]
    assert (await flow.async_step_recordings())["step_id"] == "init"


@pytest.mark.asyncio
async def test_local_mqtt_missing_inventory_aborts():
    flow, _, _, coordinator = make_flow()
    coordinator.data["stations"].clear()
    assert (await flow.async_step_local_mqtt())["reason"] == "no_options"


@pytest.mark.asyncio
async def test_local_mqtt_old_firmware_never_writes():
    client = AsyncXSense.__new__(AsyncXSense)
    client.do_thing = AsyncMock()
    with pytest.raises(XSenseError, match="firmware"):
        await client.configure_local_mqtt(
            SimpleNamespace(type="SBS50", data={"sw": "v1.6.9"}),
            enabled=True, host="192.168.1.2", port=1883, username="u", password="p",
        )
    client.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_local_mqtt_requires_account_identity():
    client = AsyncXSense.__new__(AsyncXSense)
    client.user_id_code = None
    client.do_thing = AsyncMock()
    with pytest.raises(XSenseError, match="user ID"):
        await client.configure_local_mqtt(
            SimpleNamespace(type="SBS50", sn="s"), enabled=True,
            host="192.168.1.2", port=1883, username="u", password="p",
        )
    client.do_thing.assert_not_called()


@pytest.mark.asyncio
async def test_local_mqtt_reload_during_configuration_returns_form():
    flow, _, client, _ = make_flow()
    await flow.async_step_local_mqtt({"station": "s"})
    original = flow._local_mqtt_stations()
    flow._local_mqtt_stations = lambda: original
    flow.hass.data["xsense"].clear()
    result = await flow.async_step_local_mqtt_broker({
        "host": "192.168.1.2", "port": 1883, "username": "user", "password": "secret"})
    assert result["errors"] == {"base": "local_mqtt_settings_cloud_required"}
    client.configure_local_mqtt.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("key", [
    "settings_cloud_required", "settings_pending", "settings_disconnected",
    "broker_rejected", "broker_unconfirmed", "broker_firmware_required",
])
async def test_broker_form_preserves_specific_translatable_failures(key, caplog):
    from custom_components.xsense.errors import xsense_error

    flow, entry, client, _ = make_flow()
    await flow.async_step_local_mqtt({"station": "s"})
    client.configure_local_mqtt.side_effect = xsense_error(key, device="SBS50", version="1.7.0")
    result = await flow.async_step_local_mqtt_broker({
        "host": "192.168.1.2", "port": 1883, "username": "user", "password": "private-value",
    })
    assert result["step_id"] == "local_mqtt_broker"
    assert result["errors"] == {"base": f"local_mqtt_{key}"}
    assert "private-value" not in repr(result) + caplog.text
    assert entry.options == {"existing": "kept"}


@pytest.mark.asyncio
async def test_broker_firmware_restriction_is_translated_and_cleans_up_pending_reports():
    from custom_components.xsense.python_xsense.exceptions import FeatureUnavailable

    coordinator, station = make_provisioning_coordinator()
    failure = FeatureUnavailable(
        "Local MQTT requires SBS50 firmware 1.7.0 or newer",
        reason="broker_firmware_required", version="1.7.0",
    )
    coordinator.xsense.configure_local_mqtt = AsyncMock(side_effect=failure)
    with pytest.raises(HomeAssistantError) as error:
        await coordinator.async_configure_local_mqtt(station, **_BROKER_SETTINGS)
    assert error.value.translation_key == "broker_firmware_required"
    assert error.value.translation_placeholders == {"version":"1.7.0"}
    assert error.value.__cause__ is failure
    assert not coordinator._pending_local_mqtt_reports


def make_provisioning_coordinator():
    station = make_station("1234ABCD")
    coordinator = make_coordinator(station)
    coordinator.mqtt_servers[station.house.mqtt_server] = SimpleNamespace(
        connected=True, async_subscribe=AsyncMock(return_value=Mock()),
    )
    coordinator._pending_local_mqtt_reports = {}
    coordinator._async_notify_mqtt_station = Mock()
    return coordinator, station


_BROKER_SETTINGS = {
    "enabled": True, "host": "192.168.1.2", "port": 1883,
    "username": "broker", "password": "test-secret",
}


def test_provisioning_fixture_uses_the_module_patched_by_tests():
    coordinator, _station = make_provisioning_coordinator()
    assert coordinator.async_configure_local_mqtt.__func__.__globals__ is vars(coordinator_module)


@pytest.mark.parametrize(("report", "expected"), [
    ({
        "haEnable": "1", "haIp": "192.168.1.9", "haMqttPort": "1883", "haPassword": "must-not-escape",
    }, (True, ("192.168.1.9", 1883))),
    ({"haEnable": "1", "haIp": "192.168.1.9", "haMqttPort": "1_883"}, (True, None)),
    ({"haEnable": "1", "haIp": "broker.local", "haMqttPort": "1883"}, (True, None)),
    ({"haEnable": "1", "haIp": "192.168.1.9", "haMqttPort": "65536"}, (True, None)),
    ({"haEnable": "0"}, (False, None)),
    ({"linkStatus": "0"}, None),
    (None, None),
])
async def test_local_mqtt_setup_read_returns_only_the_enable_flag_and_endpoint(report, expected):
    coordinator, station = make_provisioning_coordinator()
    coordinator.xsense.get_local_mqtt_settings = AsyncMock(
        return_value={"state": {"reported": report}}
    )
    coordinator.xsense.configure_local_mqtt = AsyncMock()

    assert await coordinator.async_local_mqtt_configuration(station) == expected
    coordinator.xsense.get_local_mqtt_settings.assert_awaited_once_with(station)
    coordinator.xsense.configure_local_mqtt.assert_not_awaited()


async def test_local_mqtt_waits_for_matching_station_receipt_and_isolates_reports():
    coordinator, station = make_provisioning_coordinator()
    posted = asyncio.Event()
    async def send(*_args, **_kwargs):
        posted.set()
        return {}
    coordinator.xsense.configure_local_mqtt = AsyncMock(side_effect=send)
    transport = XSenseMQTT(
        SimpleNamespace(loop=asyncio.get_running_loop()),
        SimpleNamespace(title="Local MQTT test"), SimpleNamespace(client=Mock()),
    )
    transport.on_data = coordinator.async_event_received
    pending = asyncio.create_task(coordinator.async_configure_local_mqtt(station, **_BROKER_SETTINGS))
    station.set_data({"alarmStatus": "1"})
    station.has_alarm = True
    initial = station.data.copy()
    topic = f"$aws/things/{station.shadow_name}/shadow/name"
    def report(shadow, *, retain=False, **values):
        transport._async_mqtt_on_message(
            None, None, SimpleNamespace(
                topic=f"{topic}/{shadow}/update",
                payload=json.dumps({"state": {"reported": values}}).encode(), retain=retain,
            ),
        )

    try:
        await asyncio.wait_for(posted.wait(), 1)
        report("2nd_haparamup", retain=True, stationSN=station.sn, haEnable="1")
        await asyncio.sleep(0)
        assert not pending.done()
        for shadow, values in (
            ("2nd_halinkup", {"stationSN": station.sn, "linkStatus": "0"}),
            ("2nd_haparamup", {"stationSN": "other"}),
            ("2nd_haparamup", {"stationSN": station.sn}),
            ("2nd_haparamup", {"stationSN": station.sn, "time": "20200101000000"}),
            ("2nd_haparamup", {"stationSN": station.sn, "haEnable": "0"}),
        ):
            report(shadow, **values)
            await asyncio.sleep(0)
            assert not pending.done()
        report("2nd_haparamup", stationSN=station.sn, haEnable="1",
               time=coordinator.xsense.configure_local_mqtt.await_args.kwargs["request_time"],
               haPassword=_BROKER_SETTINGS["password"])
        await asyncio.wait_for(pending, 1)
        assert station.data == initial
        assert station.has_alarm is True
        coordinator._async_notify_mqtt_station.assert_not_called()
    finally:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
    assert not coordinator._pending_local_mqtt_reports


async def test_saved_settings_without_fresh_station_link_do_not_complete(monkeypatch):
    coordinator, station = make_provisioning_coordinator()
    monkeypatch.setattr(coordinator_module, "_LOCAL_MQTT_CONFIRM_TIMEOUT", 0.05)
    submitted = None

    async def send(*_args, **kwargs):
        nonlocal submitted
        submitted = kwargs["request_time"]
        return {}

    coordinator.xsense.configure_local_mqtt = AsyncMock(side_effect=send)
    pending = asyncio.create_task(coordinator.async_configure_local_mqtt(station, **_BROKER_SETTINGS))
    topic = f"$aws/things/{station.shadow_name}/shadow/name"
    try:
        async with asyncio.timeout(1):
            while submitted is None:
                if pending.done():
                    await pending
                await asyncio.sleep(0)
        coordinator.async_event_received(
            f"{topic}/2nd_haparamup/update",
            json.dumps({"state": {"reported": {
                "stationSN": station.sn, "haEnable": "1", "time": submitted,
            }}}).encode(),
        )
        coordinator.async_event_received(
            f"{topic}/2nd_halinkup/update",
            json.dumps({"state": {"reported": {
                "stationSN": station.sn, "linkStatus": "0", "time": "20200101000000",
            }}}).encode(),
        )
        with pytest.raises(HomeAssistantError) as error:
            await pending
        assert error.value.translation_key == "broker_unconfirmed"
    finally:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
    assert not coordinator._pending_local_mqtt_reports


@pytest.mark.parametrize("code", [None, 403])
async def test_local_mqtt_cleans_up_timeout_or_rejected_write(monkeypatch, code):
    coordinator, station = make_provisioning_coordinator()
    monkeypatch.setattr(coordinator_module, "_LOCAL_MQTT_CONFIRM_TIMEOUT", 0.02)
    coordinator.xsense.configure_local_mqtt = AsyncMock(return_value={"code": code})
    with pytest.raises(HomeAssistantError) as error:
        await coordinator.async_configure_local_mqtt(station, **_BROKER_SETTINGS)
    assert error.value.translation_key == ("broker_rejected" if code else "broker_unconfirmed")
    assert not coordinator._pending_local_mqtt_reports


async def test_local_mqtt_offline_does_not_send_unconfirmable_write():
    coordinator, station = make_provisioning_coordinator()
    coordinator.xsense.configure_local_mqtt = AsyncMock()
    coordinator.mqtt_servers.clear()
    with pytest.raises(HomeAssistantError) as error:
        await coordinator.async_configure_local_mqtt(station, **_BROKER_SETTINGS)
    assert error.value.translation_key == "settings_cloud_required"
    assert error.value.translation_placeholders == {"device": "SBS50"}
    coordinator.xsense.configure_local_mqtt.assert_not_awaited()


async def test_local_mqtt_does_not_write_before_report_subscription_is_ready():
    coordinator, station = make_provisioning_coordinator()
    mqtt = coordinator.mqtt_servers[station.house.mqtt_server]
    mqtt.async_subscribe.side_effect = HomeAssistantError("MQTT SUBACK rejected")
    coordinator.xsense.configure_local_mqtt = AsyncMock()
    with pytest.raises(HomeAssistantError, match="SUBACK rejected"):
        await coordinator.async_configure_local_mqtt(station, **_BROKER_SETTINGS)
    coordinator.xsense.configure_local_mqtt.assert_not_awaited()
    assert not coordinator._pending_local_mqtt_reports
