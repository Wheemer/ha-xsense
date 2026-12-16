"""Guard operational documentation against stale implementation details."""

import ast
import json
import re
import struct
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "xsense"


def _language_guides():
    return [
        path for path in sorted((ROOT / "readme").glob("README_*.md"))
        if path.name != "README_cn.md"
    ]


def test_supported_baseline_matches_metadata_ci_and_current_guides():
    minimum = "2026.12.2"
    assert json.loads((ROOT / "hacs.json").read_text())["homeassistant"] == minimum
    workflow = yaml.safe_load((ROOT / ".github/workflows/tests.yaml").read_text())
    job = workflow["jobs"]["pytest"]
    assert job["strategy"]["matrix"] == {"mode": ["standard", "loopback"]}
    assert minimum in job["name"]
    install = next(step for step in job["steps"] if step["name"] == "Install dependencies")
    assert f"homeassistant=={minimum}" in install["run"]
    for path in [ROOT / "README.md", ROOT / "UPDATING.md", ROOT / "SECURITY.md",
                 ROOT / ".github/ISSUE_TEMPLATE/custom.md", *_language_guides()]:
        text = path.read_text(encoding="utf-8")
        assert minimum in text, path.name
        assert "2026.4.0" not in text, path.name


def test_storage_migration_help_lists_actual_cache_directories():
    for path in [COMPONENT / "strings.json", *sorted((COMPONENT / "translations").glob("*.json"))]:
        data = json.loads(path.read_text(encoding="utf-8"))
        description = data["options"]["step"]["confirm_recording_media_storage_path"]["description"]
        for directory in ("hls", "videos", "thumbs"):
            assert f"`{directory}`" in description, (path.name, directory)


def test_all_readmes_describe_required_event_type_and_blueprint_bus():
    for path in _language_guides():
        text = path.read_text(encoding="utf-8")
        paragraphs = [line for line in text.splitlines() if "`event.received`" in line]
        assert paragraphs, path.name
        assert all("`options.event_type`" in line for line in paragraphs), path.name
        assert "`xsense_camera_event`" in text, path.name
        for block in re.findall(r"```yaml\s*\n(.*?)```", text, re.DOTALL):
            if "trigger: event.received" not in block:
                continue
            automation = yaml.safe_load(block)
            for trigger in automation["triggers"]:
                if trigger["trigger"] == "event.received":
                    assert trigger["options"]["event_type"], path.name
                    assert trigger["target"]["entity_id"], path.name


def test_notification_quality_help_does_not_describe_removed_capture():
    data = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
    description = data["options"]["step"]["init"]["data_description"]["recording_notification_quality"]
    assert "capture" not in description
    assert "URLs" in description


def test_every_readme_keeps_entry_cleanup_note_with_storage_modes():
    marker = "<!-- xsense-cache-entry-ownership -->"
    for path in _language_guides():
        text = path.read_text(encoding="utf-8")
        assert text.count(marker) == 1, path.name
        assert text.index("<!-- xsense-recording-storage-modes -->") < text.index(marker)
        paragraph = text.split(marker, 1)[1].strip().split("\n\n", 1)[0]
        assert paragraph and not paragraph.startswith(("#", "[", "<!--")), path.name


def test_language_guides_share_current_requirements_and_navigation():
    minimum = json.loads((ROOT / "hacs.json").read_text())["homeassistant"]
    for path in _language_guides():
        text = path.read_text(encoding="utf-8")
        assert minimum in text, path.name
        assert text.count("<!-- xsense-current-setup -->") == 1, path.name
        assert "Settings → Devices & services → Add integration" in text, path.name
        for target in ("../UPDATING.md", "../ENTITY_CHANGES.md", "LOCAL_MQTT.md",
                       "SBS50_INTRUSION_EVENTS.md", "RECORDINGS.md", "FIRE_DRILL.md"):
            assert target in text, (path.name, target)
        assert text.startswith("# X-Sense Home Security\n"), path.name
        for stale in ("v1.4.x", "v1.2.6.x", "Entity changes:"):
            assert stale not in text, (path.name, stale)


def test_transport_instructions_do_not_reference_removed_detector_flow():
    aliases = {"no": "nb", "zh-CN": "zh-Hans", "zh-TW": "zh-Hant"}
    for path in _language_guides():
        locale = path.stem.removeprefix("README_")
        translation = COMPONENT / "translations" / f"{aliases.get(locale, locale)}.json"
        if locale == "en":
            translation = COMPONENT / "strings.json"
        steps = json.loads(translation.read_text(encoding="utf-8"))["options"]["step"]
        text = path.read_text(encoding="utf-8")
        if locale == "en":
            assert steps["local_mqtt"]["data"]["local_only"] in text
        else:
            old_menu = steps["init"]["menu_options"]["local_mqtt_device"]
            old_toggle = steps["local_mqtt_transport"]["data"]["local_only"]
            assert not any(
                old_menu in line and old_toggle in line for line in text.splitlines()
            ), path.name


