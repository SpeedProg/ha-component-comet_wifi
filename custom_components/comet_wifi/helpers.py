"""Shared helpers for the Eurotronic Comet Wi-Fi integration."""

from dataclasses import dataclass
from datetime import date, timedelta
import logging
import re

from homeassistant.components import mqtt
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo

from .codecs import parse_hex
from .const import (
    DOMAIN,
    MAX_HOLIDAY_TEMP,
    MIN_HOLIDAY_TEMP,
    NAMESPACE_SET,
    NAMESPACE_TIME,
    NAMESPACE_VALUE,
    SUFFIX_REGEX,
)


@dataclass
class HolidayData:
    """Decoded holiday configuration data."""

    start_date: date
    end_date: date
    target_temperature: float
    start_hour: int = 0
    end_hour: int = 0


def encode_holiday_payload(
    start_date: date, end_date: date, target_temperature: float
) -> str:
    """Encode holiday start date, end date, and target temperature to 9-byte hex payload.

    Safeguards against inverted date ranges by ensuring end_date >= start_date.

    Args:
        start_date: Holiday departure date.
        end_date: Holiday return date.
        target_temperature: Target temperature during holiday in Celsius.

    Returns:
        Formatted 9-byte hex string (e.g. ``'00DDMMYY00DDMMYYTT'``).

    Raises:
        ValueError: If target temperature is outside 7.5-28.5C.
    """
    if not MIN_HOLIDAY_TEMP <= target_temperature <= MAX_HOLIDAY_TEMP:
        raise ValueError(
            f"Holiday temperature {target_temperature} outside "
            f"{MIN_HOLIDAY_TEMP}-{MAX_HOLIDAY_TEMP}C"
        )
    if end_date < start_date:
        end_date = start_date + timedelta(days=1)

    start_year_short = start_date.year % 100
    end_year_short = end_date.year % 100
    temp_val = int(target_temperature * 2.0)

    return (
        f"00{start_date.day:02X}{start_date.month:02X}{start_year_short:02X}"
        f"00{end_date.day:02X}{end_date.month:02X}{end_year_short:02X}"
        f"{temp_val:02X}"
    )


def decode_holiday_payload(hex_str: str) -> HolidayData | None:
    """Decode 9-byte hex payload into HolidayData dataclass.

    Args:
        hex_str: 18-character hex string payload.

    Returns:
        HolidayData dataclass if valid, or None if cleared/invalid.
    """
    if hex_str.upper() == "FFFFFFFFFFFFFFFFFF" or len(hex_str) != 18:
        return None

    try:
        start_hour = parse_hex(hex_str[0:2])
        start_day = parse_hex(hex_str[2:4])
        start_month = parse_hex(hex_str[4:6])
        start_year = parse_hex(hex_str[6:8]) + 2000

        end_hour = parse_hex(hex_str[8:10])
        end_day = parse_hex(hex_str[10:12])
        end_month = parse_hex(hex_str[12:14])
        end_year = parse_hex(hex_str[14:16]) + 2000

        temp_byte = parse_hex(hex_str[16:18])
        temp = temp_byte / 2.0

        return HolidayData(
            start_date=date(start_year, start_month, start_day),
            end_date=date(end_year, end_month, end_day),
            target_temperature=temp,
            start_hour=start_hour,
            end_hour=end_hour,
        )
    except ValueError:
        return None


def decode_payload(raw: bytes | bytearray | str) -> str:
    """Decode an MQTT payload, stripping a single leading '#' protocol prefix.

    Args:
        raw: Raw MQTT payload, either bytes or a UTF-8 string.

    Returns:
        The hex string portion of the payload with a single leading '#' stripped.
    """
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8")
    text = raw.strip()
    return text.removeprefix("#").strip()


def redact_username(username: str) -> str:
    """Redact an MQTT username, keeping only the first two characters.

    Args:
        username: The MQTT username (part of the device credentials).

    Returns:
        Redacted username that is safe to log or export.
    """
    if len(username) <= 2:
        return "***"
    return f"{username[:2]}***"


