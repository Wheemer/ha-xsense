"""Maintenance checks for the X-Sense integration."""

from __future__ import annotations

import json
import os
import re
import stat
import tempfile
from pathlib import Path

from homeassistant.core import HomeAssistant

from .const import DOMAIN, LOGGER

UNPROVIDED_REPAIR_PREFIX = "unprovided_backup_entities_"


def async_backup_entity_provided(hass, entity_id):
    """Retire a preserved-record warning only when its real entity is added."""
    from homeassistant.helpers import entity_registry as er, issue_registry as ir

    item = er.async_get(hass).async_get(entity_id)
    if item is None or item.platform != DOMAIN or item.config_entry_id is None:
        return
    issue_id = f"{UNPROVIDED_REPAIR_PREFIX}{item.config_entry_id}"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    if issue is None or not issue.data:
        return
    records = json.loads(issue.data["entities"])
    remaining = [record for record in records if record["registry_id"] != item.id]
    if len(remaining) != len(records):
        _async_update_unprovided_repair(hass, item.config_entry_id, remaining)


def unprovided_registry_ids(hass):
    """Protect records awaiting user review from legacy automatic cleanup."""
    from homeassistant.helpers import issue_registry as ir

    return frozenset(
        record["registry_id"]
        for (domain, issue_id), issue in ir.async_get(hass).issues.items()
        if domain == DOMAIN and issue_id.startswith(UNPROVIDED_REPAIR_PREFIX) and issue.data
        for record in json.loads(issue.data["entities"])
    )


def async_record_unprovided_entities(hass, entry, entity_ids):
    """Ask users to review preserved records; never delete entities for them."""
    from homeassistant.helpers import entity_registry as er, issue_registry as ir

    issue_id = f"{UNPROVIDED_REPAIR_PREFIX}{entry.entry_id}"
    registry = er.async_get(hass)
    previous = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    records = json.loads(previous.data["entities"]) if previous and previous.data else []
    by_id = {item["registry_id"]: item for item in records}
    for entity_id in entity_ids:
        item = registry.async_get(entity_id)
        if item is not None and item.config_entry_id == entry.entry_id:
            by_id[item.id] = {"registry_id": item.id, "entity_id": item.entity_id}
    _async_update_unprovided_repair(hass, entry.entry_id, list(by_id.values()))
    async_track_unprovided_entities(hass, entry)


def _async_update_unprovided_repair(hass, entry_id, records):
    from homeassistant.helpers import entity_registry as er, issue_registry as ir

    issue_id = f"{UNPROVIDED_REPAIR_PREFIX}{entry_id}"
    registry = er.async_get(hass)
    tracked = {item["registry_id"] for item in records}
    remaining = [{"registry_id": item.id, "entity_id": item.entity_id}
                 for item in registry.entities.values()
                 if item.id in tracked and item.config_entry_id == entry_id]
    if not remaining:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return
    ir.async_create_issue(
        hass, DOMAIN, issue_id, config_entry_id=entry_id,
        is_fixable=False, is_persistent=True, severity=ir.IssueSeverity.WARNING,
        translation_key="unprovided_backup_entities",
        translation_placeholders={"entities": "\n".join(f"- `{item['entity_id']}`" for item in remaining)},
        data={"entities": json.dumps(remaining)},
        learn_more_url="https://github.com/Wheemer/ha-xsense/blob/main/BACKUP.md#import",
    )


def async_track_unprovided_entities(hass, entry):
    """Keep the repair accurate across manual removals, renames and restarts."""
    from homeassistant.core import callback
    from homeassistant.helpers import entity_registry as er, issue_registry as ir

    if ir.async_get(hass).async_get_issue(DOMAIN, f"{UNPROVIDED_REPAIR_PREFIX}{entry.entry_id}") is None:
        return
    active = hass.data.setdefault(DOMAIN, {}).setdefault("_backup_repair_listeners", set())
    if entry.entry_id in active:
        return
    active.add(entry.entry_id)

    @callback
    def update(_event=None):
        issue = ir.async_get(hass).async_get_issue(DOMAIN, f"{UNPROVIDED_REPAIR_PREFIX}{entry.entry_id}")
        if issue and issue.data:
            records = json.loads(issue.data["entities"])
            if _event is not None:
                changed = {_event.data.get("entity_id"), _event.data.get("changes", {}).get("entity_id")}
                if not any(item["entity_id"] in changed for item in records):
                    return
            _async_update_unprovided_repair(hass, entry.entry_id, records)

    unsubscribe = hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, update)

    @callback
    def cleanup():
        unsubscribe()
        active.discard(entry.entry_id)

    entry.async_on_unload(cleanup)
    update()



