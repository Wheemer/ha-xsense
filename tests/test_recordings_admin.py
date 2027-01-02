"""Recordings panel APIs require a Home Assistant admin user."""

from types import SimpleNamespace

import pytest
from homeassistant.exceptions import Unauthorized

from custom_components.xsense import http
from custom_components.xsense import recordings_media
from unittest.mock import AsyncMock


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


@pytest.mark.asyncio
async def test_media_browser_can_browse_and_resolve_shared_playback(monkeypatch):
    hass = SimpleNamespace(data={}, config_entries=SimpleNamespace(async_get_entry=lambda _: None))
    source = recordings_media.XSenseRecordingsMediaSource(hass)
    clip = {"entry_id": "entry", "serial": "CAM", "start": 1, "end": 2}
    source._async_load_index = AsyncMock(return_value={"cameras": [{
        "entry_id": "entry", "serial": "CAM", "name": "Hall camera", "clips": [clip]
    }]})
    monkeypatch.setattr(recordings_media, "has_any_camera_entities", lambda _: True)
    monkeypatch.setattr(recordings_media, "_recording_cache_retained", lambda *args: False)
    monkeypatch.setattr(recordings_media, "_recording_media_sync_enabled", lambda *args: False)
    browse = await source.async_browse_media(SimpleNamespace(identifier=""))
    assert browse.children[0].title == "Hall camera"
    media = await source.async_resolve_media(SimpleNamespace(identifier=recordings_media.build_identifier({
        "entry_id": "entry", "serial": "CAM", "start": "1",
    })))
    assert media.url.startswith("/api/xsense/recordings/play/entry/1/2")



class _Permissions:
    def __init__(self, allowed):
        self.allowed = allowed
        self.calls = []

    def check_entity(self, entity_id, policy):
        self.calls.append((entity_id, policy))
        return entity_id in self.allowed


def _access_request(*, admin=False, allowed=()):
    request = _Request(admin=admin)
    request["hass_user"].permissions = _Permissions(set(allowed))
    return request


_CLIP = {"camera_entity_id": "camera.hall"}


def test_recording_access_allows_admin_without_camera_entity():
    http._require_recording_access(_access_request(admin=True), {})


def test_recording_access_allows_user_with_camera_read_access():
    request = _access_request(allowed={"camera.hall"})
    http._require_recording_access(request, _CLIP)
    assert request["hass_user"].permissions.calls == [("camera.hall", "read")]


def test_recording_access_denies_user_without_camera_access():
    with pytest.raises(Unauthorized):
        http._require_recording_access(_access_request(), _CLIP)


def test_recording_access_denies_non_admin_when_camera_entity_unknown():
    with pytest.raises(Unauthorized):
        http._require_recording_access(
            _access_request(allowed={"camera.hall"}), {}
        )


@pytest.mark.asyncio
async def test_playback_and_thumbnail_views_deny_user_without_camera_access(
    monkeypatch,
):
    hass = SimpleNamespace(data={})
    monkeypatch.setattr(http, "_recordings_runtime_available", lambda hass: True)
    monkeypatch.setattr(
        http.XSenseRecordingsPanelPlaybackView,
        "_clip",
        AsyncMock(return_value=dict(_CLIP)),
    )
    with pytest.raises(Unauthorized):
        await http.XSenseRecordingsPanelPlaybackView(hass).get(
            _access_request(), "entry", "1", "2"
        )
    with pytest.raises(Unauthorized):
        await http.XSenseRecordingsPanelThumbnailView(hass).get(
            _access_request(), "entry", "1", "2"
        )
