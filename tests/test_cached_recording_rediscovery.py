"""Existing recording bytes survive replacement of the integration entry."""

from copy import deepcopy
from types import SimpleNamespace
import subprocess
import shutil

import pytest

from custom_components.xsense import recordings_media as media


@pytest.mark.asyncio
async def test_old_clip_survives_reinstall_restart_and_refresh(tmp_path, monkeypatch):
    root = tmp_path
    (root / "videos").mkdir()
    start, end = 1600000000, 1600000030
    path = root / "videos" / f"camera_A_{start}_{end}.mp4"
    payload = b"\x00\x00\x00\x10ftypmp42\x00\x00\x00\x00cached"
    path.write_bytes(payload)
    monkeypatch.setattr(media, "_recording_media_root", lambda *_: root)
    monkeypatch.setattr(media, "_recording_media_root_from_value", lambda *_: root)
    monkeypatch.setattr(media, "_local_media_url", lambda path: "/media/local/" + path.name)
    settings = SimpleNamespace(config_entries=SimpleNamespace(async_get_entry=lambda _: None))
    monkeypatch.setattr(media, "recording_config_snapshot", lambda *_: settings)
    camera = {"serial": "camera_A", "entity_id": "camera.current", "entry_id": "new"}
    monkeypatch.setattr(media, "_coordinator_cameras", lambda *_: [camera])

    async def empty_cloud(self, **kwargs):
        return {"cameras": [{**camera, "clips": []}]}

    monkeypatch.setattr(media.XSenseRecordingIndex, "_async_cloud_index", empty_cloud)

    async def worker(hass, function, *args):
        return function(*args)

    monkeypatch.setattr(media, "async_recording_job", worker)
    async def claim(*args, **kwargs):
        pass
    monkeypatch.setattr(media, "_async_claim_recording_cache", claim)
    # No old Store or config-entry ID is available, as after uninstall/reinstall.
    for refresh in (False, True):
        manager = object.__new__(media.XSenseRecordingIndex)
        manager.hass = SimpleNamespace()
        manager.entry_id = "new"
        manager.coordinator = object()
        result = await manager.async_index(force_refresh=refresh)
        clip, = result["cameras"][0]["clips"]
        assert clip["entry_id"] == "new"
        assert clip["camera_entity_id"] == "camera.current"
        assert clip["start"] == start
        assert clip["source"] == "disk_cache"
        source = object.__new__(media.XSenseRecordingsMediaSource)
        source.hass = manager.hass

        async def file_job(function, *args):
            return function(*args)

        source._async_file_job = file_job
        assert await source._async_cached_playback_url(clip) == media._local_media_url(path)
        async def load_index():
            return result
        source._async_load_index = load_index
        monkeypatch.setattr(media, "has_any_camera_entities", lambda _: True)
        monkeypatch.setattr(media, "_recording_media_sync_enabled", lambda *_: False)
        monkeypatch.setattr(media, "_recording_cache_retained", lambda *_: True)
        playable = await source.async_resolve_media(SimpleNamespace(identifier=(
            f"?entry_id=new&serial=camera_A&start={start}"
        )))
        assert playable.url == media._local_media_url(path)
        assert playable.mime_type == "video/mp4"
        assert path.read_bytes() == payload
        # Repeated refresh does not duplicate the local recording.
        again = media._merge_disk_recordings(settings, "new", deepcopy(result), [camera])
        assert len(again["cameras"][0]["clips"]) == 1


