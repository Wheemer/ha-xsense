"""Cover the UI boundaries that can bypass otherwise complete locale catalogs."""

import ast
import json
import re
import string
from pathlib import Path
from types import SimpleNamespace

import pytest

from custom_components.xsense.errors import async_error_message, xsense_error
from custom_components.xsense.recordings_media import XSenseRecordingsMediaSource

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "custom_components/xsense"
LOCALES = sorted((INTEGRATION / "translations").glob("*.json"))
SOURCE = json.loads((INTEGRATION / "strings.json").read_text())
NEW_EXCEPTIONS = {
    "settings_cloud_required", "settings_pending", "settings_disconnected",
    "broker_rejected", "broker_unconfirmed", "night_schedule_mqtt_required",
    "night_schedule_pending", "night_schedule_unconfirmed", "setting_unconfirmed",
    "invalid_sbs0a_setting", "local_control_unavailable",
    "media_no_camera", "media_unknown_camera", "media_unknown_recording",
    "media_unknown_identifier", "media_invalid_identifier", "media_waiting_sync",
    "media_playback_url_missing", "media_cached_unavailable", "media_direct_url_missing",
    "media_not_playable", "media_not_hls", "media_cache_failed", "media_hls_cache_failed",
    "media_hls_cache_empty", "media_hls_segment_failed", "webrtc_unsupported",
    "webrtc_ticket_unavailable", "webrtc_ticket_invalid", "webrtc_ticket_expired",
    "webrtc_start_failed",
    "force_arm_not_pending_home", "force_arm_not_pending_away",
    "mqtt_subscription_rejected",
    "fire_drill_firmware_required", "broker_firmware_required",
    "cloud_command_local_only", "mute_co_state_unsafe",
}


def fields(text):
    return sorted(field for _, field, _, _ in string.Formatter().parse(text) if field)


