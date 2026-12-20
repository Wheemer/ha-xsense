"""Config-entry runtime storage for the X-Sense integration."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN


def get_entry_coordinator(hass: HomeAssistant, entry_id: str) -> Any:
    """Return the loaded coordinator for one config entry."""
    config_entries = getattr(hass, "config_entries", None)
    getter = getattr(config_entries, "async_get_entry", None)
    if callable(getter):
        entry = getter(entry_id)
        runtime = getattr(entry, "runtime_data", None) if entry is not None else None
        if runtime is not None:
            return runtime
    domain_data = hass.data.get(DOMAIN, {})
    if isinstance(domain_data, dict):
        return domain_data.get(entry_id)
    return None


def set_entry_coordinator(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: Any
) -> None:
    """Store the coordinator on the config entry runtime data."""
    entry.runtime_data = coordinator
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator


def clear_entry_coordinator(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: Any | None = None
) -> Any:
    """Remove the coordinator from runtime data and the domain map."""
    runtime = getattr(entry, "runtime_data", None)
    if coordinator is None or runtime is coordinator or runtime is None:
        try:
            entry.runtime_data = None
        except (AttributeError, TypeError):
            pass
    domain_data = hass.data.get(DOMAIN)
    current = None
    if isinstance(domain_data, dict):
        current = domain_data.get(entry.entry_id)
        if coordinator is None or current is coordinator:
            domain_data.pop(entry.entry_id, None)
    return runtime if runtime is not None else current
