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
