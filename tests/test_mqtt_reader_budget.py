"""Bound real Paho reads even when many QoS messages are in flight."""

import asyncio
import socket
from types import SimpleNamespace

import paho.mqtt.client as paho
import pytest
from test_mqtt_callback_pipeline import publish_packet

from custom_components.xsense.mqtt import XSenseMQTT
from custom_components.xsense.python_xsense.mqtt_helper import MQTTHelper


@pytest.mark.asyncio
async def test_reader_budget_applies_to_ignored_packets_and_inflight_messages():
    helper = MQTTHelper(None, SimpleNamespace())
    client = helper.client
    reader = XSenseMQTT(SimpleNamespace(loop=asyncio.get_running_loop()),
                        SimpleNamespace(title="Reader budget"), helper)
    reader.init_client()
    delivered = []
    reader.on_data = lambda topic, payload: delivered.append(payload)
    left, right = socket.socketpair()
    left.setblocking(False)
    client._sock = left
    for mid in range(1, 501):
        message = paho.MQTTMessage(mid)
        message.qos = 1
        message.state = paho.mqtt_ms_wait_for_puback
        client._out_messages[mid] = message
    packets_read = []
    packet_read = client._packet_read

    def trace_packet():
        packets_read.append(True)
        return packet_read()

    client._packet_read = trace_packet
    try:
        right.sendall(b"".join(
            publish_packet("test/update/accepted", {"sequence": i}) for i in range(100)
        ) + publish_packet("test", {"alarm": 1}))
        reader._async_reader_callback(client)
        assert len(packets_read) == 1
        assert not delivered
        heartbeat = []
        reader.loop.call_soon(lambda: heartbeat.append(len(packets_read)))
        for _ in range(210):
            await asyncio.sleep(0)
        assert heartbeat and heartbeat[0] <= 2
        assert delivered == [b'{"alarm": 1}']
        assert reader._reader_resume_handle is None
    finally:
        if reader._reader_resume_handle:
            reader._reader_resume_handle.cancel()
        client._sock = None
        left.close()
        right.close()


@pytest.mark.asyncio
async def test_bounded_reader_preserves_fifo_and_puback_across_partial_packets():
    helper = MQTTHelper(None, SimpleNamespace())
    client = helper.client
    reader = XSenseMQTT(SimpleNamespace(loop=asyncio.get_running_loop()),
                        SimpleNamespace(title="Ordered reader"), helper)
    reader.init_client()
    delivered = []
    reader.on_data = lambda topic, payload: delivered.append(payload)
    left, right = socket.socketpair()
    left.setblocking(False)
    client._sock = left
    completed = reader.loop.create_future()
    reader._pending_operations[7] = completed
    message = paho.MQTTMessage(7)
    message.qos = 1
    message.state = paho.mqtt_ms_wait_for_puback
    client._out_messages[7] = message
    packet = publish_packet("test", {"alarm": 1})
    try:
        right.sendall(packet[:3])
        reader._async_reader_callback(client)
        assert not delivered
        right.sendall(packet[3:] + b"\x40\x02\x00\x07" +
                      publish_packet("test", {"alarm": 0}))
        for _ in range(12):
            reader._async_reader_callback(client)
            await asyncio.sleep(0)
        assert delivered == [b'{"alarm": 1}', b'{"alarm": 0}']
        assert completed.done()
        assert 7 not in client._out_messages
        assert reader.callback_diagnostics["max_messages_per_read"] == 1
        assert reader.callback_diagnostics["max_queued_messages"] == 1
        assert reader._reader_resume_handle is None
    finally:
        if reader._reader_resume_handle:
            reader._reader_resume_handle.cancel()
        client._sock = None
        left.close()
        right.close()