def test_every_supported_language_has_a_linked_canonical_guide():
    aliases = {"nb": "no", "zh-Hans": "zh-CN", "zh-Hant": "zh-TW"}
    locales = {
        aliases.get(path.stem, path.stem)
        for path in (COMPONENT / "translations").glob("*.json")
    }
    guides = {path.stem.removeprefix("README_") for path in _language_guides()}
    assert guides == locales
    landing = (ROOT / "README.md").read_text(encoding="utf-8")
    for locale in guides:
        assert f"readme/README_{locale}.md" in landing, locale


class _ImageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            self.images.append(dict(attrs))


def test_language_guides_reuse_approved_theme_paired_branding():
    expected = {
        "../assets/home-assistant-wordmark-color-on-dark.png#gh-dark-mode-only",
        "../assets/home-assistant-wordmark-color-on-light.png#gh-light-mode-only",
        "../custom_components/xsense/brand/dark_logo@2x.png#gh-dark-mode-only",
        "../custom_components/xsense/brand/logo@2x.png#gh-light-mode-only",
    }
    for path in _language_guides():
        parser = _ImageParser()
        parser.feed(path.read_text(encoding="utf-8"))
        assert {image["src"] for image in parser.images} == expected, path.name
        assert len(parser.images) == 4, path.name
        for image in parser.images:
            assert image.get("alt"), path.name
            assert (path.parent / image["src"].split("#")[0]).is_file(), path.name
            assert "height" not in image, path.name


def test_language_guides_keep_the_illustrated_configuration_examples():
    examples = {
        "device sharing": "9cc18693-5f37-49c5-a67d-22602fa7eef5",
        "account configuration": "48c5e923-a6a0-4a47-8f26-8ef3954ea34b",
        "device overview": "42b33b6b-ecd9-45f6-99fc-314a0abd9bbe",
    }
    for path in _language_guides():
        text = path.read_text(encoding="utf-8")
        for label, image_id in examples.items():
            assert image_id in text, (path.name, label)


def test_complete_png_brand_set_has_matching_double_resolution():
    brand = COMPONENT / "brand"
    for name in ("icon", "dark_icon", "logo", "dark_logo"):
        dimensions = []
        for suffix in ("", "@2x"):
            data = (brand / f"{name}{suffix}.png").read_bytes()
            assert data[:8] == b"\x89PNG\r\n\x1a\n"
            assert data[12:16] == b"IHDR"
            dimensions.append(struct.unpack(">II", data[16:24]))
            assert data[25] == 6, name  # RGBA PNG, not a flattened background.
        assert dimensions[1] == tuple(value * 2 for value in dimensions[0]), name
        if name in ("icon", "dark_icon"):
            assert dimensions == [(256, 256), (512, 512)], name


def test_chinese_alias_stays_a_short_redirect():
    text = (ROOT / "readme/README_cn.md").read_text(encoding="utf-8")
    assert "README_zh-CN.md" in text
    assert len(text.splitlines()) <= 10
    assert "## " not in text
    assert "<!-- xsense-recording-storage-modes -->" not in text


def test_rtl_guides_keep_markdown_blank_lines():
    for language in ("ar", "he", "fa"):
        text = (ROOT / f"readme/README_{language}.md").read_text(encoding="utf-8")
        assert text.count('<div dir="rtl">') == 1
        assert '<div dir="rtl">\n\n' in text
        assert text.rstrip().endswith("</div>")
        for block in re.findall(r"```[^\n]*\n.*?^```", text, re.MULTILINE | re.DOTALL):
            assert f'<div dir="ltr">\n\n{block}\n\n</div>' in text


def test_current_guides_have_no_missing_local_link_targets():
    paths = [ROOT / "README.md", ROOT / "UPDATING.md", *(ROOT / "readme").glob("*.md")]
    for path in paths:
        text = path.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(<?([^\s)>]+)>?\)", text):
            url = urlsplit(target)
            if url.scheme or url.netloc or not url.path:
                continue
            assert (path.parent / unquote(url.path)).is_file(), (path.name, target)


def test_local_mqtt_table_covers_source_model_families():
    tree = ast.parse((COMPONENT / "local_transport.py").read_text())
    discovery = next(
        node.value for node in tree.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "_DISCOVERY_ONLY_CHANNELS"
                for target in node.targets)
    )
    models = {"XS0B-MR", "XS01-M", "XH02-M", *ast.literal_eval(discovery)}
    text = (ROOT / "readme/LOCAL_MQTT.md").read_text()
    for model in models:
        assert f"| {model} |" in text, model
    assert "All three supported" not in text
    assert "retained clear" in text


def test_backup_guide_describes_disk_recording_recovery():
    text = (ROOT / "BACKUP.md").read_text(encoding="utf-8")
    assert "Starting with v1.7.2" in text
    assert "complete cached MP4 and HLS recordings" in text
    assert "same storage directory" in text
    assert "Normal cache-retention" in text
    assert "guarantee every existing cached clip is reattached" not in text


