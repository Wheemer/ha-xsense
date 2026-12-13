"""Verify the actual Marketplace ZIP contents."""

import importlib.util
import subprocess
from pathlib import Path
from zipfile import ZipFile


def test_release_zip_contains_exact_tracked_integration(tmp_path):
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "build_release_zip", root / "scripts/build-release-zip.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    destination = tmp_path / "xsense.zip"
    module.build_archive(root, destination)
    prefix = "custom_components/xsense/"
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--", prefix], cwd=root
    ).decode().split("\0")
    expected = {name.removeprefix(prefix): root / name for name in tracked if name}
    with ZipFile(destination) as archive:
        assert set(archive.namelist()) == set(expected)
        assert archive.testzip() is None
        for name, source in expected.items():
            assert archive.read(name) == source.read_bytes()
        for stem in ("icon", "logo", "dark_icon", "dark_logo"):
            for suffix in ("", "@2x"):
                assert f"brand/{stem}{suffix}.png" in archive.namelist()
