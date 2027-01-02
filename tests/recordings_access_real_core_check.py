"""Real Core auth: panel admin-only, playback needs camera read access."""

import asyncio
import socket
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

from aiohttp import ClientSession
from homeassistant import auth
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.config_entries import ConfigEntries
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_setup as setup_loader
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component

from custom_components.xsense import http


async def main():
    with tempfile.TemporaryDirectory() as directory:
        hass = HomeAssistant(directory)
        hass.config.skip_pip = True
        setup_loader(hass)
        hass.config_entries = ConfigEntries(hass, {})
        await hass.config_entries.async_initialize()
        dr.async_setup(hass)
        await dr.async_load(hass)
        hass.auth = await auth.auth_manager_from_config(hass, [{"type": "homeassistant"}], [])
        admin = await hass.auth.async_create_user("Admin")
        user = await hass.auth.async_create_user("Viewer", group_ids=[GROUP_ID_USER])
        assert admin.is_admin and not user.is_admin
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        Path(directory, "configuration.yaml").write_text("{}")
        assert await async_setup_component(hass, "http", {
            "http": {"server_host": "127.0.0.1", "server_port": port}
        })
        playback = http.XSenseRecordingsPanelPlaybackView(hass)
        clip = {"thumbnail_url": "https://media.example/thumb.jpg", "camera_entity_id": "camera.hall"}
        playback._clip = AsyncMock(return_value=clip)
        hass.http.register_view(playback)
        hass.http.register_view(http.XSenseRecordingsHlsSegmentView(hass))
        hass.http.register_view(http.XSenseRecordingsPanelDataView(hass))
        hass.http.register_view(http.XSenseRecordingsPanelThumbnailView(hass))
        hass.http.register_view(http.XSenseRecordingsCacheManagementView(hass))
        hass.data[http.DOMAIN] = {"_recording_hls_tokens": {
            "test-token": {"mode": "proxy", "expires": 10**12, "resources": {
                "segment.ts": {"kind": "media", "payload": b"recording", "content_type": "video/mp2t"}
            }}
        }}
        await hass.async_start()
        try:
            url = f"http://127.0.0.1:{port}"
            refresh = await hass.auth.async_create_refresh_token(user, client_id=url)
            headers = {"Authorization": "Bearer " + hass.auth.async_create_access_token(refresh)}
            proxy = AsyncMock(return_value=("test-token", "#EXTM3U\n/api/xsense/recordings/hls/test-token/segment.ts\n", {}))
            with patch.object(http.XSenseRecordingsPanelPlaybackView, "_clip", AsyncMock(return_value=clip)), patch.object(
                http, "_async_fetch_proxy_resource", AsyncMock(return_value=(b"thumbnail", "image/jpeg", clip["thumbnail_url"]))
            ), patch.object(http, "_recordings_runtime_available", return_value=True), patch.object(
                http, "_recording_cache_retained", return_value=False
            ), patch.object(http, "_async_create_hls_proxy_session", proxy):
                async with ClientSession() as session:
                    path = "/api/xsense/recordings/play/entry/1/2?serial=CAM"
                    async with session.get(url + path) as response:
                        assert response.status == 401
                    async with session.get(url + path, headers=headers) as response:
                        assert response.status == 200, await response.text()
                        playlist = await response.text()
                    segment = next(line for line in playlist.splitlines() if line.startswith("/api/"))
                    assert "authSig=" in segment
                    async with session.get(url + segment) as response:
                        assert response.status == 200, await response.text()
                        assert await response.read() == b"recording"
                    async with session.get(url + "/api/xsense/recordings/thumb/entry/1/2?serial=CAM", headers=headers) as response:
                        assert response.status == 200
                        assert await response.read() == b"thumbnail"
                    async with session.get(url + "/api/xsense/recordings/panel", headers=headers) as response:
                        assert response.status == 401
                    async with session.delete(url + "/api/xsense/recordings/cache/all/entry", headers=headers) as response:
                        assert response.status == 401
        finally:
            await hass.async_stop(force=True)


if __name__ == "__main__":
    asyncio.run(main())