ABSENT_IMPORT_DEVICES_REPAIR_PREFIX = "absent_import_devices_"


def _device_display_name(device) -> str:
    for value in (getattr(device, "name_by_user", None), getattr(device, "name", None)):
        if value:
            return str(value)
    return device.id


async def _async_list_removable_devices(hass, entry, coordinator):
    """Return registry devices absent from the current cloud inventory."""
    from homeassistant.helpers import device_registry as dr

    from .runtime import get_entry_coordinator

    if get_entry_coordinator(hass, entry.entry_id) is not coordinator:
        return []
    if not coordinator.last_update_success or not coordinator.data:
        return []

    from . import async_remove_config_entry_device

    device_registry = dr.async_get(hass)
    removable = []
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        if await async_remove_config_entry_device(hass, entry, device):
            removable.append(
                {"device_id": device.id, "name": _device_display_name(device)}
            )
    return removable


async def async_sync_absent_import_device_repair(hass, entry, coordinator) -> None:
    """Surface a fixable repair when deselected homes left registry devices behind."""
    from homeassistant.helpers import issue_registry as ir

    from .house_selection import enabled_house_ids_for_entry

    issue_id = f"{ABSENT_IMPORT_DEVICES_REPAIR_PREFIX}{entry.entry_id}"
    if enabled_house_ids_for_entry(entry) is None:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return

    devices = await _async_list_removable_devices(hass, entry, coordinator)
    if not devices:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return

    device_lines = "\n".join(f"- {item['name']}" for item in devices)
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        config_entry_id=entry.entry_id,
        is_fixable=True,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="not_imported_devices",
        translation_placeholders={
            "count": str(len(devices)),
            "devices": device_lines,
        },
        data={"entry_id": entry.entry_id, "devices": json.dumps(devices)},
    )


def _device_shared_with_other_entries(hass, entry, device) -> bool:
    """Return whether a device is still used outside this config entry."""
    from homeassistant.helpers import entity_registry as er

    config_entries = getattr(device, "config_entries", None)
    if config_entries and any(
        config_entry_id != entry.entry_id for config_entry_id in config_entries
    ):
        return True
    entity_registry = er.async_get(hass)
    return any(
        entity_entry.config_entry_id not in (None, entry.entry_id)
        for entity_entry in entity_registry.async_entries_for_device(device.id)
    )


async def _async_remove_registry_device(hass, entry, device_id: str) -> bool:
    """Remove one device for this entry; return False when it must be kept."""
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    device = device_registry.async_get(device_id)
    if device is None:
        return False
    if _device_shared_with_other_entries(hass, entry, device):
        return False
    for entity_entry in entity_registry.async_entries_for_device(device.id):
        if entity_entry.config_entry_id == entry.entry_id:
            entity_registry.async_remove(entity_entry.entity_id)
    device_registry.async_remove_device(device.id)
    return True


