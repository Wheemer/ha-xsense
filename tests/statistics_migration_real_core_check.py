"""Prove Core removes Statistics entries when migration deletes their source."""

import asyncio
import tempfile
from unittest.mock import AsyncMock, patch

from homeassistant.components import statistics
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.loader import async_setup as setup_loader

from migration_real_registry_check import entry
from custom_components.xsense.migration_http import export_snapshot


async def main():
    with tempfile.TemporaryDirectory() as directory:
        hass = HomeAssistant(directory)
        setup_loader(hass)
        hass.config_entries = ConfigEntries(hass, {})
        await hass.config_entries.async_initialize()
        dr.async_setup(hass)
        await dr.async_load(hass)
        await er.async_load(hass)
        from pathlib import Path
        Path(directory, "configuration.yaml").write_text("{}\n")
        account = entry("source")
        await hass.config_entries.async_add(account)
        registry = er.async_get(hass)
        source = registry.async_get_or_create("sensor", "xsense", "temperature", config_entry=account)
        helpers = []
        with patch.object(ConfigEntries, "async_forward_entry_setups", new=AsyncMock()):
            for index in range(11):
                helper = ConfigEntry(
                    version=1, minor_version=3, domain="statistics", title=f"Statistics {index}",
                    data={}, options={"entity_id": source.entity_id, "name": f"Statistics {index}",
                                      "state_characteristic": "mean"},
                    source="user", unique_id=None, discovery_keys={}, subentries_data=[],
                )
                await hass.config_entries.async_add(helper)
                await statistics.async_setup_entry(hass, helper)
                helpers.append(helper.entry_id)
            snapshot = await export_snapshot(hass, account)
            assert len(snapshot["entities"]) == 1
            assert "helpers" not in snapshot
            assert all(hass.config_entries.async_get_entry(identifier) for identifier in helpers)
            await hass.config_entries.async_remove(account.entry_id)
            await hass.async_block_till_done()
            assert registry.async_get(source.entity_id) is None
            assert all(hass.config_entries.async_get_entry(identifier) is None for identifier in helpers)
            replacement = entry("replacement")
            await hass.config_entries.async_add(replacement)
            recovered = registry.async_get_or_create(
                "sensor", "xsense", "temperature", config_entry=replacement,
                suggested_object_id=source.entity_id.split(".", 1)[1],
            )
            assert recovered.entity_id == source.entity_id
            assert all(hass.config_entries.async_get_entry(identifier) is None for identifier in helpers)
        await hass.async_stop(force=True)
        hass = HomeAssistant(directory)
        setup_loader(hass)
        hass.config_entries = ConfigEntries(hass, {})
        await hass.config_entries.async_initialize()
        assert all(hass.config_entries.async_get_entry(identifier) is None for identifier in helpers)
        await hass.async_stop(force=True)
        print("Core deleted all 11 Statistics helper entries on source removal; X-Sense export does not restore them")


if __name__ == "__main__":
    asyncio.run(main())