def redact_mac(mac: str) -> str:
    """Redact a MAC address, keeping only the last four characters.

    Args:
        mac: Device MAC address.

    Returns:
        Redacted MAC that is safe to log or export.
    """
    if len(mac) <= 4:
        return "****"
    return f"********{mac[-4:]}"


def redact_topic(topic: str) -> str:
    """Redact the username and MAC segments of a device topic.

    Args:
        topic: Full MQTT topic (``'02/{username}/{mac}/{namespace}/{suffix}'``).

    Returns:
        Topic that is safe to log. Unrecognised topics are fully redacted.
    """
    parts = topic.split("/")
    if len(parts) != 5:
        return "***"
    parts[1] = redact_username(parts[1])
    parts[2] = redact_mac(parts[2])
    return "/".join(parts)


def make_topic(mqtt_username: str, mac: str, namespace: str, suffix: str) -> str:
    """Build a Comet Wi-Fi MQTT topic string.

    The MAC address is the stable device identity; the MQTT username in the
    topic path may change over time across re-provisioning.

    Args:
        mqtt_username: The MQTT username (e.g. ``'12345678'``).
        mac: The device MAC address (e.g. ``'001122334455'``).
        namespace: Topic namespace (one of ``'S'``, ``'V'``, ``'T'``).
        suffix: The topic register suffix (e.g. ``'A0'``, ``'XX'``).

    Returns:
        Full topic string: ``'02/{mqtt_username}/{mac}/{namespace}/{suffix}'``.

    Raises:
        ValueError: If any component is empty, contains MQTT wildcards, or
            has an invalid namespace/suffix format.
    """
    if not mqtt_username or any(c in mqtt_username for c in ("/", "+", "#")):
        raise ValueError(f"Invalid mqtt_username: {mqtt_username!r}")
    if not mac or any(c in mac for c in ("/", "+", "#")):
        raise ValueError(f"Invalid mac: {mac!r}")
    if namespace not in (NAMESPACE_SET, NAMESPACE_VALUE, NAMESPACE_TIME):
        raise ValueError(f"Invalid namespace: {namespace!r}")
    if suffix != "XX" and re.fullmatch(SUFFIX_REGEX, suffix) is None:
        raise ValueError(f"Invalid suffix: {suffix!r}")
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
    """Generate dispatcher signal for general device telemetry (pings).

    Args:
        mac: Clean 12-char device MAC address.

    Returns:
        Formatted signal string for device-level telemetry.
    """
    return f"comet_wifi_telemetry_{mac}"


def get_device_info(mac: str, name: str) -> DeviceInfo:
    """Return standardized DeviceInfo for Eurotronic Comet Wi-Fi.

    Args:
        mac: Clean 12-char device MAC address.
        name: Human-readable device name.

    Returns:
        DeviceInfo for the Comet Wi-Fi device.
    """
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

    Args:
        hass: Home Assistant instance.
        topic: Full MQTT topic to publish to.
        payload: Payload string to publish.
        qos: MQTT QoS level (must be 0, 1, or 2).
        logger: Logger used for error reporting.
        description: Optional short description for log messages.
        retain: Whether to set the MQTT retain flag.

    Returns:
        True if publish succeeded, False otherwise.

    Raises:
        ValueError: If qos is not 0, 1, or 2.
    """
    if qos not in (0, 1, 2):
        raise ValueError(f"Invalid QoS {qos}; must be 0, 1, or 2")
    try:
        await mqtt.async_publish(hass, topic, payload, qos=qos, retain=retain)  # noqa: TID251
    except Exception as ex:  # noqa: BLE001
        logger.error(
            "MQTT publish failed%s on %s: %s",
            f" ({description})" if description else "",
            redact_topic(topic),
            # The exception text contains the unredacted topic.
            type(ex).__name__,
        )
        return False
    else:
        return True