@pytest.mark.parametrize("path", LOCALES, ids=lambda path: path.stem)
def test_specific_errors_exist_in_every_supported_catalog(path):
    catalog = json.loads(path.read_text())
    for key in catalog["config_panel"]["media"]:
        assert re.fullmatch(r"[a-z0-9]+(?:[_-][a-z0-9]+)*", key), (path.stem, key)
    for key in NEW_EXCEPTIONS:
        source = SOURCE["exceptions"][key]["message"]
        localized = catalog["exceptions"][key]["message"]
        assert localized.strip()
        assert fields(localized) == fields(source), (path.stem, key)
        assert not fields(localized.format(
            device="SBS50", error="SIGNAL_DETAIL_123", version="1.7.0", model="XC0M-MR", station="SBS50",
        ))
        if path.stem != "en":
            assert localized != source, (path.stem, key)
    for key, value in SOURCE["config_panel"]["media"].items():
        text = catalog["config_panel"]["media"][key]
        assert fields(text) == fields(value)
        if path.stem != "en":
            assert text != value, (path.stem, key)
    for key in ("settings_cloud_required", "settings_pending", "settings_disconnected",
                "broker_rejected", "broker_unconfirmed"):
        text = catalog["options"]["error"][f"local_mqtt_{key}"]
        assert text == catalog["exceptions"][key]["message"].replace("{device}", "SBS50")
    assert catalog["options"]["error"]["local_mqtt_broker_firmware_required"] == (
        catalog["exceptions"]["broker_firmware_required"]["message"].replace("{version}", "1.7.0")
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("path", LOCALES, ids=lambda path: path.stem)
async def test_webrtc_protocol_errors_use_ha_translations_and_preserve_detail(monkeypatch, path):
    from homeassistant.helpers import translation

    catalog = json.loads(path.read_text())
    calls = []

    async def load(_hass, language, category, integrations):
        calls.append((language, category, integrations))
        return {
            f"component.xsense.exceptions.{key}.message": value["message"]
            for key, value in catalog["exceptions"].items()
        }

    monkeypatch.setattr(translation, "async_get_translations", load)
    hass = SimpleNamespace(config=SimpleNamespace(language=path.stem))
    for key in sorted(key for key in NEW_EXCEPTIONS if key.startswith("webrtc_")):
        result = await async_error_message(hass, key, error="SIGNAL_DETAIL_123")
        assert result == catalog["exceptions"][key]["message"].format(error="SIGNAL_DETAIL_123")
    assert all(call == (path.stem, "exceptions", {"xsense"}) for call in calls)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", LOCALES, ids=lambda path: path.stem)
async def test_media_browser_captions_and_warnings_follow_core_language(monkeypatch, path):
    from homeassistant.helpers import translation

    catalog = json.loads(path.read_text())["config_panel"]["media"]

    async def load(_hass, language, category, integrations):
        assert language == path.stem
        assert category == "config_panel"
        assert integrations == {"xsense"}
        return {f"component.xsense.config_panel.media.{key}": value for key, value in catalog.items()}

    monkeypatch.setattr(translation, "async_get_translations", load)
    media = XSenseRecordingsMediaSource(SimpleNamespace(config=SimpleNamespace(language=path.stem)))
    await media._async_load_media_translations()
    assert media.name == catalog["recordings_title"]
    assert media._media_text("no_clips", "No clips") == catalog["no_clips"]
    for prefix, key in (("Using stale recordings cache: ", "stale_cache"),
                        ("Could not refresh X-Sense recordings: ", "refresh_failed")):
        text = media._media_warning(prefix + "DNS_DETAIL_123")
        assert text == catalog[key].format(error="DNS_DETAIL_123")
    assert media._media_warning("Specific upstream diagnostic") == "Specific upstream diagnostic"


def test_native_error_boundaries_cannot_add_raw_english_errors():
    for filename in ("coordinator.py", "native_mqtt.py", "media_source.py", "recordings_media.py"):
        tree = ast.parse((INTEGRATION / filename).read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.id if isinstance(node.func, ast.Name) else ""
            if name in {"HomeAssistantError", "Unresolvable"}:
                assert not node.args, (filename, node.lineno)
                values = {item.arg: item.value for item in node.keywords}
                assert "translation_key" in values, (filename, node.lineno)
            if name == "xsense_error" and node.args and isinstance(node.args[0], ast.Constant):
                assert node.args[0].value in SOURCE["exceptions"], (filename, node.lineno)


def test_setup_and_options_form_and_abort_identifiers_have_translations():
    tree = ast.parse((INTEGRATION / "config_flow.py").read_text())
    for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
        section = SOURCE["options" if "Options" in cls.name else "config"]
        for node in ast.walk(cls):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            for keyword in node.keywords:
                if not isinstance(keyword.value, ast.Constant):
                    continue
                if node.func.attr in {"async_show_form", "async_show_menu"} and keyword.arg == "step_id":
                    assert keyword.value.value in section["step"], (cls.name, keyword.value.value)
                if node.func.attr == "async_abort" and keyword.arg == "reason":
                    assert keyword.value.value in section["abort"], (cls.name, keyword.value.value)


def test_distinct_failures_remain_distinct_and_use_native_error_metadata():
    for key in NEW_EXCEPTIONS:
        error = xsense_error(key, device="SBS50")
        assert error.translation_domain == "xsense"
        assert error.translation_key == key
    messages = [SOURCE["exceptions"][key]["message"] for key in NEW_EXCEPTIONS]
    assert len(messages) == len(set(messages))


@pytest.mark.parametrize("path", LOCALES, ids=lambda path: path.stem)
def test_force_arm_errors_do_not_insert_english_wire_modes(path):
    data = json.loads(path.read_text())
    for mode in ("home", "away"):
        text = data["exceptions"][f"force_arm_not_pending_{mode}"]["message"]
        assert data["selector"]["force_arm_mode"]["options"][mode] in text
        assert "{mode}" not in text


@pytest.mark.asyncio
async def test_protocol_translation_failure_preserves_the_specific_original_error(monkeypatch):
    from homeassistant.helpers import translation

    async def failed(*args, **kwargs):
        raise RuntimeError("translation unavailable")

    monkeypatch.setattr(translation, "async_get_translations", failed)
    text = await async_error_message(
        SimpleNamespace(config=SimpleNamespace(language="de")),
        "webrtc_start_failed", error="SIGNAL_DETAIL_123",
        fallback="X-Sense WebRTC startup failed: {error}",
    )
    assert text == "X-Sense WebRTC startup failed: SIGNAL_DETAIL_123"


def test_webrtc_fallbacks_match_the_english_source_and_remain_specific():
    tree = ast.parse((INTEGRATION / "camera.py").read_text())
    seen = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "async_error_message"):
            continue
        key = node.args[1].value
        fallback = next(item.value.value for item in node.keywords if item.arg == "fallback")
        assert fallback == SOURCE["exceptions"][key]["message"]
        seen.add(key)
    assert seen == {key for key in NEW_EXCEPTIONS if key.startswith("webrtc_")}


def test_player_control_browser_fixtures_cover_all_ha_supported_catalog_languages():
    labels = json.loads((ROOT / "tests/fixtures/player_localization_labels.json").read_text())
    aliases = {"nb", "zh-Hans", "zh-Hant"}
    # Assamese is an existing legacy catalog, not an HA frontend language.
    canonical = {path.stem for path in LOCALES} - aliases - {"as"}
    assert labels.keys() == canonical
    assert labels["no"]["tag"] == "nb"
    assert labels["pt"]["tag"] == "pt-PT"


@pytest.mark.asyncio
@pytest.mark.parametrize("station_type,version", [("SBS50", "1.4.7"), ("SBS0A", "1.0.0")])
async def test_drill_firmware_failure_stays_specific_at_the_ha_boundary(station_type, version):
    from homeassistant.exceptions import HomeAssistantError
    from test_fire_drill_controls import make_button, setup_drill
    from custom_components.xsense.python_xsense.exceptions import FeatureUnavailable

    api, station, device = setup_drill(station_type=station_type)
    station.set_data({"sw": "0.0.1"})
    control = make_button(api, station, device)
    with pytest.raises(HomeAssistantError) as error:
        await control.async_start_fire_drill()
    assert error.value.translation_key == "fire_drill_firmware_required"
    assert error.value.translation_placeholders == {"version": version, "station": station_type}
    assert isinstance(error.value.__cause__, FeatureUnavailable)
    assert f"{station_type} firmware {version}" in str(error.value.__cause__)
    api.do_thing.assert_not_awaited()


@pytest.mark.asyncio
async def test_co_mute_restriction_is_translated_without_bypassing_safety():
    from homeassistant.exceptions import HomeAssistantError
    from test_fire_drill_controls import make_button, setup_drill
    from custom_components.xsense.python_xsense.device import Device
    from custom_components.xsense.python_xsense.exceptions import FeatureUnavailable

    api, station, _ = setup_drill()
    device = Device(station, deviceId="co-device", deviceSn="00000002", deviceType="XC0M-MR")
    device.set_data({"online":"1", "standard":"0", "coPpm":211})
    control = make_button(api, station, device, key="mute")
    with pytest.raises(HomeAssistantError) as error:
        await control.async_press()
    assert error.value.translation_key == "mute_co_state_unsafe"
    assert error.value.translation_placeholders == {"model":"XC0M-MR"}
    assert isinstance(error.value.__cause__, FeatureUnavailable)
    api.do_thing.assert_not_awaited()


def test_device_library_feature_reason_codes_have_native_ha_translations():
    tree = ast.parse((INTEGRATION / "python_xsense/async_xsense.py").read_text())
    found = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "FeatureUnavailable"):
            reason = next(item.value.value for item in node.keywords if item.arg == "reason")
            assert reason in SOURCE["exceptions"]
            for path in LOCALES:
                catalog = json.loads(path.read_text())
                assert fields(catalog["exceptions"][reason]["message"]) == fields(
                    SOURCE["exceptions"][reason]["message"])
            found.add(reason)
    assert found == {"fire_drill_firmware_required", "broker_firmware_required",
                     "cloud_command_local_only", "mute_co_state_unsafe",
                     "entity_unavailable", "unsupported_option"}
