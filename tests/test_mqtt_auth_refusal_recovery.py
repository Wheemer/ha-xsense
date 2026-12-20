"""Authorization refusal retries without retiring the MQTT client."""

from types import SimpleNamespace
import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from custom_components.xsense import mqtt
from custom_components.xsense.python_xsense.exceptions import APIFailure
from test_mqtt_lifecycle import client


@pytest.mark.asyncio
@pytest.mark.parametrize("reason_code", [134, 135])
async def test_refusal_refreshes_once_and_cooldown_prevents_repeated_exchanges(monkeypatch, reason_code):
    connection, broker = client()
    connection._async_connection_result = Mock()
    connection.async_get_signer = AsyncMock(return_value=object())
    connection.mqtt_helper.prepare_connection = Mock()
    connection._async_run_connection_job = AsyncMock()
    now = 1000.0
    monkeypatch.setattr(mqtt, "monotonic", lambda: now)
    reason = mqtt.mqtt.ReasonCode(mqtt.mqtt.PacketTypes.CONNACK, identifier=reason_code)
    broker.on_connect(broker, None, None, reason, None)
    assert connection._should_reconnect and not connection._message_dispatch_stopped
    connection._async_connection_result.assert_called_once_with(False)
    await connection._async_prepare_connection()
    connection.async_get_signer.assert_awaited_once_with(True, True)
    broker.on_connect(broker, None, None, reason, None)
    for _ in range(3):
        with pytest.raises(APIFailure, match="cooldown"):
            await connection._async_prepare_connection()
    assert connection.async_get_signer.await_count == 1
    now += mqtt.MQTT_CREDENTIAL_REFRESH_COOLDOWN
    await connection._async_prepare_connection()
    assert connection.async_get_signer.await_count == 2
    connection.config_entry.async_create_background_task = Mock(side_effect=lambda hass, coro, **kwargs: coro.close())
    broker.on_connect(broker, None, None, mqtt.mqtt.ReasonCode(mqtt.mqtt.PacketTypes.CONNACK, identifier=0), None)
    assert connection.connected and not connection._auth_refused


@pytest.mark.asyncio
async def test_failed_auth_exchange_remains_rate_limited_and_unload_stays_stopped(monkeypatch):
    connection, broker = client()
    connection._auth_refused = True
    connection.async_get_signer = AsyncMock(side_effect=APIFailure("exchange unavailable"))
    connection._async_run_connection_job = AsyncMock()
    monkeypatch.setattr(mqtt, "monotonic", lambda: 1000)
    with pytest.raises(APIFailure, match="exchange unavailable"):
        await connection._async_prepare_connection()
    with pytest.raises(APIFailure, match="cooldown"):
        await connection._async_prepare_connection()
    connection.async_get_signer.assert_awaited_once()
    connection._should_reconnect = False
    connection._async_connection_result = Mock()
    reason = mqtt.mqtt.ReasonCode(mqtt.mqtt.PacketTypes.CONNACK, identifier=135)
    broker.on_connect(broker, None, None, reason, None)
    connection._async_connection_result.assert_not_called()


@pytest.mark.asyncio
async def test_normal_retry_worker_recovers_and_dispatches_after_auth_refusal(monkeypatch):
    connection, broker = client()
    tasks = []
    loop = asyncio.get_running_loop()
    def background(hass, coro, name=None):
        task = loop.create_task(coro)
        tasks.append(task)
        return task
    connection.config_entry.async_create_background_task = background
    connection.async_get_signer = AsyncMock(return_value=object())
    connection.mqtt_helper.prepare_connection = Mock()
    connection._async_run_connection_job = AsyncMock()
    connection._async_perform_subscriptions = AsyncMock()
    receive = connection.on_data = Mock()
    connected = asyncio.Event()
    original_sleep = asyncio.sleep
    async def quick_sleep(delay):
        await original_sleep(0)
    monkeypatch.setattr(mqtt.asyncio, "sleep", quick_sleep)
    def accept():
        broker.on_connect(broker, None, None,
            mqtt.mqtt.ReasonCode(mqtt.mqtt.PacketTypes.CONNACK, identifier=0), None)
        connected.set()
    async def open_connection():
        await connection._async_prepare_connection()
        loop.call_soon(accept)
        return mqtt.mqtt.MQTT_ERR_SUCCESS
    connection._async_open_connection = AsyncMock(side_effect=open_connection)
    try:
        broker.on_connect(broker, None, None,
            mqtt.mqtt.ReasonCode(mqtt.mqtt.PacketTypes.CONNACK, identifier=135), None)
        await asyncio.wait_for(connected.wait(), 1)
        assert connection.connected
        connection.async_get_signer.assert_awaited_once_with(True, True)
        broker.on_message(broker, None, SimpleNamespace(topic="home/alarm", payload=b"active", retain=False))
        await original_sleep(0)
        receive.assert_called_once_with("home/alarm", b"active")
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
