"""Recordings panel APIs require a Home Assistant admin user."""

from types import SimpleNamespace

import pytest
from homeassistant.exceptions import Unauthorized

from custom_components.xsense import http


def test_hls_segment_view_requires_home_assistant_auth():
    assert http.XSenseRecordingsHlsSegmentView.requires_auth is True


class _Request(dict):
    def __init__(self, *, admin: bool):
        super().__init__()
        self["hass_user"] = SimpleNamespace(is_admin=admin)
        self.query = {"serial": "CAMERA-SN"}


@pytest.mark.asyncio
async def test_recordings_panel_data_rejects_non_admin_user():
    hass = SimpleNamespace(
        data={
            http.DOMAIN: {
                "_recordings_http_views_registered": True,
                "entry-id": SimpleNamespace(
                    data={"stations": {"camera": SimpleNamespace(type="SSC0A")}, "devices": {}}
                ),
            }
        }
    )
    with pytest.raises(Unauthorized):
        await http.XSenseRecordingsPanelDataView(hass).get(_Request(admin=False))
