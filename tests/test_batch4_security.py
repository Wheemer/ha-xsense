"""Batch 4 security/misc regression tests."""

import json
from types import SimpleNamespace

import pytest
from aiohttp import web

from custom_components.xsense import http as http_module
from custom_components.xsense.const import (
    DOMAIN,
    HLS_MAX_TOKENS_PER_ENTRY,
    RECORDING_PLAYBACK_SESSION_TTL_SECONDS,
)
from custom_components.xsense.diagnostics import async_get_config_entry_diagnostics


# ---------- diagnostics redaction sentinels ----------


async def test_config_entry_diagnostics_never_leak_sentinels():
    entity = SimpleNamespace(
        type="SBS50",
        entity_type="BASESTATION",
        online=True,
        data={
            "ssid": "SENTINEL-SSID-4f2a",
            "ip": "203.0.113.99",
            "ipAddress": "203.0.113.98",
            "location": "SENTINEL-LOCATION-4f2a",
            "zoneName": "SENTINEL-ZONE-4f2a",
            "cameraLiveUrl": "https://sentinel-host.invalid/sentinel-path/live.m3u8",
            "cameraAudioUrl": "https://sentinel-host.invalid/sentinel-audio",
            "safeMode": 1,
        },
    )
    coordinator = SimpleNamespace(
        data={"stations": {"s": entity}, "devices": {}},
        last_update_success=True,
        last_exception=None,
        _initialized=True,
        _camera_initialized=False,
        _last_camera_update_attempt=None,
        _camera_station_cache={},
        mqtt_servers={},
        xsense=None,
    )
    entry = SimpleNamespace(
        entry_id="entry",
        as_dict=lambda: {
            "data": {
                "email": "user@example.test",
                "password": "secret",
                "house_ids": ["SENTINEL-HOUSE-ID-4f2a"],
            },
            "options": {
                "recording_media_storage_path": "/sentinel/storage/path",
            },
        },
    )
    hass = SimpleNamespace(data={DOMAIN: {"entry": coordinator}})

    exported = await async_get_config_entry_diagnostics(hass, entry)
    serialized = json.dumps(exported)

    for sentinel in (
        "SENTINEL-SSID-4f2a",
        "203.0.113.99",
        "203.0.113.98",
        "SENTINEL-LOCATION-4f2a",
        "SENTINEL-ZONE-4f2a",
        "sentinel-host.invalid",
        "sentinel-path",
        "sentinel-audio",
        "SENTINEL-HOUSE-ID-4f2a",
        "/sentinel/storage/path",
    ):
        assert sentinel not in serialized
    station_data = exported["data"]["stations"][0]["data"]
    assert station_data["cameraLiveUrl"] == "https://…"
    assert station_data["ssid"] == "**REDACTED**"


# ---------- migration import hardening ----------


def _migration_view():
    from custom_components.xsense.migration_http import MigrationView

    hass = SimpleNamespace(data={}, config_entries=SimpleNamespace())
    return MigrationView(hass)


class _ChunkedRequest(dict):
    """A request with no Content-Length whose body streams in chunks."""

    def __init__(self, chunks):
        super().__init__(hass_user=SimpleNamespace(is_admin=True))
        self.content_length = None
        self._chunks = chunks

        async def _iterate(_size):
            for chunk in chunks:
                yield chunk

        self.content = SimpleNamespace(iter_chunked=_iterate)


async def test_migration_import_rejects_chunked_body_over_size_cap():
    view = _migration_view()
    request = _ChunkedRequest([b"x" * (8 * 1024 * 1024 + 1)])
    response = await view.post(request)
    assert response.status == 413


async def test_migration_import_rejects_invalid_json_body():
    view = _migration_view()
    request = _ChunkedRequest([b"not json"])
    response = await view.post(request)
    assert response.status == 400


