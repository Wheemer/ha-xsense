"""Runtime ranges must permit the supported Core's shared package constraints."""

import json
from importlib.resources import files
from pathlib import Path

import pytest
from packaging.requirements import Requirement


def _core_sdk_pins():
    source = files("homeassistant").joinpath("package_constraints.txt").read_text()
    result = {}
    for line in source.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        requirement = Requirement(line)
        if requirement.name in {"boto3", "botocore"}:
            result[requirement.name] = next(
                item.version for item in requirement.specifier if item.operator == "=="
            )
    assert set(result) == {"boto3", "botocore"}
    return result


@pytest.mark.parametrize("source", ["manifest", "requirements-runtime.txt"])
def test_runtime_ranges_allow_core_sdk_pins(source):
    root = Path(__file__).resolve().parents[1]
    requirements = (
        json.loads((root / "custom_components/xsense/manifest.json").read_text())["requirements"]
        if source == "manifest" else (root / source).read_text().splitlines()
    )
    pins = _core_sdk_pins()
    for line in requirements:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        requirement = Requirement(line)
        if requirement.name in pins:
            assert requirement.specifier.contains(pins[requirement.name]), (
                f"{line} excludes Home Assistant's {requirement.name}=={pins[requirement.name]}"
            )


@pytest.mark.parametrize("name", ["boto3", "botocore"])
def test_proposed_sdk_floor_excludes_the_supported_core(name):
    assert not Requirement(f"{name}>=1.45.3").specifier.contains(_core_sdk_pins()[name])