def _not_imported_devices_repair_flow():
    import probatio
    from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult

    class _Flow(RepairsFlow):
        async def async_step_init(
            self, user_input: dict[str, str] | None = None
        ) -> RepairsFlowResult:
            return await self.async_step_confirm()

        async def async_step_confirm(
            self, user_input: dict[str, str] | None = None
        ) -> RepairsFlowResult:
            flow_data = self.data or {}
            if user_input is not None:
                entry = self.hass.config_entries.async_get_entry(flow_data["entry_id"])
                if entry is None:
                    return self.async_abort(reason="entry_gone")
                stored = json.loads(flow_data["devices"])
                # Revalidate at confirm time: the issue may be stale. A
                # device that reappeared in the current inventory, or is no
                # longer removable for any other reason, must not be deleted
                # just because it was removable when the issue was created.
                coordinator = getattr(entry, "runtime_data", None)
                currently_removable: set[str] | None = None
                if coordinator is not None:
                    currently_removable = {
                        item["device_id"]
                        for item in await _async_list_removable_devices(
                            self.hass, entry, coordinator
                        )
                    }
                removed: list[str] = []
                skipped: list[str] = []
                for record in stored:
                    device_id = record["device_id"]
                    if currently_removable is not None and device_id not in currently_removable:
                        skipped.append(device_id)
                        continue
                    if await _async_remove_registry_device(
                        self.hass, entry, device_id
                    ):
                        removed.append(device_id)
                    else:
                        skipped.append(device_id)
                if skipped:
                    LOGGER.warning(
                        "X-Sense repair skipped %s device(s) that are no longer "
                        "removable for entry %s: %s",
                        len(skipped),
                        entry.entry_id,
                        skipped,
                    )
                if coordinator is not None:
                    await async_sync_absent_import_device_repair(
                        self.hass, entry, coordinator
                    )
                return self.async_create_entry(
                    data={"removed_device_ids": removed, "skipped_device_ids": skipped}
                )

            devices = json.loads(flow_data["devices"])
            device_lines = "\n".join(f"- {item['name']}" for item in devices)
            return self.async_show_form(
                step_id="confirm",
                data_schema=probatio.Schema({}),
                description_placeholders={
                    "count": str(len(devices)),
                    "devices": device_lines,
                },
            )

    return _Flow


async def async_create_fix_flow(hass, issue_id, data):
    """Create a fix flow for one X-Sense repair issue."""
    if issue_id == STALE_CAMERA_BLUEPRINT_ISSUE_ID:
        flow = _stale_camera_blueprint_repair_flow()()
        flow.data = data
        return flow
    if not issue_id.startswith(ABSENT_IMPORT_DEVICES_REPAIR_PREFIX):
        raise ValueError(f"unknown repair {issue_id}")
    return _not_imported_devices_repair_flow()()


CAMERA_BLUEPRINT_VERSION = 11
STALE_CAMERA_BLUEPRINT_ISSUE_ID = "stale_camera_blueprint"
_BLUEPRINT_VERSION_RE = re.compile(r"^\s*xsense_blueprint_version:\s*(\d+)\s*$", re.MULTILINE)
_CAMERA_BLUEPRINT_MARKERS = (
    "X-Sense Camera Event",
    "camera_ai_notification.yaml",
    "event_type: xsense_camera_event",
)
_KEYPAD_BLUEPRINT_MARKERS = (
    "X-Sense Keypad Code",
    "keypad_code_action.yaml",
    "keypad_code_router.yaml",
    "event_type: xsense_keypad_code",
)
_CURRENT_BLUEPRINT_MARKERS = (
    "xsense_event_data is mapping",
    "event_type: xsense_camera_event",
    "xsense_has_trigger_data",
    "state_attr(xsense_event_entity, 'recording_media_url')",
    "xsense_recording_cache_ready",
    "xsense_recording_url[0:19] == '/xsense-recordings#'",
    "xsense_notification_url",
    "image: \"{{ xsense_snapshot_url }}\"",
    "xsense_include_recording_link and xsense_recording_tap_url and xsense_recording_cache_ready",
    "not xsense_include_recording_link and (xsense_event_data.get('recording_cache_ready') if xsense_event_data is mapping else false) != true",
)
_UNSAFE_EVENT_DATA_GET_MARKERS = (
    "xsense_event_data.get('event_type')",
    'xsense_event_data.get("event_type")',
    "xsense_event_data.get('recording_url')",
    'xsense_event_data.get("recording_url")',
    "xsense_event_data.get('recording_media_url')",
    'xsense_event_data.get("recording_media_url")',
)


async def async_check_stale_camera_blueprints(hass: HomeAssistant) -> None:
    """Surface a fixable repair for stale imported camera blueprints.

    Imported blueprints are never fetched from or overwritten by a remote
    copy: the only replacement is the blueprint bundled with the installed
    integration, and it is applied only when the user confirms the repair.
    """
    blueprint_dir = Path(hass.config.path("blueprints", "automation"))
    stale_files = await hass.async_add_executor_job(
        _stale_camera_blueprint_files, blueprint_dir
    )
    if stale_files:
        _async_create_stale_blueprint_issue(hass, stale_files)
    else:
        _async_delete_stale_blueprint_issue(hass)


