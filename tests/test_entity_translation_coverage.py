import json
from pathlib import Path

from homeassistant.helpers.typing import UNDEFINED

from custom_components.xsense import (
    binary_sensor,
    button,
    camera,
    config_flow,
    event,
    number,
    select,
    sensor,
    switch,
)

ROOT = Path(__file__).parents[1]
STRINGS = ROOT / "custom_components/xsense/strings.json"
INTEGRATION = ROOT / "custom_components/xsense"


ENTITY_DESCRIPTIONS = {
    "binary_sensor": binary_sensor._ALL_SENSORS,
    "event": (
        event.AI_DETECTION_DESCRIPTION,
        event.MOTION_DESCRIPTION,
        event.MAILBOX_ALARM_DESCRIPTION,
    ),
    "button": button.BUTTONS,
    "number": number.NUMBERS,
    "select": select.SELECTS,
    "sensor": sensor._ALL_SENSORS,
    "switch": switch.SWITCHES,
}


DEVICE_CLASS_ONLY_SENSOR_KEYS = {"temperature", "humidity", "battery"}
DEVICE_CLASS_ONLY_BINARY_SENSORS = {
    "gas_alarm_status": "gas",
    "co_alarm_status": "carbon_monoxide",
    "smoke_alarm_status": "smoke",
}
ACTION_ERROR_FILES = (
    "alarm_control_panel.py",
    "button.py",
    "mqtt.py",
    "number.py",
    "select.py",
    "switch.py",
)
EXPECTED_EXCEPTION_KEYS = {
    "recording_cache_failed",
    "force_arm_invalid_link",
    "force_arm_request_failed",
    "cooldown_state_unknown",
    "entity_unavailable",
    "force_arm_not_pending",
    "ids_missing",
    "ids_required",
    "invalid_radon_threshold",
    "invalid_schedule_time_format",
    "light_power_switch_required",
    "minimum_greater_than_maximum",
    "mqtt_error",
    "mqtt_not_connected",
    "mqtt_topic_not_string",
    "range_pair_missing",
    "safe_mode_publish_failed",
    "sbs50_station_required",
    "schedule_time_out_of_range",
    "schedule_weekday_range",
    "schedule_weekday_required",
    "select_not_writable",
    "station_unavailable",
    "subscription_remove_twice",
    "unsupported_option",
}
EXPECTED_SELECTOR_KEYS = {
    "drill_alarm_type": {"smoke", "co", "gas"},
    "force_arm_mode": {"home", "away"},
    "recording_cache_mode": {"playback_only", "retained"},
    "recording_media_clips_order": {"ascending", "descending"},
    "recording_media_days_order": {"ascending", "descending"},
    "recording_notification_quality": {"hd", "sd"},
}


def _entity_strings() -> dict:
    return json.loads(STRINGS.read_text(encoding="utf-8"))["entity"]


def _strings() -> dict:
    return json.loads(STRINGS.read_text(encoding="utf-8"))


def test_entity_descriptions_have_translation_keys_or_core_device_class_names():
    strings = _entity_strings()

    for domain, descriptions in ENTITY_DESCRIPTIONS.items():
        for description in descriptions:
            if domain == "binary_sensor" and description.key in DEVICE_CLASS_ONLY_BINARY_SENSORS:
                assert description.device_class == DEVICE_CLASS_ONLY_BINARY_SENSORS[description.key]
                assert description.translation_key is None
                assert description.name in (None, UNDEFINED)
                continue
            if domain == "sensor" and description.key in DEVICE_CLASS_ONLY_SENSOR_KEYS:
                assert description.translation_key is None
                assert description.name in (None, UNDEFINED)
                continue

            assert description.translation_key, (
                f"{domain}.{description.key} should use translation_key"
            )
            assert description.name in (None, UNDEFINED), (
                f"{domain}.{description.key} should not keep hardcoded name"
            )
            assert description.translation_key in strings[domain]


def test_event_module_descriptions_are_all_covered():
    keys = {
        value.key
        for value in vars(event).values()
        if isinstance(value, event.XSenseEventEntityDescription)
    }
    assert keys == {d.key for d in ENTITY_DESCRIPTIONS["event"]}


def test_camera_description_has_no_translation_key_by_design():
    assert camera.CAMERA_DESCRIPTION.translation_key is None
    assert "camera" not in _entity_strings()


def test_camera_entity_description_uses_device_name_only():
    assert camera.XSenseCameraEntityDescription(key="camera", name=None).name is None


def test_alarm_control_panel_uses_translation_key():
    source = (INTEGRATION / "alarm_control_panel.py").read_text(encoding="utf-8")

    assert '_attr_translation_key = "alarm"' in source
    assert "_attr_name" not in source
    assert "alarm" in _entity_strings()["alarm_control_panel"]


def test_action_exception_translation_keys_are_registered():
    exceptions = _strings()["exceptions"]

    expected = EXPECTED_EXCEPTION_KEYS | {
        "settings_cloud_required", "settings_pending", "settings_disconnected",
        "broker_rejected", "broker_unconfirmed", "night_schedule_mqtt_required",
        "night_schedule_pending", "night_schedule_unconfirmed",
        "setting_unconfirmed", "invalid_sbs0a_setting", "local_control_unavailable",
        "media_no_camera", "media_unknown_camera", "media_unknown_recording",
        "media_unknown_identifier", "media_invalid_identifier", "media_waiting_sync",
        "media_playback_url_missing", "media_cached_unavailable", "media_direct_url_missing",
        "media_not_playable", "media_not_hls", "media_cache_failed",
        "media_hls_cache_failed", "media_hls_cache_empty", "media_hls_segment_failed",
        "webrtc_unsupported", "webrtc_ticket_unavailable", "webrtc_ticket_invalid",
        "webrtc_ticket_expired", "webrtc_start_failed",
        "force_arm_not_pending_home", "force_arm_not_pending_away",
        "mqtt_subscription_rejected",
        "fire_drill_firmware_required", "broker_firmware_required",
        "cloud_command_local_only", "mute_co_state_unsafe",
    }
    assert set(exceptions) == expected
    assert all(exceptions[key]["message"] for key in EXPECTED_EXCEPTION_KEYS)


def test_recording_options_use_translatable_selectors():
    strings = _strings()
    selectors = strings["selector"]

    assert set(selectors) == EXPECTED_SELECTOR_KEYS.keys()
    for key, options in EXPECTED_SELECTOR_KEYS.items():
        assert set(selectors[key]["options"]) == options

    schema = config_flow.options_schema(include_recording_options=True)
    for marker, validator in schema.schema.items():
        key = marker.schema
        if key not in EXPECTED_SELECTOR_KEYS:
            continue
        assert validator.config["translation_key"] == key
        assert set(validator.config["options"]) == EXPECTED_SELECTOR_KEYS[key]


def test_action_modules_do_not_raise_raw_homeassistant_errors():
    for file_name in ACTION_ERROR_FILES:
        source = (INTEGRATION / file_name).read_text(encoding="utf-8")

        assert "HomeAssistantError(" not in source
        assert "xsense_error(" in source
