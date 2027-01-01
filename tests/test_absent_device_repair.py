"""Repair issue when multi-home selection leaves stale registry devices."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.xsense.repairs import (
    ABSENT_IMPORT_DEVICES_REPAIR_PREFIX,
    async_sync_absent_import_device_repair,
)


@pytest.mark.asyncio
async def test_sync_creates_fixable_issue(monkeypatch):
    created: list[dict] = []

    def track_create(_hass, _domain, _issue_id, **kwargs):
        created.append(kwargs)

    monkeypatch.setattr(
        "homeassistant.helpers.issue_registry.async_create_issue",
        track_create,
    )
    monkeypatch.setattr(
        "homeassistant.helpers.issue_registry.async_delete_issue",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "custom_components.xsense.house_selection.enabled_house_ids_for_entry",
        lambda _entry: frozenset({"keep"}),
    )
    monkeypatch.setattr(
        "custom_components.xsense.repairs._async_list_removable_devices",
        AsyncMock(return_value=[{"device_id": "stale-id", "name": "Old hub"}]),
    )

    entry = SimpleNamespace(entry_id="entry-id", data={"house_ids": ["keep"]})
    coordinator = object()
    await async_sync_absent_import_device_repair(SimpleNamespace(), entry, coordinator)

    assert len(created) == 1
    assert created[0]["is_fixable"] is True
    assert created[0]["translation_key"] == "not_imported_devices"
    assert json.loads(created[0]["data"]["devices"])[0]["device_id"] == "stale-id"


@pytest.mark.asyncio
async def test_sync_clears_issue_for_legacy_all_homes_entries(monkeypatch):
    deleted: list[str] = []

    def track_delete(_hass, _domain, issue_id, **kwargs):
        deleted.append(issue_id)

    monkeypatch.setattr(
        "homeassistant.helpers.issue_registry.async_delete_issue",
        track_delete,
    )
    monkeypatch.setattr(
        "homeassistant.helpers.issue_registry.async_create_issue",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("legacy entries should not create repairs")
        ),
    )
    monkeypatch.setattr(
        "custom_components.xsense.house_selection.enabled_house_ids_for_entry",
        lambda _entry: None,
    )

    entry = SimpleNamespace(entry_id="entry-id", data={})
    await async_sync_absent_import_device_repair(
        SimpleNamespace(), entry, SimpleNamespace()
    )
    assert deleted == [f"{ABSENT_IMPORT_DEVICES_REPAIR_PREFIX}entry-id"]