@pytest.mark.parametrize(
    "source",
    [
        {"devices": {"not": "a list"}},
        {"entities": "not-a-list"},
        {"devices": [{"id": 123}]},
        {"devices": [{"id": "x" * 5000}]},
        {"entities": [{}] * 5001},
        {"automations": [{}] * 501},
        {"settings": ["not", "a", "dict"]},
        {"yaml_customizations": []},
        {"nested": {"a": {"b": {"c": {"d": {"e": {"f": {"g": {"h": {"i": {"j": {"k": {"l": {"m": {"n": {"o": {"p": {"q": {"r": {"s": {"t": {"u": {"v": {"w": {"x": {"y": {"z": 1}}}}}}}}}}}}}}}}}}}}}}}}}}},
    ],
)
async def test_migration_import_rejects_malformed_source(monkeypatch, source):
    from custom_components.xsense import migration_http as module

    view = _migration_view()
    monkeypatch.setattr(view, "_entry", lambda identifier: SimpleNamespace(entry_id="e"))

    class Request(dict):
        content_length = 100

        async def json(self):
            return {"action": "preview", "entry_id": "e", "source": source}

    response = await view.post(Request(hass_user=SimpleNamespace(is_admin=True)))
    assert response.status == 400, response.text
    assert module is not None


def test_migration_export_email_hash_risk_is_documented():
    # The unsalted email SHA-256 in exports is load-bearing for account
    # identity continuity across entry recreation (see the real-core
    # migration check), so it is kept; BACKUP.md must warn about it and
    # about automation secrets in exports.
    from pathlib import Path

    backup = (
        Path(__file__).resolve().parents[1] / "BACKUP.md"
    ).read_text(encoding="utf-8")
    assert "SHA-256" in backup
    assert "webhook" in backup
    assert "treat the file like a password" in backup


# ---------- HLS / media hardening ----------


@pytest.mark.parametrize(
    "given, expected",
    [
        ("text/html", "application/octet-stream"),
        ("text/html; charset=utf-8", "application/octet-stream"),
        ("application/javascript", "application/octet-stream"),
        ("video/mp2t", "video/mp2t"),
        ("video/mp4", "video/mp4"),
        ("audio/aac", "audio/aac"),
        ("image/jpeg", "image/jpeg"),
        ("application/vnd.apple.mpegurl", "application/vnd.apple.mpegurl"),
        ("application/x-mpegURL", "application/x-mpegurl"),
        ("", "application/octet-stream"),
    ],
)
def test_normalized_content_type_allowlist(given, expected):
    assert http_module._normalized_content_type(given, "https://up.invalid/x.bin") == expected


def test_hls_token_ttl_is_shortened():
    assert RECORDING_PLAYBACK_SESSION_TTL_SECONDS == 600
    assert http_module.HLS_SEGMENT_TOKEN_TTL == 600


def test_hls_segment_token_cap_per_entry(tmp_path):
    hass = SimpleNamespace(data={})
    for _ in range(HLS_MAX_TOKENS_PER_ENTRY):
        http_module._create_hls_segment_token(hass, tmp_path, "entry-a")
    with pytest.raises(web.HTTPTooManyRequests):
        http_module._create_hls_segment_token(hass, tmp_path, "entry-a")
    # A different entry is not blocked by entry-a's tokens.
    http_module._create_hls_segment_token(hass, tmp_path, "entry-b")


def test_hls_playlist_resource_cap():
    proxy = {"resources": {}, "resource_lookup": {}, "next_resource": 0}
    for index in range(http_module.HLS_MAX_RESOURCES_PER_PLAYLIST):
        http_module._add_hls_proxy_resource(
            proxy, f"https://up.invalid/seg{index}.ts", "media"
        )
    with pytest.raises(RuntimeError, match="too many resources"):
        http_module._add_hls_proxy_resource(proxy, "https://up.invalid/extra.ts", "media")
    # Re-adding an existing resource still works at the cap.
    assert http_module._add_hls_proxy_resource(
        proxy, "https://up.invalid/seg0.ts", "media"
    )


