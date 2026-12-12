"""Run the player interval/translation regressions in the regular suite."""

import json
import shutil
import subprocess
from pathlib import Path


def test_recordings_player_ui():
    node = shutil.which("node")
    assert node is not None
    result = subprocess.run(
        [node, "--test", str(Path(__file__).with_suffix(".mjs"))],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_player_assets_are_bundled_with_license_and_pinned_dependency():
    root = Path(__file__).resolve().parents[1]
    vendor = root / "custom_components/xsense/frontend/vendor/videojs"
    package = json.loads((root / "package.json").read_text())
    assert package["devDependencies"]["@videojs/html"] == "10.9.0"
    assert "plyr" not in package["devDependencies"]
    for filename in ("videojs.min.js", "LICENSES.txt"):
        assert (vendor / filename).stat().st_size > 100
    assert "@videojs/html@10.9.0" in (vendor / "LICENSES.txt").read_text()
    assert "sourceMappingURL" not in (vendor / "videojs.min.js").read_text()
    assert not (vendor.parent / "plyr").exists() or not list((vendor.parent / "plyr").iterdir())
