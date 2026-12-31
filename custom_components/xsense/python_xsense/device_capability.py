"""APK 7358 device HA MQTT capability (`2nd_capability` / DeviceCapability.ha)."""

from __future__ import annotations

from typing import Any

from .station import Station

# Mirrors p148l2/c.isCapabilityShadowSupported (SBS0A and XCG0A-iA always; others runtime-registered).
_CAPABILITY_SHADOW_DEVICE_TYPES = frozenset({"SBS0A", "XCG0A-iA", "SBS50"})

LOCAL_MQTT_HUB_TYPES = frozenset({"SBS50", "SBS0A"})


def is_capability_shadow_supported(device_type: str | None) -> bool:
    if not device_type or not str(device_type).strip():
        return False
    return device_type.strip().upper() in _CAPABILITY_SHADOW_DEVICE_TYPES


def _typed_supported(value: dict[str, Any] | None) -> bool | None:
    if not isinstance(value, dict):
        return None
    raw = value.get("supported")
    if raw in (None, ""):
        return None
    if str(raw) == "1":
        return True
    if str(raw) == "0":
        return False
    return None


def parse_capability_reported(payload: Any) -> dict[str, Any] | None:
    """Parse a thing shadow JSON body into reported capability fields."""
    if not isinstance(payload, dict):
        return None
    state = payload.get("state")
    if isinstance(state, dict):
        reported = state.get("reported")
        if isinstance(reported, dict):
            return reported
        desired = state.get("desired")
        if isinstance(desired, dict):
            return desired
    return payload if isinstance(payload, dict) else None


def ha_supported_from_reported(reported: dict[str, Any] | None) -> bool | None:
    if not isinstance(reported, dict):
        return None
    return _typed_supported(reported.get("ha"))


def station_firmware_version_code(station: Station) -> int | None:
    firmware = str((getattr(station, "data", None) or {}).get("sw") or "")
    parts = firmware.lstrip("vV").replace(".", "")
    if not parts.isdigit() or len(parts) < 3:
        return None
    try:
        return int(parts)
    except ValueError:
        return None


def hub_supports_ha_firmware(station: Station) -> bool:
    """Mirror S2/f.isSupportSbs50Sw (SBS0A >= 100, SBS50 >= 170)."""
    code = station_firmware_version_code(station)
    if code is None:
        return False
    if station.type == "SBS0A":
        return code >= 100
    if station.type == "SBS50":
        return code >= 170
    return False


def supports_ha_or_firmware(
    device_type: str | None,
    capability_ha: bool | None,
    station: Station,
) -> bool:
    """Mirror p148l2/c.supportsHaOrFirmware."""
    if not is_capability_shadow_supported(device_type):
        return hub_supports_ha_firmware(station)
    if capability_ha is not None:
        return capability_ha
    return hub_supports_ha_firmware(station)