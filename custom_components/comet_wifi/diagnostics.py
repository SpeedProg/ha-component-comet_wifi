"""Diagnostics support for the Eurotronic Comet Wi-Fi integration."""

from collections.abc import Mapping
import json
import logging
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, HOLIDAY_CONFIG_KEY, WINDOW_CONFIG_KEY

_LOGGER = logging.getLogger(__name__)

_SECRET_HINTS = ("password", "passwd", "secret", "token", "api_key", "apikey")


def _redact_username(username: str) -> str:
    """Redact an MQTT username, keeping only the first two characters."""
    if len(username) <= 2:
        return "***"
    return f"{username[:2]}***"


def _redact_mac(mac: str) -> str:
    """Redact a MAC address, keeping only the last four characters."""
    if len(mac) <= 4:
        return "****"
    return f"********{mac[-4:]}"


def _scrub_mapping(data: Mapping[str, Any]) -> dict[str, Any]:
    """Copy a mapping while redacting secret-looking keys."""
    scrubbed: dict[str, Any] = {}
    for key, value in data.items():
        if any(hint in key.lower() for hint in _SECRET_HINTS):
            scrubbed[key] = "***REDACTED***"
        else:
            scrubbed[key] = value
    return scrubbed


def _public_dict(value: Any) -> dict[str, Any]:
    """Return a JSON-safe copy of a shared-state dict without private keys."""
    if not isinstance(value, dict):
        return {"value": str(value)}
    public: dict[str, Any] = {}
    for key, item in value.items():
        if str(key).startswith("_"):
            # Skip internals such as the asyncio window-config lock.
            continue
        if isinstance(item, (str, int, float, bool, list, dict)) or item is None:
            public[str(key)] = item
        else:
            public[str(key)] = str(item)
    return public


def _shared_section(hass: HomeAssistant, key: str, mac: str) -> dict[str, Any]:
    """Collect a per-device shared-state section from hass.data."""
    try:
        section = hass.data.get(DOMAIN, {}).get(key, {}).get(mac, {})
    except AttributeError:
        return {}
    return _public_dict(section)


def _integration_version() -> str:
    """Read the integration version from manifest.json."""
    try:
        manifest = json.loads(
            (Path(__file__).parent / "manifest.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError) as ex:
        _LOGGER.debug("Unable to read manifest.json for diagnostics: %s", ex)
        return "unknown"
    if isinstance(manifest, dict):
        version = manifest.get("version")
        if isinstance(version, str):
            return version
    return "unknown"


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry.

    Secrets are never included in clear text: the MQTT username is
    truncated to its first two characters and secret-looking option keys
    are redacted. The full MAC is included as the stable device identity
    alongside a redacted variant.
    """
    mac = str(entry.data.get("mac_address", "unknown"))
    username = str(entry.data.get("mqtt_username", ""))
    name = str(entry.data.get("name", ""))

    try:
        registry = er.async_get(hass)
    except (AttributeError, KeyError, TypeError):
        registry = None

    platform_counts: dict[str, int] = {}
    tracker_entity_id: str | None = None
    if registry is not None:
        try:
            for reg_entry in er.async_entries_for_config_entry(
                registry, entry.entry_id
            ):
                platform_counts[reg_entry.domain] = (
                    platform_counts.get(reg_entry.domain, 0) + 1
                )
            tracker_entity_id = registry.async_get_entity_id(
                "device_tracker", DOMAIN, f"{mac}_tracker"
            )
        except (AttributeError, LookupError, TypeError, ValueError):
            _LOGGER.debug("Entity registry unavailable; skipping platform counts.")
            platform_counts = {}
            tracker_entity_id = None
    if not isinstance(tracker_entity_id, str):
        tracker_entity_id = None

    last_seen: str | None = None
    if tracker_entity_id is not None:
        state = hass.states.get(tracker_entity_id)
        if state is not None:
            seen = state.attributes.get("last_seen")
            last_seen = seen if isinstance(seen, str) else None

    shared_offsets: dict[str, Any] = {}
    try:
        raw_offsets = hass.data.get(DOMAIN, {}).get("mac_offsets", {})
    except AttributeError:
        raw_offsets = {}
    if isinstance(raw_offsets, dict):
        shared_offsets = {str(k): v for k, v in raw_offsets.items()}

    return {
        "device": {
            "name": name,
            "mac_address": mac,
            "mac_address_redacted": _redact_mac(mac),
            "mqtt_username": _redact_username(username),
        },
        "version": _integration_version(),
        "options": _scrub_mapping(entry.options),
        "offsets": shared_offsets,
        "window_config": _shared_section(hass, WINDOW_CONFIG_KEY, mac),
        "holiday_config": _shared_section(hass, HOLIDAY_CONFIG_KEY, mac),
        "platform_counts": platform_counts,
        "tracker": {
            "entity_id": tracker_entity_id,
            "last_seen": last_seen,
        },
    }
