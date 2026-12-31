"""Helpers for limiting discovery to selected X-Sense homes."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry

from .const import CONF_HOUSE_IDS


def normalize_house_ids(values: Any) -> list[str]:
    """Return stable string house IDs from config-flow or API values."""
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple, set, frozenset)):
        return []
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        if item is None or item == "":
            continue
        house_id = str(item)
        if house_id not in seen:
            seen.add(house_id)
            result.append(house_id)
    return result


def enabled_house_ids_for_entry(entry: ConfigEntry) -> frozenset[str] | None:
    """Return enabled IDs, or None when legacy entries should load every home."""
    raw = entry.data.get(CONF_HOUSE_IDS)
    if raw is None:
        return None
    normalized = normalize_house_ids(raw)
    if not normalized:
        return frozenset()
    return frozenset(normalized)


def parse_house_rows(rows: Any) -> list[dict[str, str]]:
    """Normalize the X-Sense house list returned by API 102007."""
    if not isinstance(rows, list):
        return []
    houses: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        house_id = row.get("houseId")
        if house_id in (None, ""):
            continue
        house_name = row.get("houseName")
        if not isinstance(house_name, str) or not house_name.strip():
            house_name = str(house_id)
        houses.append({"house_id": str(house_id), "house_name": house_name.strip()})
    return houses
