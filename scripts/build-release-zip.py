"""Build the Marketplace release asset from tracked integration files."""

import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def build_archive(root: Path, destination: Path) -> None:
    prefix = "custom_components/xsense/"
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--", prefix], cwd=root
    ).decode().split("\0")
    files = [name for name in tracked if name]
    if prefix + "manifest.json" not in files:
        raise ValueError("Tracked integration manifest is missing")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        for name in sorted(files):
            archive.write(root / name, name.removeprefix(prefix))


if __name__ == "__main__":
    repository = Path(__file__).resolve().parents[1]
    build_archive(repository, repository / "dist/xsense.zip")
