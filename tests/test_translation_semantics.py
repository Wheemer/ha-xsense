"""Protect corrected alarm meanings, separately from structural validation."""

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TRANSLATIONS = ROOT / "custom_components/xsense/translations"
GLOSSARY = json.loads((Path(__file__).parent / "fixtures/translation_semantics.json").read_text())
MQTT = json.loads((Path(__file__).parent / "fixtures/local_mqtt_translation_semantics.json").read_text())
LOCALES = sorted({*GLOSSARY["translations"], *GLOSSARY["aliases"]})


def _value(data, path):
    for key in path.split("."):
        data = data[key]
    return data


@pytest.mark.parametrize("locale", LOCALES)
def test_alarm_terms_preserve_the_reviewed_context(locale):
    canonical = GLOSSARY["aliases"].get(locale, locale)
    expected = GLOSSARY["translations"][canonical]
    assert len(expected) == len(GLOSSARY["paths"])
    actual = json.loads((TRANSLATIONS / f"{locale}.json").read_text())
    for path, text in zip(GLOSSARY["paths"], expected, strict=True):
        assert _value(actual, path) == text, (locale, path)
    for path, text in GLOSSARY["overrides"].get(canonical, {}).items():
        assert _value(actual, path) == text, (locale, path)


def test_semantic_review_covers_every_supported_locale():
    assert {path.stem for path in TRANSLATIONS.glob("*.json")} == set(LOCALES)


def test_english_source_uses_the_same_unambiguous_test_result():
    source = json.loads((ROOT / "custom_components/xsense/strings.json").read_text())
    assert _value(source, GLOSSARY["paths"][1]) == GLOSSARY["translations"]["en"][1]


@pytest.mark.parametrize("locale", LOCALES)
def test_mqtt_errors_are_not_success_messages_and_station_scope_is_explicit(locale):
    canonical = GLOSSARY["aliases"].get(locale, locale)
    actual = json.loads((TRANSLATIONS / f"{locale}.json").read_text())
    expected = MQTT["translations"][canonical]
    assert len(expected) == len(MQTT["paths"])
    assert expected[1] != expected[2]
    for paths, text in zip(MQTT["paths"], expected, strict=True):
        for path in paths:
            assert _value(actual, path) == text, (locale, path)
            assert "SBS50" in text
    if locale == "en":
        source = json.loads((ROOT / "custom_components/xsense/strings.json").read_text())
        for paths, text in zip(MQTT["paths"], expected, strict=True):
            for path in paths:
                assert _value(source, path) == text


@pytest.mark.parametrize("locale", LOCALES)
def test_co_measurement_labels_keep_the_chemical_identifier(locale):
    actual = json.loads((TRANSLATIONS / f"{locale}.json").read_text())
    for key in ("co_reading", "co_level", "peak_co_level", "peak_co_level_time"):
        assert "CO" in actual["entity"]["sensor"][key]["name"], (locale, key)


def test_localized_readmes_do_not_leak_the_english_camera_paragraph():
    untranslated = "Supported camera setup and tuning controls are exposed in Home Assistant"
    for path in (ROOT / "readme").glob("README_*.md"):
        if path.name != "README_en.md":
            assert untranslated not in path.read_text(), path.name


def test_backup_privacy_warning_is_fully_localized():
    source = (ROOT / "custom_components/xsense/frontend/migration-localize.js").read_text()
    catalogs = json.loads(source[source.index("{"):source.rindex(";")])
    warning = "Backup files contain private device settings and automation configurations. Do not share them publicly."
    for locale, catalog in catalogs.items():
        if locale != "en":
            assert "Backup files contain private device settings" not in catalog[warning], locale
    assert catalogs["sl"][warning] == (
        "Varnostne kopije vsebujejo zasebne nastavitve naprav in konfiguracije avtomatizacij. Ne delite jih javno."
    )


def test_keypad_documentation_describes_passcodes_not_programming():
    dutch = (ROOT / "readme/README_nl.md").read_text()
    assert "Coderingsautomatiseringen" not in dutch
    assert "Automatiseringen met SKP0A-toegangscodes" in dutch
    for locale, wrong in (("zh-CN", "键盘代码"), ("zh-TW", "鍵盤程式碼")):
        assert wrong not in (ROOT / f"readme/README_{locale}.md").read_text()