def _async_create_stale_blueprint_issue(hass, stale_files: list[str]) -> None:
    from homeassistant.helpers import issue_registry as ir

    ir.async_create_issue(
        hass,
        DOMAIN,
        STALE_CAMERA_BLUEPRINT_ISSUE_ID,
        is_fixable=True,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="stale_camera_blueprint",
        translation_placeholders={
            "count": str(len(stale_files)),
            "files": "\n".join(f"- `{name}`" for name in stale_files),
        },
        data={"files": json.dumps(stale_files)},
    )


def _async_delete_stale_blueprint_issue(hass) -> None:
    from homeassistant.helpers import issue_registry as ir

    ir.async_delete_issue(hass, DOMAIN, STALE_CAMERA_BLUEPRINT_ISSUE_ID)


def _stale_camera_blueprint_repair_flow():
    import probatio
    from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult

    class _Flow(RepairsFlow):
        async def async_step_init(
            self, user_input: dict[str, str] | None = None
        ) -> RepairsFlowResult:
            return await self.async_step_confirm()

        async def async_step_confirm(
            self, user_input: dict[str, str] | None = None
        ) -> RepairsFlowResult:
            flow_data = self.data or {}
            try:
                stale_files = json.loads(flow_data.get("files") or "[]")
            except (TypeError, ValueError):
                stale_files = []
            if user_input is not None:
                # Revalidate against the current files and replace only
                # still-stale blueprints, using the bundled copy.
                blueprint_dir = Path(
                    self.hass.config.path("blueprints", "automation")
                )
                result = await self.hass.async_add_executor_job(
                    _update_stale_camera_blueprints, blueprint_dir
                )
                if result["updated"]:
                    LOGGER.debug(
                        "Updated imported X-Sense camera notification "
                        "blueprints after repair confirmation: %s",
                        ", ".join(result["updated"]),
                    )
                    await _async_reload_automations(self.hass)
                if result["failed"]:
                    LOGGER.debug(
                        "Could not update imported X-Sense camera "
                        "notification blueprints: %s",
                        ", ".join(result["failed"]),
                    )
                await async_check_stale_camera_blueprints(self.hass)
                return self.async_create_entry(data={})

            return self.async_show_form(
                step_id="confirm",
                data_schema=probatio.Schema({}),
                description_placeholders={
                    "count": str(len(stale_files)),
                    "files": "\n".join(f"- `{name}`" for name in stale_files),
                },
            )

    return _Flow


async def _async_reload_automations(hass: HomeAssistant) -> None:
    """Reload automations after a blueprint file update when supported."""
    services = getattr(hass, "services", None)
    if services is None or not hasattr(services, "has_service"):
        return
    if not services.has_service("automation", "reload"):
        return
    await services.async_call("automation", "reload", blocking=False)


def _bundled_camera_blueprint_path() -> Path:
    """Return the bundled X-Sense camera notification blueprint path."""
    paths = (
        Path(__file__).parent / "blueprints" / "camera_ai_notification.yaml",
        Path(__file__).parents[2]
        / "blueprints"
        / "automation"
        / "xsense"
        / "camera_ai_notification.yaml",
    )
    for path in paths:
        if path.exists():
            return path
    return paths[0]


def _update_stale_camera_blueprints(
    blueprint_dir: Path,
    replacement: str | None = None,
) -> dict[str, list[str]]:
    """Update stale imported X-Sense camera blueprints in place."""
    result: dict[str, list[str]] = {"updated": [], "failed": []}
    if not blueprint_dir.exists():
        return result
    replacement_version = (
        _camera_blueprint_version(replacement) if replacement is not None else None
    )
    if replacement_version is not None and replacement_version < CAMERA_BLUEPRINT_VERSION:
        replacement = None
        replacement_version = None
    if replacement is None:
        bundled_blueprint_path = _bundled_camera_blueprint_path()
        try:
            replacement = bundled_blueprint_path.read_text(encoding="utf-8")
        except OSError as err:
            LOGGER.debug(
                "Unable to read bundled X-Sense camera blueprint %s: %s",
                bundled_blueprint_path,
                err,
            )
            result["failed"] = _stale_camera_blueprint_files(blueprint_dir)
            return result
    replacement_version = replacement_version or _camera_blueprint_version(replacement)
    replacement_version = replacement_version or CAMERA_BLUEPRINT_VERSION

    for path in _stale_camera_blueprint_paths(blueprint_dir, replacement_version):
        relative = _relative_blueprint_path(blueprint_dir, path)
        try:
            _atomic_write_blueprint(path, replacement)
        except OSError as err:
            LOGGER.debug("Unable to update X-Sense blueprint %s: %s", path, err)
            result["failed"].append(relative)
            continue
        result["updated"].append(relative)
    return result


