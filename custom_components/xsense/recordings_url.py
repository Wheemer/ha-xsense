"""Allow only public HTTP(S) recording URLs and revalidate redirects."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urljoin, urlparse

from homeassistant.core import HomeAssistant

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
        if not address.is_global:
            return False
    return True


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
    """GET one URL without following redirects when the session supports it."""
    try:
        return session.get(url, allow_redirects=False)
    except TypeError:
        return session.get(url)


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
