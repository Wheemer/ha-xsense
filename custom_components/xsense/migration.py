"""Versioned, conservative migration planning; never edits Marketplace storage."""

from __future__ import annotations

from copy import deepcopy

FORMAT = "xsense-migration"
VERSION = 2
ENTITY_FIELDS = (
    "name", "icon", "area_id", "labels", "aliases", "device_class",
    "disabled_by", "hidden_by", "categories",
)
DEVICE_FIELDS = ("name_by_user", "area_id", "labels", "disabled_by")
OPTION_KEYS = frozenset({
    "backup_panel_enabled",
    "recording_cache_mode", "recording_media_sync_enabled",
    "recording_media_sync_hours", "recording_media_storage_path",
    "recording_cache_retention_days", "recording_cache_max_size_mb",
    "recording_notification_quality", "recording_media_days_order",
    "recording_media_clips_order", "local_mqtt_only", "local_mqtt_stations",
})


class MigrationError(ValueError):
    """The migration cannot proceed without risking existing configuration."""


def settings(options):
    """Export explicitly supported options only, never account credentials."""
    return deepcopy({key: value for key, value in options.items() if key in OPTION_KEYS})


def _unique(items, key, description):
    result = {}
    for item in items:
        identity = key(item)
        if not identity or identity in result:
            raise MigrationError(f"Missing or ambiguous {description}")
        result[identity] = item
    return result


def _entity_key(item):
    return item["entity_id"].split(".", 1)[0], item["unique_id"]


def legacy_alarm_snapshot(source, current, stations, occupied_entity_ids, *, stable_device_ids=None):
    """Plan restoration of known legacy SBS50 registry entries, not live controls."""
    result = {**current, "entities": list(current["entities"])}
    existing = {_entity_key(item) for item in current["entities"]}
    old_devices = {item["id"]: item for item in source["devices"]}
    restorations = []
    from .entity import _serial_identity
    stable_device_ids = stable_device_ids or {}
    for old in source["entities"]:
        identity = _entity_key(old)
        if identity in existing or identity[0] != "alarm_control_panel":
            continue
        parent = old_devices.get(old.get("device_id"))
        if parent is None:
            continue
        identifiers = {tuple(pair) for pair in parent["identifiers"] if pair[0] == "xsense"}
        parents = [item for item in current["devices"]
                   if identifiers & {tuple(pair) for pair in item["identifiers"]}]
        if len(parents) != 1:
            continue
        target = parents[0]
        target_identifiers = {tuple(pair) for pair in target["identifiers"]}
        matches = [station for station in stations
                   if station.type == "SBS50" and station.sn
                   and ("xsense", stable_device_ids.get(_serial_identity(station), station.entity_id)) in target_identifiers
                   and identity[1] == f"{station.sn}_alarm"]
        if len(matches) != 1:
            continue
        # Current security stations must be discovered by the real platform.
        # Only the removed smoke-only legacy panel needs registry preservation.
        from .alarm_control_panel import station_supports_alarm_panel
        if station_supports_alarm_panel(matches[0]):
            continue
        if old["entity_id"] in occupied_entity_ids:
            raise MigrationError(f"Entity ID already occupied: {old['entity_id']}")
        record = {
            "id": f"legacy:{old['id']}", "unique_id": old["unique_id"],
            "entity_id": old["entity_id"], "device_id": target["id"],
            "name": None, "icon": None, "area_id": None, "labels": [],
            "aliases": [], "device_class": None, "disabled_by": None,
            "hidden_by": None, "categories": {}, "options": {},
        }
        result["entities"].append(record)
        restorations.append(record)
        existing.add(identity)
    return result, restorations


def _xsense_identifier_set(device):
    return {tuple(pair) for pair in device.get("identifiers", []) if pair[0] == "xsense"}


def _serial_prefix_from_unique_id(unique_id):
    if not isinstance(unique_id, str) or "_" not in unique_id:
        return None
    prefix = unique_id.split("_", 1)[0]
    return prefix or None


