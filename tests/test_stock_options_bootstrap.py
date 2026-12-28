"""Supported pinned frontend bundles must initialize or fail before navigation."""

import runpy
from pathlib import Path

import pytest

instrument = runpy.run_path(str(Path(__file__).parents[1] / "scripts/stock_options_harness.py"))["instrument_frontend_app"]


@pytest.mark.parametrize("entry,module,chunks", [("89018", 99415, [94582, 65350]), ("24860", 19361, [70763, 16749])])
def test_supported_frontend_bootstrap(entry, module, chunks):
    bootstrap = f"var n=r({entry});n=await n;"
    result = instrument("prefix;" + bootstrap + "suffix;")
    assert f"chunks:{chunks},module:{module}" in result
    assert result.count("window.testFrontendRequire=r;") == 1
    assert result.endswith(bootstrap + "suffix;")


@pytest.mark.parametrize("source", ["var n=r(99999);n=await n;", "changed bootstrap"])
def test_unknown_frontend_fails_before_a_browser_can_hang(source):
    with pytest.raises(ValueError, match="Unsupported frontend"):
        instrument(source)
