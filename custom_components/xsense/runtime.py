"""Config-entry runtime storage for the X-Sense integration."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN


def _config_entry(hass: HomeAssistant, entry_id: str) -> Any:
    """Return one config entry when the entry manager can look it up."""
    config_entries = getattr(hass, "config_entries", None)
    getter = getattr(config_entries, "async_get_entry", None)
    if callable(getter):
        return getter(entry_id)
    return None


def get_entry_coordinator(hass: HomeAssistant, entry_id: str) -> Any:
    """Return the loaded coordinator for one config entry."""
    entry = _config_entry(hass, entry_id)
    runtime = getattr(entry, "runtime_data", None) if entry is not None else None
    if runtime is not None:
        return runtime
    domain_data = hass.data.get(DOMAIN, {})
    if isinstance(domain_data, dict):
        value = domain_data.get(entry_id)
        if value is not None:
            return value
    return None


def iter_loaded_coordinators(hass: HomeAssistant) -> list[tuple[str, Any]]:
    """Return loaded coordinators from runtime data, with a test fallback."""
    loaded: dict[str, Any] = {}
    config_entries = getattr(hass, "config_entries", None)
    entries_fn = getattr(config_entries, "async_entries", None)
    if callable(entries_fn):
        for entry in entries_fn(DOMAIN):
            runtime = getattr(entry, "runtime_data", None)
            if runtime is not None:
                loaded[entry.entry_id] = runtime
    domain_data = hass.data.get(DOMAIN, {})
    if isinstance(domain_data, dict):
        for entry_id, value in domain_data.items():
            if (
                entry_id not in loaded
                and isinstance(entry_id, str)
                and not entry_id.startswith("_")
                and hasattr(value, "data")
            ):
                loaded[entry_id] = value
    return list(loaded.items())


def set_entry_coordinator(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: Any
) -> None:
    """Store the coordinator on the config entry runtime data."""
    entry.runtime_data = coordinator


def clear_entry_coordinator(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: Any | None = None
) -> Any:
    """Remove the coordinator from runtime data."""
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
        if current is not None and (
            coordinator is None or current is coordinator or current is runtime
        ):
            domain_data.pop(entry.entry_id, None)
    return runtime if runtime is not None else current
