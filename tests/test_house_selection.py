"""House selection helpers and discovery filtering."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.xsense.const import CONF_HOUSE_IDS
from custom_components.xsense.house_selection import (
    enabled_house_ids_for_entry,
    normalize_house_ids,
    parse_house_rows,
)
from custom_components.xsense.python_xsense.async_xsense import AsyncXSense


def test_normalize_house_ids_coerces_integers_and_dedupes():
    assert normalize_house_ids([1234, "1234", 99, None, ""]) == ["1234", "99"]


def test_parse_house_rows_accepts_integer_ids():
    assert parse_house_rows([
        {"houseId": 77, "houseName": "Garage"},
        {"houseId": "", "houseName": "Skip"},
    ]) == [{"house_id": "77", "house_name": "Garage"}]


def test_enabled_house_ids_for_entry_defaults_to_all_legacy_entries():
    from homeassistant.const import CONF_EMAIL

    entry = SimpleNamespace(data={CONF_EMAIL: "a@example.com"})
    assert enabled_house_ids_for_entry(entry) is None


def test_enabled_house_ids_for_entry_respects_configured_subset():
    entry = SimpleNamespace(data={CONF_HOUSE_IDS: ["alpha", 77]})
    assert enabled_house_ids_for_entry(entry) == frozenset({"alpha", "77"})


@pytest.mark.asyncio
async def test_load_all_skips_unselected_homes():
    client = AsyncXSense.__new__(AsyncXSense)
    client.enabled_house_ids = frozenset({"keep"})
    client.signer = object()
    client.get_houses = AsyncMock(return_value=[
        {
            "houseId": "keep",
            "houseName": "Keep",
            "houseRegion": "us",
            "mqttRegion": "us",
            "mqttServer": "mqtt.example",
        },
        {
            "houseId": "skip",
            "houseName": "Skip",
            "houseRegion": "us",
            "mqttRegion": "us",
            "mqttServer": "mqtt.other",
        },
    ])
    client.get_rooms = AsyncMock(return_value=None)
    client.get_stations = AsyncMock(return_value={"stations": [], "cameras": []})

    await AsyncXSense.load_all(client)

    assert set(client.houses) == {"keep"}
    assert client.get_rooms.await_count == 1
    assert client.get_stations.await_count == 1
