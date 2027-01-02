"""Camera event snapshots must never hand an upstream URL to FFmpeg."""

import asyncio
from types import SimpleNamespace

import pytest

from custom_components.xsense import recordings_media as media


def _hass():
    return SimpleNamespace(
        data={},
        async_add_executor_job=lambda func, *args: asyncio.to_thread(func, *args),
    )


@pytest.mark.asyncio
async def test_snapshot_rejects_private_upstream_url(monkeypatch):
    extracted = []
    monkeypatch.setattr(
        media,
        "_extract_camera_event_snapshot",
        lambda path: extracted.append(path),
    )
    image = await media.async_extract_camera_event_snapshot(
        _hass(), {"video_url": "http://192.168.1.10/event.m3u8"}
    )
    assert image is None
    assert extracted == []


@pytest.mark.asyncio
async def test_snapshot_hls_first_segment_is_localized(monkeypatch, tmp_path):
    resources = {
        "https://media.example/event.m3u8": (
            b"#EXTM3U\n"
            b"#EXT-X-STREAM-INF:BANDWIDTH=800000\nlow/index.m3u8\n"
            b"#EXT-X-STREAM-INF:BANDWIDTH=4000000\nhi/index.m3u8\n"
        ),
        "https://media.example/hi/index.m3u8": (
            b"#EXTM3U\n#EXT-X-TARGETDURATION:4\n"
            b'#EXT-X-KEY:METHOD=AES-128,URI="key.bin"\n'
            b"#EXTINF:4.0,\nsegment-0.ts\n#EXTINF:4.0,\nsegment-1.ts\n"
        ),
        "https://media.example/hi/key.bin": b"0123456789abcdef",
        "https://media.example/hi/segment-0.ts": b"first-segment",
    }
    fetched = []

    async def download(hass, url):
        fetched.append(url)
        return resources[url], url

    monkeypatch.setattr(media, "_async_download_snapshot_resource", download)
    local_input = await media._async_download_snapshot_input(
        _hass(), "https://media.example/event.m3u8", tmp_path
    )

    assert local_input == tmp_path / "snapshot.m3u8"
    playlist = local_input.read_text(encoding="utf-8")
    assert "https://" not in playlist
    assert 'URI="snapshot-key.bin"' in playlist
    assert "snapshot-segment.ts" in playlist
    assert (tmp_path / "snapshot-segment.ts").read_bytes() == b"first-segment"
    # Highest-bandwidth variant, first segment only.
    assert fetched == [
        "https://media.example/event.m3u8",
        "https://media.example/hi/index.m3u8",
        "https://media.example/hi/key.bin",
        "https://media.example/hi/segment-0.ts",
    ]


@pytest.mark.asyncio
async def test_snapshot_direct_media_is_downloaded_to_local_file(
    monkeypatch, tmp_path
):
    async def download(hass, url):
        return b"mp4-bytes", url

    monkeypatch.setattr(media, "_async_download_snapshot_resource", download)
    local_input = await media._async_download_snapshot_input(
        _hass(), "https://media.example/event.mp4?token=secret", tmp_path
    )
    assert local_input == tmp_path / "snapshot.mp4"
    assert local_input.read_bytes() == b"mp4-bytes"
