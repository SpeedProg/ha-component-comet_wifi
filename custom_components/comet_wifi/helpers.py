"""Shared helpers for the Eurotronic Comet Wi-Fi integration."""

from dataclasses import dataclass
from datetime import date, timedelta
import logging

from homeassistant.components import mqtt
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN, NAMESPACE_VALUE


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
    """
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
        start_hour = int(hex_str[0:2], 16)
        start_day = int(hex_str[2:4], 16)
        start_month = int(hex_str[4:6], 16)
        start_year = int(hex_str[6:8], 16) + 2000

        end_hour = int(hex_str[8:10], 16)
        end_day = int(hex_str[10:12], 16)
        end_month = int(hex_str[12:14], 16)
        end_year = int(hex_str[14:16], 16) + 2000

        temp_byte = int(hex_str[16:18], 16)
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
