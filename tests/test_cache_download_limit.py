"""Cache downloads reject oversized declared and chunked decoded bodies."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.xsense import http, recordings_media as media


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["hls", "playlist", "mp4", "thumbnail"])
@pytest.mark.parametrize("declared", [None, 0, 65 * 1024 * 1024])
async def test_cache_download_rejects_oversize_without_reading_the_body(monkeypatch, tmp_path, route, declared):
    cap = media.RECORDING_RESOURCE_MAX_BYTES
    assert cap == http.PROXY_RESOURCE_MAX_BYTES == 64 * 1024 * 1024
    consumed = []
    chunk = b"x" * (64 * 1024)

    async def chunks(size):
        assert size == len(chunk)
        for index in range(2048):
            consumed.append(index)
            yield chunk

    response = SimpleNamespace(content_length=declared, headers={},
                               content=SimpleNamespace(iter_chunked=chunks),
                               read=AsyncMock(side_effect=AssertionError("unbounded read")),
                               raise_for_status=lambda: None)
    closed = []

    @asynccontextmanager
    async def get(hass, session, url):
        try:
            yield response
        finally:
            closed.append(True)

    monkeypatch.setattr(media, "async_recording_get", get)
    monkeypatch.setattr(media, "async_get_clientsession", lambda hass: object())
    hass = SimpleNamespace(data={}, async_add_executor_job=AsyncMock())
    source = media.XSenseRecordingsMediaSource(hass)
    output = tmp_path / ("clip.mp4" if route == "mp4" else "thumbnail.jpg")
    with pytest.raises(RuntimeError, match="cache size limit"):
        if route == "hls":
            await source._async_download_hls_part("https://cdn.example/part.ts")
        elif route == "playlist":
            await source._async_cache_hls_playlist(
                "https://cdn.example/clip.m3u8", tmp_path / "clip.m3u8", tmp_path,
                prefix="clip", depth=0, state={},
            )
        else:
            await source._async_download_url("https://cdn.example/" + output.name, output)
    assert len(consumed) == (0 if declared and declared > cap else cap // len(chunk) + 1)
    response.read.assert_not_awaited()
    hass.async_add_executor_job.assert_not_awaited()
    assert closed == [True] and not output.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [0, 8, 9])
async def test_cache_limit_accepts_boundary_and_rejects_one_byte_over(monkeypatch, size):
    monkeypatch.setattr(media, "RECORDING_RESOURCE_MAX_BYTES", 8)

    async def chunks(_):
        yield b"a" * min(size, 8)
        if size > 8:
            yield b"b"

    response = SimpleNamespace(content_length=None, content=SimpleNamespace(iter_chunked=chunks))
    if size > 8:
        with pytest.raises(RuntimeError, match="cache size limit"):
            await media._async_read_cache_resource(response)
    else:
        assert await media._async_read_cache_resource(response) == b"a" * size


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["hls", "mp4"])
async def test_small_cache_download_preserves_bytes_and_metadata(monkeypatch, tmp_path, route):
    payload = b"verified content"

    async def chunks(_):
        yield payload[:4]
        yield payload[4:]

    response = SimpleNamespace(content_length=len(payload), headers={"content-type": "video/mp4"},
                               content=SimpleNamespace(iter_chunked=chunks), raise_for_status=lambda: None)

    @asynccontextmanager
    async def get(*_):
        yield response

    monkeypatch.setattr(media, "async_recording_get", get)
    monkeypatch.setattr(media, "async_get_clientsession", lambda hass: object())
    hass = SimpleNamespace(data={}, async_add_executor_job=AsyncMock(side_effect=lambda function, *args: function(*args)))
    source = media.XSenseRecordingsMediaSource(hass)
    if route == "hls":
        assert await source._async_download_hls_part("https://cdn.example/part.ts") == payload
    else:
        output = tmp_path / "clip.mp4"
        assert await source._async_download_url("https://cdn.example/clip.mp4", output) == {
            "content_type": "video/mp4", "bytes": len(payload),
        }
        assert output.read_bytes() == payload
