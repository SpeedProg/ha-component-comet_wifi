"""Centralized holiday-mode helpers for Comet Wi-Fi."""

from contextlib import suppress
from datetime import date, datetime, timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import (
    DEFAULT_HOLIDAY_DAYS,
    DEFAULT_HOLIDAY_TEMP,
    DOMAIN,
    MAX_HOLIDAY_TEMP,
    MIN_HOLIDAY_TEMP,
    NAMESPACE_SET,
    PAYLOAD_CLEAR_HOLIDAY,
    SYNC_MASK_A7,
    TOPIC_HOLIDAY_CONFIG,
    TOPIC_SYNC,
)
from .helpers import async_publish_safe, encode_holiday_payload, make_topic

_LOGGER = logging.getLogger(__name__)


def resolve_holiday_from_states(
    hass: HomeAssistant, mac: str
) -> tuple[date, date, float]:
    """Resolve holiday dates and temperature from helper entities.

    Args:
        hass: Home Assistant instance.
        mac: Clean 12-char device MAC address.

    Returns:
        Tuple of ``(start_date, end_date, temperature)`` with defaults
        of today, today+7 days, and 15.0C when helpers are missing.
    """
    now_date = dt_util.now().date()
    start_date = now_date
    end_date = now_date + timedelta(days=DEFAULT_HOLIDAY_DAYS)
    target_temp = DEFAULT_HOLIDAY_TEMP

    registry = er.async_get(hass)
    start_eid = registry.async_get_entity_id(
        "date", DOMAIN, f"{mac}_holiday_start_date"
    )
    end_eid = registry.async_get_entity_id("date", DOMAIN, f"{mac}_holiday_end_date")
    temp_eid = registry.async_get_entity_id(
        "number", DOMAIN, f"{mac}_holiday_temperature"
    )

    if (
        start_eid
        and (state := hass.states.get(start_eid))
        and isinstance(state.state, str)
        and state.state not in ("unknown", "unavailable")
    ):
        with suppress(ValueError, TypeError):
            start_date = datetime.strptime(state.state, "%Y-%m-%d").date()

    if (
        end_eid
        and (state := hass.states.get(end_eid))
        and isinstance(state.state, str)
        and state.state not in ("unknown", "unavailable")
    ):
        with suppress(ValueError, TypeError):
            end_date = datetime.strptime(state.state, "%Y-%m-%d").date()

    if (
        temp_eid
        and (state := hass.states.get(temp_eid))
        and isinstance(state.state, str)
        and state.state not in ("unknown", "unavailable")
    ):
        with suppress(ValueError, TypeError):
            target_temp = float(state.state)

    if target_temp < MIN_HOLIDAY_TEMP:
        target_temp = MIN_HOLIDAY_TEMP
    elif target_temp > MAX_HOLIDAY_TEMP:
        target_temp = MAX_HOLIDAY_TEMP

    if end_date < start_date:
        end_date = start_date + timedelta(days=DEFAULT_HOLIDAY_DAYS)

    return (start_date, end_date, target_temp)


async def async_activate_holiday(
    hass: HomeAssistant,
    mqtt_username: str,
    mac: str,
    start_date: date,
    end_date: date,
    temp: float,
) -> bool:
    """Activate holiday mode on the device.

    Args:
        hass: Home Assistant instance.
        mqtt_username: Device MQTT username.
        mac: Clean 12-char device MAC address.
        start_date: Holiday start date.
        end_date: Holiday end date.
        temp: Target temperature in Celsius (clamped to 7.5-28.5).

    Returns:
        True if both publishes succeeded, False otherwise.
    """
    clamped = min(MAX_HOLIDAY_TEMP, max(MIN_HOLIDAY_TEMP, temp))
    hex_payload = encode_holiday_payload(start_date, end_date, clamped)
    topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_HOLIDAY_CONFIG)
    ok_cmd = await async_publish_safe(
        hass,
        topic,
        f"#{hex_payload}",
        qos=1,
        logger=_LOGGER,
        description="activate_holiday command",
    )
    sync_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_SYNC)
    ok_sync = await async_publish_safe(
        hass,
        sync_topic,
        f"#{SYNC_MASK_A7:08X}",
        qos=1,
        logger=_LOGGER,
        description="activate_holiday sync",
    )
    return ok_cmd and ok_sync


async def async_clear_holiday(
    hass: HomeAssistant, mqtt_username: str, mac: str
) -> bool:
    """Clear holiday mode on the device.

    Args:
        hass: Home Assistant instance.
        mqtt_username: Device MQTT username.
        mac: Clean 12-char device MAC address.

    Returns:
        True if both publishes succeeded, False otherwise.
    """
    topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_HOLIDAY_CONFIG)
    ok_cmd = await async_publish_safe(
        hass,
        topic,
        PAYLOAD_CLEAR_HOLIDAY,
        qos=1,
        logger=_LOGGER,
        description="clear_holiday command",
    )
    sync_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_SYNC)
    ok_sync = await async_publish_safe(
        hass,
        sync_topic,
        f"#{SYNC_MASK_A7:08X}",
        qos=1,
        logger=_LOGGER,
        description="clear_holiday sync",
    )
    return ok_cmd and ok_sync


__all__ = [
    "async_activate_holiday",
    "async_clear_holiday",
    "resolve_holiday_from_states",
]
