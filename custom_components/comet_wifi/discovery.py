"""Discovery helpers for the Eurotronic Comet Wi-Fi integration."""

import logging

from homeassistant.core import HomeAssistant

from .codecs import parse_topic
from .const import BROADCAST_MAC, BROADCAST_MQTT_USERNAME, DOMAIN

_LOGGER = logging.getLogger(__name__)

# Cap discovery map to avoid unbounded growth from spoofed MACs.
MAX_DISCOVERED_DEVICES: int = 200


def is_broadcast(mqtt_username: str, mac: str) -> bool:
    """Return True if the topic identity is a broadcast address.

    Args:
        mqtt_username: MQTT username from the topic path.
        mac: Device MAC address from the topic path.

    Returns:
        True for broadcast/time-sync identities, False otherwise.
    """
    return mqtt_username == BROADCAST_MQTT_USERNAME or mac == BROADCAST_MAC


def register_discovered(hass: HomeAssistant, mqtt_username: str, mac: str) -> bool:
    """Register a discovered device in shared hass.data.

    Also patches a running config entry's MQTT username when a known MAC
    re-provisions with a new username, so subsequent `S/*` publishes use
    the fresh identity after reload.

    Args:
        hass: Home Assistant instance.
        mqtt_username: Discovered MQTT username.
        mac: Discovered device MAC address.

    Returns:
        True if this is a newly discovered MAC, False otherwise.
    """
    store: dict[str, str] = hass.data.setdefault(DOMAIN, {}).setdefault(
        "discovered_devices", {}
    )
    if mac in store:
        if store[mac] != mqtt_username:
            store[mac] = mqtt_username
            _patch_entry_username(hass, mac, mqtt_username)
        return False
    if len(store) >= MAX_DISCOVERED_DEVICES:
        _LOGGER.warning("Discovery map full; ignoring device with MAC %s", mac[-4:])
        return False
    store[mac] = mqtt_username
    _LOGGER.info("Discovered Eurotronic Comet WiFi with MAC ending %s", mac[-4:])
    _patch_entry_username(hass, mac, mqtt_username)
    return True


def parse_and_register(hass: HomeAssistant, topic: str) -> tuple[str, str] | None:
    """Parse an MQTT topic and register the device if valid.

    Args:
        hass: Home Assistant instance.
        topic: Full MQTT topic string.

    Returns:
        Tuple of (mqtt_username, mac) if a routable device topic,
        otherwise None.
    """
    parsed = parse_topic(topic)
    if parsed is None:
        return None
    mqtt_username, mac, _namespace, _suffix = parsed
    if is_broadcast(mqtt_username, mac):
        return None
    register_discovered(hass, mqtt_username, mac)
    return (mqtt_username, mac)


def _patch_entry_username(hass: HomeAssistant, mac: str, mqtt_username: str) -> None:
    """Patch stored entry data when a known MAC re-provisions.

    Args:
        hass: Home Assistant instance.
        mac: Stable device MAC address.
        mqtt_username: Fresh MQTT username observed on the wire.
    """
    try:
        entries = hass.config_entries.async_entries(DOMAIN)
    except AttributeError, KeyError:
        return
    for entry in entries:
        if (
            entry.data.get("mac_address") == mac
            and entry.data.get("mqtt_username") != mqtt_username
        ):
            _LOGGER.warning(
                "Device with MAC ending %s re-provisioned; updating stored "
                "MQTT username and reloading",
                mac[-4:],
            )
            try:
                hass.config_entries.async_update_entry(
                    entry,
                    data={**entry.data, "mqtt_username": mqtt_username},
                )
                hass.config_entries.async_schedule_reload(entry.entry_id)
            except (AttributeError, ValueError, TypeError) as ex:
                _LOGGER.debug("Failed to patch entry username: %s", ex)
            break


__all__ = [
    "MAX_DISCOVERED_DEVICES",
    "is_broadcast",
    "parse_and_register",
    "register_discovered",
]