def _registry_serial_tokens(device):
    tokens = set()
    for _domain, value in device.get("identifiers", []):
        if not isinstance(value, str) or not value:
            continue
        tokens.add(value)
        for separator in (":", "-"):
            if separator in value:
                tokens.add(value.rsplit(separator, 1)[-1])
    return tokens


def _resolve_current_device_for_export_entity(old, source, current):
    """Match export entities to the current registry device when IDs rolled."""
    device_id = old.get("device_id")
    if not device_id:
        return None
    old_devices = {item["id"]: item for item in source["devices"]}
    parent = old_devices.get(device_id)
    if parent is None:
        return None
    identifiers = _xsense_identifier_set(parent)
    if identifiers:
        matches = [
            item for item in current["devices"]
            if identifiers & _xsense_identifier_set(item)
        ]
        if len(matches) == 1:
            return matches[0]
    serial = _serial_prefix_from_unique_id(old.get("unique_id"))
    if serial is None:
        return None
    matches = [
        item for item in current["devices"]
        if serial in _registry_serial_tokens(item)
    ]
    if len(matches) == 1:
        return matches[0]
    return None


def unprovided_entity_snapshot(source, current, occupied_entity_ids):
    """Preview registry-only preservation; restoration requires explicit consent."""
    from homeassistant.core import valid_entity_id

    result = {**current, "entities": list(current["entities"])}
    existing = {_entity_key(item) for item in current["entities"]}
    old_devices = {item["id"]: item for item in source["devices"]}
    restorations = []
    for old in source["entities"]:
        identity = _entity_key(old)
        if identity in existing:
            continue
        if not valid_entity_id(old["entity_id"]) or not isinstance(old["unique_id"], str) or not old["unique_id"]:
            raise MigrationError("Invalid exported entity identity")
        target = _resolve_current_device_for_export_entity(old, source, current)
        if target is None:
            continue
        if old["entity_id"] in occupied_entity_ids:
            raise MigrationError(f"Entity ID already occupied: {old['entity_id']}")
        record = {
            "id": f"unprovided:{old['id']}", "unique_id": old["unique_id"],
            "entity_id": old["entity_id"], "device_id": target["id"],
            "name": None, "icon": None, "area_id": None, "labels": [],
            "aliases": [], "device_class": None, "disabled_by": None,
            "hidden_by": None, "categories": {}, "options": {},
        }
        result["entities"].append(record)
        restorations.append(record)
        existing.add(identity)
    return result, restorations


def remap_references(value, replacements):
    """Remap exact IDs, including blueprint inputs; refuse embedded stale IDs."""
    if isinstance(value, dict):
        return {key: remap_references(item, replacements) for key, item in value.items()}
    if isinstance(value, list):
        return [remap_references(item, replacements) for item in value]
    if isinstance(value, str):
        if value in replacements:
            return replacements[value]
        if any(old != new and old in value for old, new in replacements.items()):
            raise MigrationError("An embedded device/registry ID needs manual review")
    return value


