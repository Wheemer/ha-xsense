"""Keep runtime minimums compatible without disabling dependency updates."""

from pathlib import Path

import yaml


def test_pip_updates_preserve_already_compatible_version_ranges():
    root = Path(__file__).resolve().parents[1]
    config = yaml.safe_load((root / ".github/dependabot.yml").read_text())
    pip_updates = [item for item in config["updates"] if item["package-ecosystem"] == "pip"]
    assert pip_updates
    assert all(item["versioning-strategy"] == "increase-if-necessary" for item in pip_updates)
    assert all(item["schedule"]["interval"] == "weekly" for item in pip_updates)
    assert all(item.get("open-pull-requests-limit", 5) > 0 for item in pip_updates)