def test_disk_scan_rejects_unknown_incomplete_and_linked_clips(tmp_path, monkeypatch):
    (tmp_path / "videos").mkdir()
    monkeypatch.setattr(media, "_recording_media_root", lambda *_: tmp_path)
    monkeypatch.setattr(media, "_recording_media_root_from_value", lambda *_: tmp_path)
    payload = b"\x00\x00\x00\x10ftypmp42\x00\x00\x00\x00cached"
    (tmp_path / "videos" / "unknown_1600000000_1600000030.mp4").write_bytes(payload)
    (tmp_path / "videos" / "known_1600000000_1600000030.mp4").write_bytes(b"incomplete")
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(payload)
    (tmp_path / "videos" / "known_1600000100_1600000130.mp4").symlink_to(outside)
    camera = {"serial": "known", "entry_id": "new"}
    result = media._merge_disk_recordings(None, "new", {"cameras": []}, [camera])
    assert result["cameras"] == []


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg is required to generate real HLS")
@pytest.mark.asyncio
async def test_real_hls_recording_is_rediscovered_without_cloud(tmp_path, monkeypatch):
    root = tmp_path
    cache = root / "hls" / "camera_1600000000_1600000030"
    cache.mkdir(parents=True)
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
        "-i", "color=c=black:s=64x64:r=10", "-t", "1", "-c:v", "libx264",
        "-f", "hls", "-hls_time", "1", str(cache / "index.m3u8"),
    ], check=True, timeout=30)
    media._write_hls_cache_version(cache)
    before = {path.name: path.read_bytes() for path in cache.iterdir()}
    monkeypatch.setattr(media, "_recording_media_root", lambda *_: root)
    monkeypatch.setattr(media, "_recording_media_root_from_value", lambda *_: root)
    monkeypatch.setattr(media, "_local_media_url", lambda path: "/media/local/" + path.name)
    settings = SimpleNamespace(config_entries=SimpleNamespace(async_get_entry=lambda _: None))
    camera = {"serial": "camera", "entry_id": "replacement", "entity_id": "camera.new"}
    for _ in range(3):
        result = media._merge_disk_recordings(settings, "replacement", {"cameras": []}, [camera])
        clip, = result["cameras"][0]["clips"]
        assert media._disk_cached_playback_url(clip).endswith("index.m3u8")
        assert {path.name: path.read_bytes() for path in cache.iterdir()} == before
    (root / "videos").mkdir()
    media._clip_cache_path(clip).write_bytes(b"\x00\x00\x00\x10ftypmp42\x00\x00\x00\x00cached")
    source = object.__new__(media.XSenseRecordingsMediaSource)
    source.hass = SimpleNamespace()
    async def file_job(function, *args):
        return function(*args)
    async def ready(_clip):
        return media._hls_cache_present(_clip)
    async def claim(*args, **kwargs):
        pass
    source._async_file_job = file_job
    source._async_hls_ready = ready
    monkeypatch.setattr(media, "_async_claim_recording_cache", claim)
    # Prefer HLS consistently when an older MP4 copy also exists.
    assert (await source._async_cached_playback_url(clip)).endswith("index.m3u8")


def test_rediscovery_respects_ownership_and_manual_deletion(tmp_path, monkeypatch):
    from custom_components.xsense.cache_ownership import save_ledger
    root = tmp_path
    (root / "videos").mkdir()
    key = "camera_1600000000_1600000030"
    path = root / "videos" / (key + ".mp4")
    path.write_bytes(b"\x00\x00\x00\x10ftypmp42\x00\x00\x00\x00cached")
    monkeypatch.setattr(media, "_recording_media_root", lambda *_: root)
    monkeypatch.setattr(media, "_recording_media_root_from_value", lambda *_: root)
    monkeypatch.setattr(media, "_local_media_url", lambda path: "/media/local/" + path.name)
    settings = SimpleNamespace(config_entries=SimpleNamespace(async_get_entry=lambda _: None))
    cameras = [{"serial": "camera", "entry_id": "new"}]
    save_ledger(root, {"version": 1, "clips": {key: {"serial": "other", "owners": {}}}})
    assert not media._merge_disk_recordings(settings, "new", {"cameras": []}, cameras)["cameras"]
    save_ledger(root, {"version": 1, "clips": {}})
    media._mark_cache_suppressed(root, key)
    assert not media._merge_disk_recordings(settings, "new", {"cameras": []}, cameras)["cameras"]
    assert path.exists()
