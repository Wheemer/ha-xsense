"""Pending force-arm prompts must expire instead of staying actionable."""

from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from custom_components.xsense import alarm_control_panel as alarm


class FakeStation:
    def __init__(self):
        self.entity_id = "base"
        self.sn = "BASESN"
        self.name = "Base"
        self.type = "SBS50"
        self.online = True
        self.data = {}
        self.safe_mode = "Disarmed"
        self.alarm_data = {}
        self._xsense_mode_result = {}

    def set_alarm_data(self, updates):
        self.alarm_data.update(updates)


def _panel(monkeypatch, station):
    scheduled = []

    def fake_call_later(_hass, delay, callback):
        scheduled.append((delay, callback))

        def cancel():
            scheduled.append(("cancelled", callback))

        return cancel

    monkeypatch.setattr(alarm, "async_call_later", fake_call_later)
    notifications = NS(
        async_create=Mock(),
        async_dismiss=Mock(),
    )
    monkeypatch.setattr(alarm, "persistent_notification", notifications)

    coordinator = NS(
        _alarm_mode_station=station,
        entry=NS(entry_id="entry"),
        active_intrusion_sensors={},
        async_request_refresh=Mock(),
    )
    panel = alarm.XSenseAlarmControlPanel.__new__(alarm.XSenseAlarmControlPanel)
    panel.coordinator = coordinator
    panel.hass = NS()
    panel._station_id = station.entity_id
    panel._entry_id = "entry"
    panel._attr_unique_id = f"{station.sn}_alarm"
    panel._bound_station = station
    panel._safemode = None
    panel._active_normal_arm_mode = "Home"
    panel._pending_force_arm_mode = None
    panel._pending_force_arm_data = None
    panel._cancel_arm_request_timeout = None
    panel._cancel_force_arm_pending_timeout = None
    panel._force_arm_translations = {}
    writes = []
    panel.async_write_ha_state = lambda: writes.append(True)
    return panel, scheduled, notifications, writes, coordinator


def _become_pending(panel, station):
    station._xsense_mode_result = {
        "kind": "confirmation",
        "forceReason": [{"deviceSN": "door-sn"}],
        "exitDelay": "0",
    }
    panel._handle_coordinator_update()
    assert panel._pending_force_arm_mode == "Home"


def test_pending_force_arm_prompt_expires_after_apk_window(monkeypatch):
    station = FakeStation()
    panel, scheduled, notifications, writes, coordinator = _panel(monkeypatch, station)

    _become_pending(panel, station)

    delays = [delay for delay, _cb in scheduled if isinstance(delay, (int, float))]
    assert alarm.FORCE_ARM_PENDING_TIMEOUT_SECONDS in delays
    assert alarm.FORCE_ARM_PENDING_TIMEOUT_SECONDS == 60
    notifications.async_create.assert_called()

    expiry = next(
        cb for delay, cb in scheduled if delay == alarm.FORCE_ARM_PENDING_TIMEOUT_SECONDS
    )
    expiry(None)

    assert panel._pending_force_arm_mode is None
    assert panel._pending_force_arm_data is None
    assert station.alarm_data.get("forceReason") is None
    notifications.async_dismiss.assert_called()
    coordinator.async_request_refresh.assert_called()
    assert writes


def test_pending_force_arm_expiry_is_noop_after_confirmation(monkeypatch):
    station = FakeStation()
    panel, scheduled, _notifications, _writes, _coordinator = _panel(monkeypatch, station)

    _become_pending(panel, station)
    expiry = next(
        cb for delay, cb in scheduled if delay == alarm.FORCE_ARM_PENDING_TIMEOUT_SECONDS
    )

    # Confirming the prompt clears it and cancels the expiry timer.
    panel._async_clear_arm_request(station)
    assert panel._pending_force_arm_mode is None
    assert ("cancelled", expiry) in scheduled

    # A late timer fire must not error or resurrect state.
    expiry(None)
    assert panel._pending_force_arm_mode is None


@pytest.mark.asyncio
async def test_force_arm_after_expiry_is_rejected(monkeypatch):
    station = FakeStation()
    panel, scheduled, _n, _w, _c = _panel(monkeypatch, station)
    _become_pending(panel, station)
    expiry = next(
        cb for delay, cb in scheduled if delay == alarm.FORCE_ARM_PENDING_TIMEOUT_SECONDS
    )
    expiry(None)

    from custom_components.xsense.errors import xsense_error  # noqa: F401
    from homeassistant.exceptions import HomeAssistantError

    with pytest.raises(HomeAssistantError):
        await panel.async_force_arm("Home")
