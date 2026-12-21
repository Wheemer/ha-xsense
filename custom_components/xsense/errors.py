"""Translatable Home Assistant errors for X-Sense."""

from __future__ import annotations

import logging

from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


def xsense_error(
    translation_key: str,
    **translation_placeholders: object,
) -> HomeAssistantError:
    """Return a translatable Home Assistant error."""
    placeholders = {
        key: str(value) for key, value in translation_placeholders.items()
    } or None
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key=translation_key,
        translation_placeholders=placeholders,
    )


async def async_error_message(
    hass, translation_key: str, *, fallback: str | None = None, **placeholders: object,
) -> str:
    """Translate a protocol error whose API accepts text rather than HA exceptions."""
    from homeassistant.helpers.translation import async_get_translations

    language = getattr(getattr(hass, "config", None), "language", "en") or "en"
    try:
        resources = await async_get_translations(hass, language, "exceptions", {DOMAIN})
        message = resources[f"component.{DOMAIN}.exceptions.{translation_key}.message"]
        return message.format(**placeholders)
    except Exception:  # Translation failure must not replace the original camera error.
        _LOGGER.debug("Could not translate X-Sense protocol error %s", translation_key, exc_info=True)
        return (fallback or translation_key).format(**placeholders)
