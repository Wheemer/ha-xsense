"""Allow only public HTTP(S) recording URLs and revalidate redirects."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urljoin, urlparse

from aiohttp import ClientSession, DummyCookieJar, TCPConnector
from homeassistant.const import EVENT_HOMEASSISTANT_STOP

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import SERVER_SOFTWARE
from homeassistant.util.ssl import get_default_context

from .const import DOMAIN

_SESSION_KEY = "_recording_download_session"
_SESSION_STOP_KEY = "_recording_download_session_stop"


def _public_socket(addr_info):
    """Validate the actual destination before any socket connects."""
    family, kind, proto, _, address = addr_info
    if not _addresses_are_public([str(address[0])]):
        raise OSError("X-Sense media destination is not allowed")
    return socket.socket(family=family, type=kind, proto=proto)


@callback
def async_get_recording_session(hass: HomeAssistant) -> ClientSession:
    """Return a pooled download-only session with connection-time checks."""
    data = hass.data.setdefault(DOMAIN, {})
    session = data.get(_SESSION_KEY)
    if session is None or session.closed:
        session = ClientSession(
            connector=TCPConnector(
                socket_factory=_public_socket, ssl=get_default_context(),
            ),
            cookie_jar=DummyCookieJar(),
            trust_env=False,
            headers={"User-Agent": SERVER_SOFTWARE},
        )
        data[_SESSION_KEY] = session
        if _SESSION_STOP_KEY not in data:
            data[_SESSION_STOP_KEY] = hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STOP,
                callback(lambda _: async_close_recording_session(hass)),
            )
    return session


@callback
def async_close_recording_session(hass: HomeAssistant) -> None:
    """Close the download pool when recordings unload or Home Assistant stops."""
    data = hass.data.get(DOMAIN, {})
    if unsub := data.pop(_SESSION_STOP_KEY, None):
        unsub()
    if session := data.pop(_SESSION_KEY, None):
        hass.async_create_task(session.close(), "xsense close recording downloads")

_ALLOWED_SCHEMES = {"http", "https"}
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_MAX_REDIRECTS = 5
_BLOCKED_HOSTS = {"localhost", "localhost.localdomain"}


def recording_url_syntax_allowed(url: str) -> bool:
    """Return whether a recording URL uses HTTP(S) and a public-looking host."""
    parsed = urlparse(str(url or ""))
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        return False
    if parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").strip(".").lower()
    if not host or host in _BLOCKED_HOSTS or host.endswith(".localhost"):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return True
    return bool(address.is_global)


def _resolve_host_addresses(host: str) -> list[str]:
    """Resolve one hostname to the addresses a fetch would contact."""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise RuntimeError("X-Sense media host could not be resolved") from exc
    addresses: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            addresses.append(str(sockaddr[0]))
    if not addresses:
        raise RuntimeError("X-Sense media host could not be resolved")
    return addresses


def _addresses_are_public(addresses: list[str]) -> bool:
    """Return whether every resolved address is a public unicast address."""
    for value in addresses:
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            return False
        if not address.is_global or address.is_multicast:
            return False
    return bool(addresses)


async def async_assert_recording_url_allowed(hass: HomeAssistant, url: str) -> None:
    """Reject recording URLs that are not public HTTP(S) destinations."""
    if not recording_url_syntax_allowed(url):
        raise RuntimeError("X-Sense media URL is not allowed")
    host = urlparse(url).hostname
    if host is None:
        raise RuntimeError("X-Sense media URL is not allowed")
    try:
        ipaddress.ip_address(host)
        addresses = [host]
    except ValueError:
        resolver = getattr(hass, "async_add_executor_job", None)
        if resolver is None:
            addresses = _resolve_host_addresses(host)
        else:
            addresses = await resolver(_resolve_host_addresses, host)
    if not _addresses_are_public(addresses):
        raise RuntimeError("X-Sense media URL is not allowed")


def _session_get(session: Any, url: str) -> Any:
    """GET one URL without delegating redirect handling to the session."""
    return session.get(url, allow_redirects=False)


@asynccontextmanager
async def async_recording_get(
    hass: HomeAssistant,
    session: Any,
    url: str,
) -> AsyncIterator[Any]:
    """GET one recording URL, following only redirects to public destinations."""
    current = url
    for _ in range(_MAX_REDIRECTS + 1):
        await async_assert_recording_url_allowed(hass, current)
        response_cm = _session_get(session, current)
        response = await response_cm.__aenter__()
        status = int(getattr(response, "status", 200) or 200)
        if status not in _REDIRECT_STATUSES:
            try:
                yield response
            finally:
                await response_cm.__aexit__(None, None, None)
            return
        headers = getattr(response, "headers", {}) or {}
        location = ""
        if hasattr(headers, "get"):
            location = str(headers.get("Location") or headers.get("location") or "")
        await response_cm.__aexit__(None, None, None)
        if not location:
            raise RuntimeError("X-Sense media redirect did not include a URL")
        current = urljoin(current, location)
    raise RuntimeError("X-Sense media redirected too many times")