def _atomic_write_blueprint(path: Path, replacement: str) -> None:
    """Leave the imported blueprint intact unless its replacement is complete."""
    temporary = None
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as output:
            temporary = Path(output.name)
            output.write(replacement)
            output.flush()
            os.fchmod(output.fileno(), mode)
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _stale_camera_blueprint_files(blueprint_dir: Path) -> list[str]:
    """Return imported X-Sense camera notification blueprints that need updating."""
    return [
        _relative_blueprint_path(blueprint_dir, path)
        for path in _stale_camera_blueprint_paths(blueprint_dir)
    ]


def _stale_camera_blueprint_paths(
    blueprint_dir: Path,
    current_version: int = CAMERA_BLUEPRINT_VERSION,
) -> list[Path]:
    """Return imported X-Sense camera notification blueprint paths to update."""
    if not blueprint_dir.exists():
        return []

    stale_files: list[Path] = []
    for path in sorted(blueprint_dir.rglob("*.yaml")):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as err:
            LOGGER.debug("Unable to read X-Sense blueprint candidate %s: %s", path, err)
            continue

        if not _is_xsense_camera_blueprint(text):
            continue
        if not _is_stale_camera_blueprint(text, current_version):
            continue
        stale_files.append(path)

    return stale_files


def _is_xsense_camera_blueprint(text: str) -> bool:
    """Return whether the YAML text looks like the X-Sense camera blueprint."""
    if any(marker in text for marker in _KEYPAD_BLUEPRINT_MARKERS):
        return False
    return any(marker in text for marker in _CAMERA_BLUEPRINT_MARKERS)


def _is_current_camera_blueprint(text: str) -> bool:
    """Return whether the imported blueprint has the current safe templates."""
    return all(marker in text for marker in _CURRENT_BLUEPRINT_MARKERS)


def _camera_blueprint_version(text: str) -> int | None:
    """Return the X-Sense camera blueprint marker version."""
    match = _BLUEPRINT_VERSION_RE.search(text)
    if match is None:
        return None
    return int(match.group(1))


def _is_stale_camera_blueprint(
    text: str,
    current_version: int = CAMERA_BLUEPRINT_VERSION,
) -> bool:
    """Return whether an X-Sense camera blueprint has unsafe old templates."""
    version = _camera_blueprint_version(text)
    if (version is None or version <= current_version) and re.search(
        r"^\s*source_url:\s*https://github\.com/Jarnsen/ha-xsense-component_test/"
        r"blob/main/blueprints/automation/xsense/camera_ai_notification\.yaml\s*$",
        text, re.MULTILINE,
    ):
        return True
    if version is not None and version < current_version:
        return True
    if _is_current_camera_blueprint(text):
        return False
    if (
        "xsense_blueprint_version: 2" in text
        or "xsense_blueprint_version: 3" in text
        or "xsense_blueprint_version: 4" in text
        or "xsense_blueprint_version: 5" in text
        or "xsense_blueprint_version: 6" in text
        or "xsense_blueprint_version: 7" in text
        or "xsense_blueprint_version: 8" in text
        or "xsense_blueprint_version: 9" in text
    ):
        return True
    if "Snapshot: {{ xsense_snapshot_url }}" in text:
        return True
    if "trigger: event.received" in text:
        return True
    if "/media/local" in text and "xsense_recording_tap_url" in text:
        return True
    if "xsense_recording_tap_url" in text and "xsense_notification_url" not in text:
        return True
    if "Open X-Sense Recordings to view recent clips" in text:
        return True
    return any(marker in text for marker in _UNSAFE_EVENT_DATA_GET_MARKERS)


def _relative_blueprint_path(blueprint_dir: Path, path: Path) -> str:
    """Return a readable blueprint path."""
    try:
        return path.relative_to(blueprint_dir).as_posix()
    except ValueError:
        return path.as_posix()
