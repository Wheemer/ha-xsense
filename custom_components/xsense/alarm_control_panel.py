"""Alarm control panel for second-generation X-Sense hubs (SBS50, SBS0A)."""

from __future__ import annotations

import asyncio
import logging
from urllib.parse import urlencode

import voluptuous as vol
from homeassistant.components import persistent_notification
from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.translation import async_get_translations
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .python_xsense.entity_map import _SECOND_GENERATION_HUB_TYPES
from .runtime import get_entry_coordinator
from .const import DOMAIN, MANUFACTURER
from .coordinator import XSenseDataUpdateCoordinator
from .entity import (
    _device_info_str,
    _entity_by_id_or_serial,
    _entity_is_not_explicitly_offline,
    _entity_serial,
    _entity_unique_id,
    _model_id,
    _serial_identity,
    _software_version,
    _stable_device_id,
    coordinator_stations,
)
from .errors import xsense_error
from .frontend import (
    FORCE_ARM_FRONTEND_URL_PATH,
    async_register_force_arm_panel,
    async_unregister_force_arm_panel,
)

PARALLEL_UPDATES = 1
LOGGER = logging.getLogger(__name__)

SAFEMODE_TO_STATE: dict[str, AlarmControlPanelState] = {
    "Disarmed": AlarmControlPanelState.DISARMED,
    "Home": AlarmControlPanelState.ARMED_HOME,
    "Away": AlarmControlPanelState.ARMED_AWAY,
}
FORCE_ARM_NOTIFICATION_ID_PREFIX = "xsense_force_arm_"
ARM_REQUEST_TIMEOUT_SECONDS = 60
# The pending bypass prompt is part of the same APK arm request whose
# unanswered-request timer is 60 seconds (see _async_arm_request_timed_out),
# so a pending force-arm prompt expires on the same window instead of
# staying actionable indefinitely.
FORCE_ARM_PENDING_TIMEOUT_SECONDS = 60
FORCE_ARM_SERVICE = "force_arm"
FORCE_ARM_NOW_SERVICE = "force_arm_now"
TRIGGER_SOS_SERVICE = "trigger_sos"
CANCEL_SOS_SERVICE = "cancel_sos"
CANCEL_ALARM_SERVICE = "cancel_alarm"
SET_SOS_SOUND_SERVICE = "set_sos_sound"
FORCE_ARM_SCHEMA = {
    vol.Required("mode"): vol.All(
        vol.In(("Home", "Away", "home", "away")), str.capitalize
    )
}
SET_SOS_SOUND_SCHEMA = {vol.Required("audible"): cv.boolean}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up XSense alarm control panel entities from a config entry."""
    coordinator: XSenseDataUpdateCoordinator = get_entry_coordinator(hass, entry.entry_id)

    platform = entity_platform.current_platform.get()
    added: set[str] = set()
    closed = False
    services_registered = False
    frontend_registered = False
    discovery_task: asyncio.Task | None = None

    def _new_panels():
        xsense = getattr(coordinator, "xsense", None)
        houses = getattr(xsense, "houses", {}) or {}
        panels = [
            XSenseAlarmControlPanel(coordinator, station)
            for house in houses.values()
            for station in house.stations.values()
            if station_supports_alarm_panel(station)
        ]
        # De-duplicate on the constructed panel's own unique ID so the
        # check always matches what async_add_entities/added recorded.
        return [panel for panel in panels if panel.unique_id not in added]

    async def _async_discover() -> None:
        nonlocal services_registered, frontend_registered
        if closed or getattr(coordinator, "_shutting_down", False) or not _new_panels():
            return
        if not services_registered and platform is not None:
            for service, schema, method in (
                (FORCE_ARM_SERVICE, FORCE_ARM_SCHEMA, "async_force_arm"),
                (FORCE_ARM_NOW_SERVICE, FORCE_ARM_SCHEMA, "async_force_arm_now"),
                (TRIGGER_SOS_SERVICE, {}, "async_trigger_sos"),
                (CANCEL_SOS_SERVICE, {}, "async_cancel_sos"),
                (CANCEL_ALARM_SERVICE, {}, "async_cancel_alarm"),
                (SET_SOS_SOUND_SERVICE, SET_SOS_SOUND_SCHEMA, "async_set_sos_sound"),
            ):
                platform.async_register_entity_service(service, schema, method)
            services_registered = True
        if not frontend_registered:
            frontend_registered = True
            try:
                await async_register_force_arm_panel(hass, entry.entry_id)
            except BaseException:
                if frontend_registered:
                    frontend_registered = False
                    async_unregister_force_arm_panel(hass, entry.entry_id)
                raise
        if closed or getattr(coordinator, "_shutting_down", False):
            return
        # Discovery can change while the frontend registration is awaited.
        panels = _new_panels()
        if panels:
            async_add_entities(panels)
            added.update(panel.unique_id for panel in panels)

    @callback
    def _async_updated() -> None:
        nonlocal discovery_task
        if closed or (discovery_task is not None and not discovery_task.done()):
            return
        discovery_task = hass.async_create_task(_async_discover())

    @callback
    def _async_cleanup() -> None:
        nonlocal closed, frontend_registered
        closed = True
        if discovery_task is not None and not discovery_task.done():
            discovery_task.cancel()
        if frontend_registered:
            frontend_registered = False
            async_unregister_force_arm_panel(hass, entry.entry_id)

    await _async_discover()
    if hasattr(entry, "async_on_unload"):
        entry.async_on_unload(_async_cleanup)
        if hasattr(coordinator, "async_add_listener"):
            entry.async_on_unload(coordinator.async_add_listener(_async_updated))


ALARM_PANEL_SECURITY_DEVICE_TYPES = {"SDS0A", "SMS0A", "SKP0A"}


def station_supports_alarm_panel(station) -> bool:
    """Return whether the APK exposes second-gen security alarm modes."""
    if station.type not in _SECOND_GENERATION_HUB_TYPES:
        return False

    return any(
        device.type in ALARM_PANEL_SECURITY_DEVICE_TYPES
        for device in station.devices.values()
    )


def pending_force_arm_mode(station) -> str | None:
    """Return the arm mode waiting for app-style force-arm confirmation."""
    alarm_data = getattr(station, "alarm_data", {}) or {}
    force_reason = alarm_data.get("forceReason")
    if not force_reason:
        return None

    mode = alarm_data.get("requestedSafeMode")
    if mode in ("Home", "Away"):
        return mode
    return None


ALARM_PANEL_KEY = "alarm"


def _alarm_panel_unique_id(coordinator, station) -> str:
    """Return the stable XSenseEntity-style unique ID for an alarm panel."""
    stable_id = _stable_device_id(
        coordinator, station, _serial_identity(station)
    )
    return _entity_unique_id(str(stable_id), ALARM_PANEL_KEY)


def alarm_panel_device_info(coordinator, station) -> DeviceInfo:
    """Build panel device info through the shared XSenseEntity helpers."""
    stable_id = _stable_device_id(
        coordinator, station, _serial_identity(station)
    )
    fields: dict = {
        "identifiers": {(DOMAIN, stable_id)},
        "name": _device_info_str(getattr(station, "name", None)),
        "manufacturer": MANUFACTURER,
        "model": _device_info_str(getattr(station, "type", None)),
    }
    data = getattr(station, "data", None) or {}
    if sw_version := _software_version(data.get("sw")):
        fields["sw_version"] = sw_version
    if serial := _entity_serial(station):
        fields["serial_number"] = serial
    if model_id := _model_id(station):
        fields["model_id"] = model_id
    return DeviceInfo(**fields)


class XSenseAlarmControlPanel(
    CoordinatorEntity[XSenseDataUpdateCoordinator],
    AlarmControlPanelEntity,
):
    """Alarm control panel for SBS50/SBS0A hubs.

    The app writes desired state to `2nd_appmode` and confirms via `2nd_safemode`.
    """

    _attr_supported_features = (
        AlarmControlPanelEntityFeature.ARM_HOME
        | AlarmControlPanelEntityFeature.ARM_AWAY
    )
    _attr_code_arm_required = False
    _attr_has_entity_name = True
    _attr_translation_key = "alarm"

    def __init__(
        self,
        coordinator: XSenseDataUpdateCoordinator,
        station,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._station_id = station.entity_id
        self._entry_id = getattr(getattr(coordinator, "entry", None), "entry_id", "")
        # Shared XSenseEntity identity machinery: stable (persisted) device
        # id + normalized unique id. Legacy ``{sn}_alarm`` registry entries
        # are renamed by the config-entry migration (version 3) in __init__.py.
        self._station_serial = _entity_serial(station)
        self._station_identity = _serial_identity(station)
        try:
            self._attr_unique_id = _alarm_panel_unique_id(coordinator, station)
            self._attr_device_info = alarm_panel_device_info(coordinator, station)
        except Exception:  # noqa: BLE001 - bare test coordinators lack identity state.
            self._attr_unique_id = _entity_unique_id(
                str(station.entity_id), ALARM_PANEL_KEY
            )
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, station.entity_id)},
                name=_device_info_str(station.name),
                manufacturer=MANUFACTURER,
                model=_device_info_str(station.type),
            )
        self._bound_station = station
        self._safemode: str | None = None
        self._active_normal_arm_mode: str | None = None
        self._pending_force_arm_mode: str | None = None
        self._pending_force_arm_data: dict | None = None
        self._cancel_arm_request_timeout = None
        self._cancel_force_arm_pending_timeout = None
        self._force_arm_translations: dict[str, str] = {}

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info built from the current station record."""
        try:
            station = self._station
        except Exception:  # noqa: BLE001 - bare test coordinators have no data.
            station = None
        if station is not None:
            try:
                return alarm_panel_device_info(self.coordinator, station)
            except Exception:  # noqa: BLE001 - fall back to construction-time info.
                pass
        return self._attr_device_info

    @property
    def _station(self):
        """Return the current station object from coordinator data."""
        incoming = getattr(self.coordinator, "_alarm_mode_station", None)
        if incoming is not None and incoming.entity_id == self._station_id:
            return incoming
        stations = coordinator_stations(self.coordinator)
        station = _entity_by_id_or_serial(
            stations,
            getattr(self, "_lookup_station_id", self._station_id),
            getattr(self, "_station_serial", None),
            getattr(self, "_station_identity", None),
        )
        if station is not None and station.entity_id != self._station_id:
            # API id rollover: remember the live lookup key (identity was
            # already verified by _entity_by_id_or_serial).
            self._lookup_station_id = station.entity_id
        return station

    @property
    def available(self) -> bool:
        """Return if the alarm control panel can be used."""
        station = self._station
        if station is None:
            return False

        # Child-consistent: children of a station are unavailable only when
        # explicitly reported offline (see _entity_is_not_explicitly_offline
        # in entity.py); an unknown (None) online state must not make the
        # panel stricter than its own hub sensors/controls.
        return _entity_is_not_explicitly_offline(station) and super().available

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        """Return the current alarm state."""
        station = self._station
        if station is not None and station.sn in getattr(
            self.coordinator, "active_intrusion_sensors", {}
        ):
            return AlarmControlPanelState.TRIGGERED
        return SAFEMODE_TO_STATE.get(self._safemode)

    @property
    def extra_state_attributes(self) -> dict | None:
        """Return SBS50 bypass confirmation details."""
        station = self._station
        if station is None:
            return None

        mode = self._pending_force_arm_mode
        if mode is None:
            return None

        alarm_data = getattr(station, "alarm_data", {}) or {}
        force_reason = alarm_data.get("forceReason")
        return {
            "force_arm_pending": True,
            "force_arm_mode": mode,
            "force_reason_count": len(force_reason)
            if isinstance(force_reason, list)
            else None,
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated coordinator data."""
        station = self._station
        if station is None:
            self._bound_station = None
            self._safemode = None
            self._active_normal_arm_mode = None
            self._pending_force_arm_mode = None
            self._pending_force_arm_data = None
            self._async_cancel_arm_request_timeout()
            self._async_cancel_force_arm_pending_timeout()
            self._async_clear_force_arm_notification()
            self.async_write_ha_state()
            return

        station_replaced = station is not self._bound_station
        self._bound_station = station
        result = getattr(station, "_xsense_mode_result", {})
        if self._active_normal_arm_mode is not None:
            station.set_alarm_data(
                {"requestedSafeMode": self._active_normal_arm_mode}
            )
        previous_pending_mode = self._pending_force_arm_mode
        pending_mode = previous_pending_mode
        alarm_data = getattr(station, "alarm_data", {}) or {}
        force_reason = alarm_data.get("forceReason")
        if self._active_normal_arm_mode is not None:
            requested_mode = self._active_normal_arm_mode
            if result.get("kind") == "mode":
                # APK Y1/Q completes with the actual mode, even a different one.
                self._async_clear_arm_request(station)
                pending_mode = None
            elif (
                result.get("kind") == "confirmation"
                and isinstance(result.get("forceReason"), list)
                and result["forceReason"]
            ):
                pending_mode = requested_mode
                station.set_alarm_data(
                    {
                        "forceReason": result["forceReason"],
                        "exitDelay": result.get("exitDelay"),
                        "requestedSafeMode": requested_mode,
                        "safeModeAim": None,
                    }
                )
                self._active_normal_arm_mode = None
                self._async_cancel_arm_request_timeout()
        elif previous_pending_mode is not None and self._pending_force_arm_data:
            # Keep the already-open confirmation available if discovery swaps
            # the Station object. No new prompt is inferred from refresh data.
            if station_replaced or not force_reason:
                station.set_alarm_data(self._pending_force_arm_data)
            pending_mode = previous_pending_mode
        else:
            pending_mode = None
            if force_reason:
                # The APK ignores mode results when no request listener is active.
                station.set_alarm_data({"forceReason": None, "exitDelay": None})

        if pending_mode is not None and previous_pending_mode is None:
            alarm_data = getattr(station, "alarm_data", {}) or {}
            self._pending_force_arm_data = {
                "forceReason": alarm_data.get("forceReason"),
                "requestedSafeMode": pending_mode,
                "exitDelay": alarm_data.get("exitDelay"),
            }
        if pending_mode != previous_pending_mode:
            self._pending_force_arm_mode = pending_mode
            if pending_mode is None:
                self._pending_force_arm_data = None
                self._async_cancel_force_arm_pending_timeout()
                self._async_clear_force_arm_notification()
            else:
                self._async_create_force_arm_notification(station, pending_mode)
                self._async_start_force_arm_pending_timeout()

        safemode = getattr(station, "safe_mode", None)
        if safemode is None:
            safemode = station.data.get("safeMode")

        if safemode != self._safemode:
            LOGGER.debug(
                "Station %s safeMode changed from %s to %s",
                station.sn,
                self._safemode,
                safemode,
            )
            self._safemode = safemode

        self.async_write_ha_state()

    @callback
    def _async_create_force_arm_notification(self, station, safe_mode: str) -> None:
        """Create/update the HA notification for an SBS50 bypass prompt."""
        translations = self._force_arm_translations
        service_prefix = f"component.{DOMAIN}.services.force_arm"
        mode = translations.get(
            f"component.{DOMAIN}.selector.force_arm_mode.options.{safe_mode.lower()}",
            safe_mode,
        )
        button_name = f"{translations.get(service_prefix + '.name', 'Force Arm')} {mode}"
        action_url = self._force_arm_url(safe_mode)
        description = translations.get(service_prefix + ".description")
        persistent_notification.async_create(
            self.hass,
            (
                f"{description}\n\n"
                f"[**{button_name}**]({action_url})"
                if description else
                "One or more sensors are open.\n\n"
                f"[**{button_name}**]({action_url})\n\n"
                "Select the link to confirm the pending X-Sense arm request."
            ),
            title=translations.get(service_prefix + ".name", "X-Sense arm blocked"),
            notification_id=self._force_arm_notification_id,
        )
        LOGGER.debug(
            "X-Sense SBS50 force-arm notification created: station=%s mode=%s",
            station.sn,
            safe_mode,
        )

    @callback
    def _async_clear_force_arm_notification(self) -> None:
        """Dismiss the HA notification for a cleared SBS50 bypass prompt."""
        persistent_notification.async_dismiss(
            self.hass, self._force_arm_notification_id
        )

    @property
    def _force_arm_notification_id(self) -> str:
        """Return the stable notification id for this SBS50 alarm panel."""
        return f"{FORCE_ARM_NOTIFICATION_ID_PREFIX}{self._station_id}"

    def _force_arm_url(self, safe_mode: str) -> str:
        """Return the hidden HA action-panel URL for force-arm confirmation."""
        params = urlencode(
            {
                "entity_id": self.entity_id,
                "mode": safe_mode,
            }
        )
        return f"/{FORCE_ARM_FRONTEND_URL_PATH}#{params}"

    async def async_added_to_hass(self) -> None:
        """Subscribe to coordinator updates and read initial state."""
        # Persistent notifications are shared, so use HA's configured language.
        for category in ("services", "selector"):
            try:
                self._force_arm_translations.update(
                    await async_get_translations(
                        self.hass, self.hass.config.language, category, {DOMAIN}
                    )
                )
            except Exception:  # noqa: BLE001 - translation loading must not block alarm entities.
                LOGGER.warning("Could not load X-Sense %s translations", category)
        await super().async_added_to_hass()
        self._handle_coordinator_update()

    async def async_will_remove_from_hass(self) -> None:
        """Dismiss entry-owned notifications when the entity unloads."""
        self._async_cancel_arm_request_timeout()
        self._async_cancel_force_arm_pending_timeout()
        self._async_clear_force_arm_notification()
        await super().async_will_remove_from_hass()

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        """Disarm the alarm."""
        await self._set_safe_mode("Disarmed", force_arm="0")

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        """Arm in home mode."""
        await self._set_safe_mode("Home", force_arm="0")

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        """Arm in away mode."""
        await self._set_safe_mode("Away", force_arm="0")

    async def async_force_arm(self, mode: str) -> None:
        """Confirm the exact Home or Away request currently awaiting bypass."""
        station = self._station
        if station is None:
            raise xsense_error("station_unavailable")

        pending_mode = self._pending_force_arm_mode
        if pending_mode != mode:
            if mode in ("Home", "Away"):
                raise xsense_error(f"force_arm_not_pending_{mode.lower()}")
            raise xsense_error("force_arm_not_pending", mode=mode)

        await self._async_force_arm_mode(mode)

    async def async_force_arm_now(self, mode: str) -> None:
        """Force arm directly for a Home Assistant automation."""
        if self._station is None:
            raise xsense_error("station_unavailable")

        await self._async_force_arm_mode(mode)

    async def async_trigger_sos(self) -> None:
        """Trigger the SBS50 SOS alarm using the APK command."""
        station = self._station
        if station is None:
            raise xsense_error("station_unavailable")
        await self.coordinator.xsense.trigger_sos(station, sos_type="1")

    async def async_cancel_sos(self) -> None:
        """Cancel the SBS50 SOS alarm using the APK command."""
        station = self._station
        if station is None:
            raise xsense_error("station_unavailable")
        await self.coordinator.xsense.cancel_sos(station)

    async def async_cancel_alarm(self) -> None:
        """Cancel the active SBS50 sensor alarm using the APK command."""
        station = self._station
        if station is None:
            raise xsense_error("station_unavailable")
        await self.coordinator.xsense.cancel_alarm(station)

    async def async_set_sos_sound(self, audible: bool) -> None:
        """Choose flashing light only or flashing light plus buzzer for SOS."""
        station = self._station
        if station is None:
            raise xsense_error("station_unavailable")
        await self.coordinator.xsense.set_sos_sound(
            station, "1" if audible else "0"
        )

    async def _async_force_arm_mode(self, mode: str) -> None:
        """Send an APK force-arm command and clear any pending prompt."""
        station = self._station
        if station is None:
            raise xsense_error("station_unavailable")

        self._async_clear_arm_request(station)
        await self._set_safe_mode(mode, force_arm="1")
        self.async_write_ha_state()

    @callback
    def _async_clear_arm_request(self, station) -> None:
        """Clear local state for an APK-style mode request."""
        had_pending_prompt = self._pending_force_arm_mode is not None
        self._async_cancel_arm_request_timeout()
        self._async_cancel_force_arm_pending_timeout()
        self._active_normal_arm_mode = None
        station.set_alarm_data(
            {
                "forceReason": None,
                "safeModeAim": None,
                "requestedSafeMode": None,
                "exitDelay": None,
            }
        )
        self._pending_force_arm_mode = None
        self._pending_force_arm_data = None
        self._async_clear_force_arm_notification()
        if had_pending_prompt:
            # Coordinator entities are not automatically refreshed after actions.
            self.async_write_ha_state()

    @callback
    def _async_cancel_arm_request_timeout(self) -> None:
        """Cancel the active normal-arm response timeout."""
        if self._cancel_arm_request_timeout is not None:
            self._cancel_arm_request_timeout()
            self._cancel_arm_request_timeout = None

    @callback
    def _async_arm_request_timed_out(self, _now) -> None:
        """Expire an unanswered mode request like the APK's 60-second timer."""
        self._cancel_arm_request_timeout = None
        station = self._station
        if station is None:
            return
        if self._active_normal_arm_mode is None:
            return
        LOGGER.debug("Station %s arm request timed out", station.sn)
        self._async_clear_arm_request(station)
        self.async_write_ha_state()

    @callback
    def _async_start_arm_request_timeout(self) -> None:
        """Start the APK-aligned normal-arm response timeout."""
        self._async_cancel_arm_request_timeout()
        self._cancel_arm_request_timeout = async_call_later(
            self.hass,
            ARM_REQUEST_TIMEOUT_SECONDS,
            self._async_arm_request_timed_out,
        )

    @callback
    def _async_cancel_force_arm_pending_timeout(self) -> None:
        """Cancel the pending force-arm prompt expiry, if scheduled."""
        cancel = getattr(self, "_cancel_force_arm_pending_timeout", None)
        if cancel is not None:
            cancel()
            self._cancel_force_arm_pending_timeout = None

    @callback
    def _async_start_force_arm_pending_timeout(self) -> None:
        """Expire a pending force-arm prompt after the APK request window."""
        self._async_cancel_force_arm_pending_timeout()
        try:
            self._cancel_force_arm_pending_timeout = async_call_later(
                self.hass,
                FORCE_ARM_PENDING_TIMEOUT_SECONDS,
                self._async_force_arm_pending_timed_out,
            )
        except Exception:  # noqa: BLE001 - scheduling expiry must not break coordinator updates.
            LOGGER.debug(
                "Could not schedule force-arm prompt expiry", exc_info=True
            )
            self._cancel_force_arm_pending_timeout = None

    @callback
    def _async_force_arm_pending_timed_out(self, _now) -> None:
        """Clear an expired force-arm prompt and refresh the panel state."""
        self._cancel_force_arm_pending_timeout = None
        if self._pending_force_arm_mode is None:
            return
        station = self._station
        LOGGER.debug(
            "Station %s force-arm prompt expired", getattr(station, "sn", None)
        )
        if station is not None:
            self._async_clear_arm_request(station)
        else:
            self._pending_force_arm_mode = None
            self._pending_force_arm_data = None
            self._async_clear_force_arm_notification()
        self.async_write_ha_state()
        refresh = getattr(self.coordinator, "async_request_refresh", None)
        if callable(refresh):
            refresh()

    async def _set_safe_mode(self, safe_mode: str, *, force_arm: str) -> None:
        """Request a safeMode change through the APK app-mode shadow."""
        station = self._station
        if station is None:
            raise xsense_error("station_unavailable")

        LOGGER.debug(
            "Station %s requesting safeMode %s via appMode forceArm=%s",
            station.sn,
            safe_mode,
            force_arm,
        )

        coordinator: XSenseDataUpdateCoordinator = self.coordinator
        api = coordinator.xsense

        if safe_mode in ("Home", "Away") and force_arm == "0":
            if self._active_normal_arm_mode is not None:
                LOGGER.debug(
                    "Station %s ignored overlapping safeMode request %s while %s is pending",
                    station.sn,
                    safe_mode,
                    self._active_normal_arm_mode,
                )
                return
            # Match the APK's current reported mode, not a prior alarm snapshot.
            current_mode = getattr(station, "safe_mode", None)
            if current_mode is None:
                current_mode = station.data.get("safeMode")
            if current_mode == safe_mode:
                self._async_clear_arm_request(station)
                return
            self._async_clear_arm_request(station)
            self._active_normal_arm_mode = safe_mode
            station.set_alarm_data({"requestedSafeMode": safe_mode})
            self._async_start_arm_request_timeout()
        elif safe_mode == "Disarmed":
            self._async_clear_arm_request(station)

        try:
            await api.set_station_mode(station, safe_mode, force_arm=force_arm)
            LOGGER.debug(
                "Station %s sent appMode command %s forceArm=%s",
                station.sn,
                safe_mode,
                force_arm,
            )

        except Exception as ex:
            if force_arm == "0":
                self._async_clear_arm_request(station)
            LOGGER.exception(
                "Could not set safeMode %s forceArm=%s for station %s",
                safe_mode,
                force_arm,
                station.sn,
            )
            raise xsense_error("safe_mode_publish_failed") from ex