def build_plan(source, current, occupied_entity_ids):
    """Match registry identities and create reversible supported API operations."""
    if source.get("format") != FORMAT or source.get("version") not in (1, VERSION):
        raise MigrationError("Unsupported migration file")
    old_entities = _unique(source["entities"], _entity_key, "export entity identity")
    new_entities = _unique(current["entities"], _entity_key, "destination entity identity")
    old_devices = _unique(source["devices"], lambda item: item["id"], "export device ID")
    _unique(source["entities"], lambda item: item["entity_id"], "export entity ID")
    replacements = {}
    operations = []
    claimed = set()
    for old in old_devices.values():
        identifiers = {tuple(pair) for pair in old["identifiers"] if pair[0] == "xsense"}
        matches = [new for new in current["devices"]
                   if identifiers & {tuple(pair) for pair in new["identifiers"]}]
        if len(matches) != 1 or matches[0]["id"] in claimed:
            raise MigrationError("A device is missing or has conflicting identities")
        new = matches[0]
        claimed.add(new["id"])
        replacements[old["id"]] = new["id"]
        operations.append(_operation("device", old, new, DEVICE_FIELDS))
    for identity, old in old_entities.items():
        new = new_entities.get(identity)
        if new is None:
            raise MigrationError(
                f"Entity not discovered yet: {old["entity_id"]} (unique_id={old.get("unique_id")!r}). "
                "Reload the X-Sense integration and wait until devices finish loading, then run Check import again. "
                "If this integration no longer provides the entity, the preview should list it under "
                "\"Not currently provided\"; enable preserve on restore."
            )
        if old.get("device_id") and replacements.get(old["device_id"]) != new.get("device_id"):
            raise MigrationError("Entity belongs to a different device")
        if old["entity_id"] != new["entity_id"] and old["entity_id"] in occupied_entity_ids:
            raise MigrationError(f"Entity ID already occupied: {old['entity_id']}")
        replacements[old["id"]] = new["id"]
        operation = _operation("entity", old, new, ENTITY_FIELDS)
        operation["apply"]["new_entity_id"] = old["entity_id"]
        operation["undo"]["entity_id"] = old["entity_id"]
        operation["undo"]["new_entity_id"] = new["entity_id"]
        operations.append(operation)
        for domain in sorted(old.get("options", {}).keys() | new.get("options", {}).keys()):
            options = old.get("options", {}).get(domain)
            operations.append({
                "apply": {"type": "config/entity_registry/update", "entity_id": old["entity_id"],
                          "options_domain": domain, "options": options},
                "undo": {"type": "config/entity_registry/update", "entity_id": old["entity_id"],
                         "options_domain": domain, "options": new.get("options", {}).get(domain)},
            })
    validate_yaml_references(source.get("yaml_automations", []), replacements)
    return {"operations": operations, "replacements": replacements,
            "settings": settings(source.get("settings", {}))}


def validate_yaml_references(automations, replacements):
    """Never silently leave changed internal IDs in externally managed YAML."""
    if not isinstance(automations, list):
        raise MigrationError("An automation configuration is invalid")
    for config in automations:
        if not isinstance(config, dict):
            raise MigrationError("An automation configuration is invalid")
        name = config.get("alias") or config.get("id") or "(YAML)"
        def changed(value):
            if isinstance(value, str):
                return any(old != new and old in value for old, new in replacements.items())
            if isinstance(value, dict):
                return any(changed(key) or changed(item) for key, item in value.items())
            if isinstance(value, list):
                return any(changed(item) for item in value)
            return False
        if changed(config):
            raise MigrationError(
                f"YAML automation {name}: internal IDs would change. Import stopped; YAML was not modified."
            )


def _operation(kind, old, new, fields):
    identity = "entity_id" if kind == "entity" else "device_id"
    target = new["entity_id"] if kind == "entity" else new["id"]
    base = {"type": f"config/{kind}_registry/update", identity: target}
    apply, undo = dict(base), dict(base)
    for field in fields:
        value = old.get(field)
        previous = new.get(field)
        if field == "categories":
            value, previous = value or {}, previous or {}
            # Core merges category mappings; explicit nulls remove assignments.
            apply[field] = {scope: value.get(scope) for scope in value.keys() | previous.keys()}
            undo[field] = {scope: previous.get(scope) for scope in value.keys() | previous.keys()}
            continue
        # Integration/system disables are not user preferences and cannot be
        # overwritten through the public registry API.
        if field in ("disabled_by", "hidden_by") and (
            value not in (None, "user") or previous not in (None, "user")
        ):
            if value != previous:
                raise MigrationError("System-managed visibility differs; review before import")
            continue
        apply[field] = deepcopy(value)
        undo[field] = deepcopy(previous)
    return {"apply": apply, "undo": undo}
