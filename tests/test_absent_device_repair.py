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

# --- Batch 2: confirm-time revalidation for the removal repair flow ---

from custom_components.xsense import repairs


def _removal_flow(monkeypatch, *, removable, entry=None):
    entry = entry or SimpleNamespace(
        entry_id="entry-id", runtime_data=SimpleNamespace()
    )
    removed = []

    async def fake_remove(_hass, _entry, device_id):
        removed.append(device_id)
        return True

    monkeypatch.setattr(repairs, "_async_remove_registry_device", fake_remove)
    monkeypatch.setattr(
        repairs,
        "_async_list_removable_devices",
        AsyncMock(return_value=removable),
    )
    monkeypatch.setattr(
        repairs, "async_sync_absent_import_device_repair", AsyncMock()
    )
    flow = repairs._not_imported_devices_repair_flow()()
    flow.hass = SimpleNamespace(
        config_entries=SimpleNamespace(async_get_entry=lambda _eid: entry)
    )
    flow.data = {
        "entry_id": "entry-id",
        "devices": json.dumps(
            [{"device_id": "stale-id", "name": "Old hub"}]
        ),
    }
    return flow, removed


@pytest.mark.asyncio
async def test_repair_confirm_skips_device_that_reappeared(monkeypatch):
    # At confirm time the device is back in the current inventory, so the
    # recomputed removable list no longer contains it.
    flow, removed = _removal_flow(monkeypatch, removable=[])

    result = await flow.async_step_confirm(user_input={})

    assert removed == []
    assert result["data"]["skipped_device_ids"] == ["stale-id"]
    assert result["data"]["removed_device_ids"] == []


@pytest.mark.asyncio
async def test_repair_confirm_removes_still_removable_device(monkeypatch):
    flow, removed = _removal_flow(
        monkeypatch, removable=[{"device_id": "stale-id", "name": "Old hub"}]
    )

    result = await flow.async_step_confirm(user_input={})

    assert removed == ["stale-id"]
    assert result["data"]["removed_device_ids"] == ["stale-id"]
    assert result["data"]["skipped_device_ids"] == []


def _registry_fakes(monkeypatch, device, entities):
    device_registry = SimpleNamespace(
        async_get=lambda _device_id: device,
        async_remove_device=lambda _device_id: (_ for _ in ()).throw(
            AssertionError("shared device must not be removed")
        ),
    )
    entity_registry = SimpleNamespace(
        async_entries_for_device=lambda _device_id: entities,
        async_remove=lambda _entity_id: None,
    )
    monkeypatch.setattr(
        "homeassistant.helpers.device_registry.async_get",
        lambda _hass: device_registry,
    )
    monkeypatch.setattr(
        "homeassistant.helpers.entity_registry.async_get",
        lambda _hass: entity_registry,
    )
    return device_registry


@pytest.mark.asyncio
async def test_remove_registry_device_refuses_shared_device(monkeypatch):
    device = SimpleNamespace(
        id="shared-id", config_entries={"entry-id", "other-entry"}
    )
    _registry_fakes(monkeypatch, device, [])

    entry = SimpleNamespace(entry_id="entry-id")
    assert await repairs._async_remove_registry_device(
        SimpleNamespace(), entry, "shared-id"
    ) is False


@pytest.mark.asyncio
async def test_remove_registry_device_refuses_device_with_other_entry_entities(monkeypatch):
    device = SimpleNamespace(id="shared-id", config_entries={"entry-id"})
    entities = [
        SimpleNamespace(entity_id="sensor.theirs", config_entry_id="other-entry")
    ]
    _registry_fakes(monkeypatch, device, entities)

    entry = SimpleNamespace(entry_id="entry-id")
    assert await repairs._async_remove_registry_device(
        SimpleNamespace(), entry, "shared-id"
    ) is False


@pytest.mark.asyncio
async def test_remove_registry_device_removes_unshared_device(monkeypatch):
    removed_devices, removed_entities = [], []
    device = SimpleNamespace(id="own-id", config_entries={"entry-id"})
    device_registry = SimpleNamespace(
        async_get=lambda _device_id: device,
        async_remove_device=removed_devices.append,
    )
    entity_registry = SimpleNamespace(
        async_entries_for_device=lambda _device_id: [
            SimpleNamespace(entity_id="sensor.mine", config_entry_id="entry-id")
        ],
        async_remove=removed_entities.append,
    )
    monkeypatch.setattr(
        "homeassistant.helpers.device_registry.async_get",
        lambda _hass: device_registry,
    )
    monkeypatch.setattr(
        "homeassistant.helpers.entity_registry.async_get",
        lambda _hass: entity_registry,
    )

    entry = SimpleNamespace(entry_id="entry-id")
    assert await repairs._async_remove_registry_device(
        SimpleNamespace(), entry, "own-id"
    ) is True
    assert removed_entities == ["sensor.mine"]
    assert removed_devices == ["own-id"]
