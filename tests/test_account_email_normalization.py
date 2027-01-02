"""Canonical account IDs through real Core setup, reauth and reconfigure helpers."""

from types import MappingProxyType
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import AbortFlow
from homeassistant import loader

from custom_components.xsense import config_flow
from custom_components.xsense.const import CONF_HOUSE_IDS


async def make_flow(tmp_path, monkeypatch, source="user", existing=None):
    hass = HomeAssistant(str(tmp_path))
    loader.async_setup(hass)
    hass.config_entries = ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    monkeypatch.setattr(hass.config_entries, "async_setup", AsyncMock(return_value=True))
    entry = None
    if existing:
        entry = ConfigEntry(version=1, minor_version=1, domain="xsense", title="Account",
                            data={"email": existing, "password": "old-fixture"},
                            options={"backup_panel_enabled": True}, source="user",
                            unique_id=existing, discovery_keys=MappingProxyType({}), subentries_data=[])
        await hass.config_entries.async_add(entry)
    flow = config_flow.XSenseConfigFlow()
    flow.hass = hass
    flow.handler = "xsense"
    flow.flow_id = "fixture-flow"
    flow.context = {"source": source}
    if entry:
        flow.context["entry_id"] = entry.entry_id
    validate = AsyncMock(return_value={"title": "Account"})
    list_houses = AsyncMock(
        return_value=(
            {"title": "Account"},
            [{"house_id": "house-1", "house_name": "Home"}],
        )
    )
    monkeypatch.setattr(config_flow, "validate_input", validate)
    monkeypatch.setattr(config_flow, "async_list_account_houses", list_houses)
    return hass, flow, entry, validate, list_houses


@pytest.mark.asyncio
async def test_setup_saves_canonical_email_and_unique_id(tmp_path, monkeypatch):
    hass, flow, _, validate, list_houses = await make_flow(tmp_path, monkeypatch)
    try:
        result = await flow.async_step_user({"email": " Steve@Example.com ", "password": "fixture"})
        assert result["type"] == "create_entry"
        assert result["data"]["email"] == flow.unique_id == "steve@example.com"
        list_houses.assert_awaited_once_with(hass, "steve@example.com", "fixture")
        assert result["data"][CONF_HOUSE_IDS] == ["house-1"]
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("existing", ["steve@example.com", " Steve@Example.com "])
async def test_duplicate_account_is_not_created_for_different_casing(tmp_path, monkeypatch, existing):
    hass, flow, entry, _, _ = await make_flow(tmp_path, monkeypatch, existing=existing)
    try:
        with pytest.raises(AbortFlow, match="already_configured"):
            await flow.async_step_user({"email": "STEVE@EXAMPLE.COM", "password": "fixture"})
        assert entry.unique_id == existing
        assert len(hass.config_entries.async_entries("xsense")) == 1
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["reauth", "reconfigure"])
@pytest.mark.parametrize("existing", ["steve@example.com", " Steve@Example.com "])
async def test_credential_updates_match_existing_case_insensitively(tmp_path, monkeypatch, source, existing):
    hass, flow, entry, validate, list_houses = await make_flow(tmp_path, monkeypatch, source, existing)
    identity = entry.entry_id
    update = Mock(wraps=hass.config_entries.async_update_entry)
    monkeypatch.setattr(hass.config_entries, "async_update_entry", update)
    try:
        method = flow.async_step_reauth_confirm if source == "reauth" else flow.async_step_reconfigure
        result = await method({"email": " STEVE@EXAMPLE.COM ", "password": "new-fixture"})
        assert result["reason"] == source + "_successful"
        assert entry.entry_id == identity and entry.unique_id == "steve@example.com"
        assert entry.data == {"email": "steve@example.com", "password": "new-fixture"}
        assert entry.options == {"backup_panel_enabled": True}
        assert update.call_count == 1
        # Reauth/reconfigure validate via the house-listing call so the
        # previously selected homes can be checked in the same login.
        list_houses.assert_awaited_once_with(hass, "steve@example.com", "new-fixture")
    finally:
        await hass.async_stop(force=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["reauth", "reconfigure"])
async def test_different_account_still_cannot_replace_existing_entry(tmp_path, monkeypatch, source):
    hass, flow, entry, _, _ = await make_flow(tmp_path, monkeypatch, source, "steve@example.com")
    before = dict(entry.data)
    try:
        method = flow.async_step_reauth_confirm if source == "reauth" else flow.async_step_reconfigure
        with pytest.raises(AbortFlow, match="unique_id_mismatch"):
            await method({"email": "other@example.com", "password": "fixture"})
        assert dict(entry.data) == before
    finally:
        await hass.async_stop(force=True)