def test_recording_media_responses_are_no_store():
    source = http_module.__loader__.get_source(http_module.__name__)
    assert "private, max-age=3600" not in source
    assert '"Cache-Control": "no-store"' in source
    assert "nosniff" in source


# ---------- Cognito refresh SECRET_HASH + challenges ----------


def _fake_cognito_client():
    from custom_components.xsense.python_xsense import base

    client = object.__new__(base.XSenseBase)
    client.clientid = "client-id"
    client.clientsecret = b"fake-client-secret"
    client.userid = "cognito-user-id"
    client.username = "user@example.test"
    client.region = "us-east-1"
    client.refresh_token = "refresh-token"
    return client, base


def test_refresh_request_uses_hmac_secret_hash_never_raw_secret():
    client, _base = _fake_cognito_client()
    _url, data, _headers = client._refresh_request()
    secret_hash = data["AuthParameters"]["SECRET_HASH"]
    assert secret_hash == client.generate_hash("cognito-user-id" + "client-id")
    assert "fake-client-secret" not in json.dumps(data)


def test_refresh_request_without_secret_omits_secret_hash():
    client, _base = _fake_cognito_client()
    client.clientsecret = None
    _url, data, _headers = client._refresh_request()
    assert "SECRET_HASH" not in data["AuthParameters"]


def _run_login_with_challenge(monkeypatch, challenge_name, stage):
    """Drive sync_login against a fake Cognito returning an MFA challenge."""
    import boto3

    from custom_components.xsense.python_xsense import base

    client, _ = _fake_cognito_client()
    client.userpool = "pool"

    class FakeSrp:
        def __init__(self, **_kwargs):
            pass

        def get_auth_params(self):
            return {"USERNAME": "user@example.test", "SRP_A": "a"}

        def process_challenge(self, _params, _auth):
            return {"USERNAME": "cognito-user-id", "PASSWORD_CLAIM": "x"}

    class FakeCognito:
        def initiate_auth(self, **_kwargs):
            if stage == "initiate":
                return {
                    "ChallengeName": challenge_name,
                    "ChallengeParameters": {"USERNAME": "cognito-user-id"},
                }
            return {
                "ChallengeName": "PASSWORD_VERIFIER",
                "ChallengeParameters": {"USERNAME": "cognito-user-id"},
                "Session": "session",
            }

        def respond_to_auth_challenge(self, **_kwargs):
            return {"ChallengeName": challenge_name, "Session": "session"}

    monkeypatch.setattr(base, "AWSSRP", FakeSrp)
    monkeypatch.setattr(
        boto3, "Session",
        lambda: SimpleNamespace(client=lambda *a, **k: FakeCognito()),
    )
    with pytest.raises(base.UnsupportedChallenge) as excinfo:
        client.sync_login("user@example.test", "password")
    return excinfo.value


@pytest.mark.parametrize("challenge", ["SMS_MFA", "SOFTWARE_TOKEN_MFA", "NEW_PASSWORD_REQUIRED"])
@pytest.mark.parametrize("stage", ["initiate", "respond"])
def test_login_unsupported_challenge_has_distinct_reason(monkeypatch, challenge, stage):
    from custom_components.xsense.python_xsense.exceptions import AuthFailed

    error = _run_login_with_challenge(monkeypatch, challenge, stage)
    assert isinstance(error, AuthFailed)
    assert error.reason == "mfa_not_supported"
    assert error.challenge == challenge


# ---------- config flow: password format + MFA mapping ----------


async def test_config_flow_rejects_password_the_app_would_mangle():
    from custom_components.xsense.config_flow import (
        UnsupportedPasswordFormat,
        async_list_account_houses,
    )

    hass = SimpleNamespace(data={})
    with pytest.raises(UnsupportedPasswordFormat):
        await async_list_account_houses(hass, "user@example.test", "  padded  ")
    with pytest.raises(UnsupportedPasswordFormat):
        await async_list_account_houses(hass, "user@example.test", "x" * 51)
