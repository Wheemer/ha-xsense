"""Shared test helpers for the X-Sense integration."""

import pytest


@pytest.fixture(autouse=True)
def _resolve_invalid_recording_hosts(monkeypatch):
    """Treat reserved .invalid recording hosts as public during unit tests."""
    from custom_components.xsense import recordings_url

    original = recordings_url._resolve_host_addresses

    def resolve(host: str) -> list[str]:
        if host.endswith(".invalid"):
            return ["1.1.1.1"]
        return original(host)

    monkeypatch.setattr(recordings_url, "_resolve_host_addresses", resolve)


@pytest.fixture(autouse=True)
def _sign_unit_test_hls_urls(monkeypatch):
    """Give unit-test HLS playlists a stable Home Assistant signature."""
    from custom_components.xsense import http

    def sign(_hass, path, _expiration, **_kwargs):
        separator = "&" if "?" in path else "?"
        return f"{path}{separator}authSig=test"

    monkeypatch.setattr(http, "async_sign_path", sign)
