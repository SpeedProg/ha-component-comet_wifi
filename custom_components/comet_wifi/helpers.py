"""Shared helpers for the Eurotronic Comet Wi-Fi integration."""

import logging

from homeassistant.components import mqtt
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN, NAMESPACE_VALUE


def decode_payload(raw: bytes | bytearray | str) -> str:
    """Decode an MQTT payload, stripping the leading '#' protocol prefix.

    Args:
        raw: Raw MQTT payload, either bytes or a UTF-8 string.

    Returns:
        The hex string portion of the payload with '#' stripped.
    """
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8")
    return raw.lstrip("#")


def make_topic(mqtt_username: str, mac: str, namespace: str, suffix: str) -> str:
    """Build a Comet Wi-Fi MQTT topic string.

    Pass ``'+'`` as *mqtt_username* to create a subscription-level wildcard
    for any MQTT username.  The MAC address is the stable device identity;
    the MQTT username in the topic path may change over time across
    re-provisioning.

    Args:
        mqtt_username: The MQTT username (e.g. ``'12345678'``) or
            ``'+'`` for a wildcard subscription.
        mac: The device MAC address (e.g. ``'D4FDE...'``).
        namespace: Topic namespace (e.g. ``NAMESPACE_SET``, ``NAMESPACE_VALUE``).
        suffix: The topic register suffix (e.g. ``'A0'``, ``'A3'``).

    Returns:
        Full topic string: ``'02/{mqtt_username}/{mac}/{namespace}/{suffix}'``.
    """
    return f"02/{mqtt_username}/{mac}/{namespace}/{suffix}"


def async_dispatcher_signal(
    mac: str, suffix: str, namespace: str = NAMESPACE_VALUE
) -> str:
    """Generate dispatcher signal for targeted telemetry and command routing.

    Args:
        mac: Clean 12-char device MAC address.
        suffix: Topic register suffix (e.g. 'A0', 'A3', 'BD').
        namespace: Topic namespace (e.g. ``NAMESPACE_SET``, ``NAMESPACE_VALUE``).

    Returns:
        Formatted signal string: 'comet_wifi_telemetry_{mac}_{namespace}_{suffix}'.
    """
    return f"comet_wifi_telemetry_{mac}_{namespace}_{suffix}"



def async_dispatcher_device_signal(mac: str) -> str:
    """Generate dispatcher signal for general device telemetry (pings)."""
    return f"comet_wifi_telemetry_{mac}"



def get_device_info(mac: str, name: str) -> DeviceInfo:
    """Return standardized DeviceInfo for Eurotronic Comet Wi-Fi."""
    return DeviceInfo(
        identifiers={(DOMAIN, mac)},
        name=name,
        manufacturer="Eurotronic",
        model="Comet Wi-Fi",
    )


async def async_publish_safe(
    hass: HomeAssistant,
    topic: str,
    payload: str,
    qos: int,
    logger: logging.Logger,
    description: str = "",
    retain: bool = False,
) -> bool:
    """Publish an MQTT message and log errors instead of crashing.

    Catches any exception from mqtt.async_publish so callers don't
    propagate an unhandled traceback to the user.
    """
    try:
        await mqtt.async_publish(hass, topic, payload, qos=qos, retain=retain)  # noqa: TID251
    except Exception as ex:  # noqa: BLE001
        logger.error(
            "MQTT publish failed%s on %s: %s",
            f" ({description})" if description else "",
            topic,
            ex,
        )
        return False
    else:
        return True