def test_migration_and_player_guides_remain_discoverable():
    text = (ROOT / "README.md").read_text()
    landing_notice = text.split("## Overview", maxsplit=1)[0]
    assert "No customizations to preserve? No export/import is needed." in landing_notice
    assert "Marketplace removes the old setup, devices and entities during uninstall" in landing_notice
    assert "before choosing **Delete and uninstall**" in landing_notice
    assert "keep the existing entry" not in landing_notice
    assert "UPDATING.md#switching-from-jarnsens-repository" in landing_notice
    assert "Keine individuellen Anpassungen" in landing_notice
    assert "Dann ist kein Export/Import nötig" in landing_notice
    for target in ("readme/LOCAL_MQTT.md", "readme/RECORDINGS.md", "readme/SBS50_INTRUSION_EVENTS.md"):
        assert target in text
    updating = (ROOT / "UPDATING.md").read_text()
    assert "Jarnsen/ha-xsense-component_test" in updating
    assert "Wheemer/ha-xsense" in updating
    assert "X-Sense Migration" in updating
    assert "### If you have not customized X-Sense" in updating
    assert "### If you customized X-Sense" in updating
    assert "This creates a new Home Assistant setup" in updating
    assert "**Show backup panel**" in updating
    assert "The Configure form controls panel visibility; it is not the import page." in updating
    assert updating.index("**Show backup panel**") < updating.index("**Check import**")
    assert "Keep the existing X-Sense config entry" not in updating
    assert updating.index("choose **Export backup**") < updating.index("delete each old X-Sense entry")
    assert re.search(r"no export/import\s+is needed", updating, re.IGNORECASE)
    recordings = (ROOT / "readme/RECORDINGS.md").read_text()
    for topic in ("Timeline", "Next Clip", "Storage", "retry", "same camera"):
        assert topic in recordings


def test_installation_and_update_guides_offer_the_correct_one_click_repository():
    assert "marketplace_repository.svg" not in (ROOT / "README.md").read_text()
    for path in (ROOT / "readme/README_en.md", ROOT / "UPDATING.md"):
        text = path.read_text(encoding="utf-8")
        assert "https://my.home-assistant.io/badges/marketplace_repository.svg" in text
        links = re.findall(r'https://my\.home-assistant\.io/redirect/marketplace_repository/\?[^\s"<>)]*', text)
        assert len(links) == 1, path.name
        target = urlsplit(links[0].replace("&amp;", "&"))
        assert parse_qs(target.query) == {
            "owner": ["Wheemer"], "repository": ["ha-xsense"], "category": ["integration"]
        }, path.name
    updating = (ROOT / "UPDATING.md").read_text()
    assert updating.index("marketplace_repository.svg") < updating.index("### If you customized X-Sense")
    customized = re.sub(r"\s+", " ", updating.split("### If you customized X-Sense", maxsplit=1)[1])
    assert "Make a full Home Assistant backup" in customized
    assert "Do not delete X-Sense under Settings > Devices & services" not in updating


def test_transfer_guide_distinguishes_package_uninstall_from_entry_deletion():
    updating = (ROOT / "UPDATING.md").read_text(encoding="utf-8")
    simple, customized = updating.split("### If you customized X-Sense", maxsplit=1)
    simple = re.sub(r"\s+", " ", simple)
    customized = re.sub(r"\s+", " ", customized)
    assert "choose **Uninstall**" in simple
    assert "choose **Delete and uninstall**" in simple
    assert "the old registry IDs and customizations are not preserved automatically" in simple
    assert "Do **not** delete" not in simple
    assert "choose **Uninstall**" in customized
    assert customized.index("choose **Export backup**") < customized.index("**Delete and uninstall**")
    assert customized.index("**Delete and uninstall**") < customized.index("**Restore backup**")
    assert "https://www.home-assistant.io/integrations/marketplace/#uninstalling-a-repository" in updating


def test_localized_transfer_summaries_point_to_current_marketplace_workflow():
    for path in _language_guides():
        text = path.read_text(encoding="utf-8")
        if path.name == "README_en.md":
            assert "Marketplace requires removing the old" in text
            assert "keep the existing entry" not in text
        else:
            assert "[English](../UPDATING.md#switching-from-jarnsens-repository)" in text, path.name


def test_export_import_is_explicitly_optional_for_uncustomized_setups():
    phrase = "Export/import is not needed if there are no customizations to preserve."
    for path in (ROOT / "UPDATING.md", ROOT / "BACKUP.md", ROOT / "readme/README_en.md"):
        normalized = re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))
        assert phrase in normalized, path.name
    for path in _language_guides():
        text = path.read_text(encoding="utf-8")
        assert "../UPDATING.md#if-you-have-not-customized-x-sense" in text, path.name
        assert text.index("#if-you-have-not-customized-x-sense") < text.index("#switching-from-jarnsens-repository"), path.name
