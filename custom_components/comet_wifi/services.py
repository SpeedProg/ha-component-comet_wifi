"""Domain services for the Eurotronic Comet Wi-Fi integration."""

import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import config_validation as cv, entity_registry as er
import voluptuous as vol

from .codecs import encode_day_schedule
from .const import (
    DAYS_OF_WEEK,
    DOMAIN,
    MAX_SCHEDULE_SETPOINTS_PER_DAY,
    MAX_TEMP,
    MIN_TEMP,
    NAMESPACE_SET,
    SCHEDULE_TOPICS,
    SYNC_ALL,
    TOPIC_SUFFIX_ALLOWLIST,
    TOPIC_SYNC,
)
from .helpers import async_publish_safe, make_topic
from .holiday import async_activate_holiday, async_clear_holiday

_LOGGER = logging.getLogger(__name__)

_SUFFIX_RE = re.compile(r"^[A-Fa-f0-9]{2}$")
# Hex payload with optional leading '#', up to 64 chars (covers A3/A5/AF/schedule).
_PAYLOAD_RE = re.compile(r"^#?[0-9A-Fa-f]{0,64}$")

# Service validation schemas — registered from async_setup so automations
# validate even when no config entry is loaded.
SET_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_id,
        vol.Optional("day"): vol.In(DAYS_OF_WEEK),
        vol.Optional("days"): vol.All(cv.ensure_list, [vol.In(DAYS_OF_WEEK)]),
        vol.Required("setpoints"): vol.All(
            cv.ensure_list,
            [
                vol.Schema(
                    {
                        vol.Required("time"): cv.time,
                        vol.Required("temperature"): vol.All(
                            vol.Coerce(float), vol.Range(min=MIN_TEMP, max=MAX_TEMP)
                        ),
                    }
                )
            ],
        ),
    }
)

FORCE_REFRESH_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_id,
    }
)

SEND_RAW_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("suffix"): vol.All(str, vol.Length(min=2, max=2)),
        vol.Required("payload"): vol.All(str, vol.Length(min=1, max=65)),
    }
)

SET_HOLIDAY_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("start_date"): cv.date,
        vol.Required("end_date"): cv.date,
        vol.Required("temperature"): vol.All(
            vol.Coerce(float), vol.Range(min=7.5, max=28.5)
        ),
    }
)

CLEAR_HOLIDAY_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_id,
    }
)


@callback
def _async_get_device_info(hass: HomeAssistant, entity_id: str) -> tuple[str, str]:
    """Resolve an entity ID to its MQTT username and MAC address.

    Args:
        hass: Home Assistant instance.
        entity_id: Target entity ID.

    Returns:
        Tuple of (mqtt_username, mac_address).

    Raises:
        vol.Invalid: If the entity is unknown or not a Comet Wi-Fi entity.
    """
    registry = er.async_get(hass)
    entity_entry = registry.async_get(entity_id)
    if not entity_entry or not entity_entry.config_entry_id:
        raise vol.Invalid(f"Entity {entity_id} not found or has no config entry")

    config_entry = hass.config_entries.async_get_entry(entity_entry.config_entry_id)
    if not config_entry or config_entry.domain != DOMAIN:
        raise vol.Invalid(f"Entity {entity_id} is not a Comet Wi-Fi entity")

    return config_entry.data["mqtt_username"], config_entry.data["mac_address"]


def _resolve_device(hass: HomeAssistant, entity_id: str) -> tuple[str, str]:
    """Resolve device info via the patchable `comet_wifi` entry point.

    Tests patch `comet_wifi._async_get_device_info`; service handlers must
    honor that patch even though canonical logic lives here.

    Args:
        hass: Home Assistant instance.
        entity_id: Target entity ID.

    Returns:
        Tuple of (mqtt_username, mac_address).
    """
    try:
        from . import _async_get_device_info as patchable  # noqa: PLC0415
    except ImportError, AttributeError:
        return _async_get_device_info(hass, entity_id)
    if patchable is _async_get_device_info:
        return _async_get_device_info(hass, entity_id)
    return patchable(hass, entity_id)


def _validate_raw_suffix(suffix: str) -> str:
    """Validate and normalize a raw-command topic suffix.

    Args:
        suffix: Raw suffix from the service call.

    Returns:
        Uppercase 2-char suffix.

    Raises:
        vol.Invalid: If the suffix is not an allowlisted register.
    """
    cleaned = suffix.strip().lstrip("/").upper()
    if not _SUFFIX_RE.match(cleaned):
        raise vol.Invalid(
            f"Invalid suffix {suffix!r}: must be 2 hex chars (e.g. A0, A3, XX)."
        )
    if cleaned not in TOPIC_SUFFIX_ALLOWLIST:
        raise vol.Invalid(f"Suffix {cleaned!r} is not a writable Comet register.")
    return cleaned


def _validate_raw_payload(payload: str) -> str:
    """Validate and normalize a raw-command payload.

    Args:
        payload: Raw payload from the service call.

    Returns:
        Payload with leading '#'.

    Raises:
        vol.Invalid: If the payload contains topic wildcards or non-hex.
    """
    cleaned = payload.strip()
    if any(c in cleaned for c in ("/", "+", "*", " ", "\n", "\r", "\t")):
        raise vol.Invalid(
            f"Invalid payload {payload!r}: must be hex with optional '#'."
        )
    if not _PAYLOAD_RE.match(cleaned):
        raise vol.Invalid(f"Invalid payload {payload!r}: must be 0-64 hex chars.")
    if not cleaned.startswith("#"):
        cleaned = f"#{cleaned}"
    return cleaned


async def handle_set_schedule(hass: HomeAssistant, call: ServiceCall) -> None:
    """Set heating schedule for one or more days.

    Args:
        hass: Home Assistant instance.
        call: Service call with entity_id, day/days, setpoints.
    """
    entity_id: str = call.data["entity_id"]
    setpoints: list[dict[str, Any]] = call.data["setpoints"]

    days = call.data.get("days")
    if days is None:
        day = call.data.get("day")
        if day is None:
            raise vol.Invalid("Provide either 'day' or 'days' parameter.")
        days = [day]

    if len(setpoints) > MAX_SCHEDULE_SETPOINTS_PER_DAY:
        raise vol.Invalid(
            f"At most {MAX_SCHEDULE_SETPOINTS_PER_DAY} setpoints per day."
        )

    mqtt_username, mac = _resolve_device(hass, entity_id)

    for day_name in days:
        day_name = str(day_name).lower()
        day_index = DAYS_OF_WEEK.index(day_name)
        hex_payload = encode_day_schedule(day_name, setpoints)

        topic = make_topic(
            mqtt_username, mac, NAMESPACE_SET, SCHEDULE_TOPICS[day_index]
        )
        _LOGGER.debug("Publishing schedule for day %s", day_name)
        await async_publish_safe(
            hass,
            topic,
            f"#{hex_payload}",
            qos=1,
            logger=_LOGGER,
            description=f"set_schedule {day_name}",
        )

        sync_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_SYNC)
        schedule_mask = 0x00010000 << day_index
        await async_publish_safe(
            hass,
            sync_topic,
            f"#{schedule_mask:08X}",
            qos=1,
            logger=_LOGGER,
            description=f"set_schedule sync {day_name}",
        )


async def handle_force_refresh(hass: HomeAssistant, call: ServiceCall) -> None:
    """Force a refresh of settings from the thermostat.

    Args:
        hass: Home Assistant instance.
        call: Service call with entity_id.
    """
    entity_id: str = call.data["entity_id"]
    mqtt_username, mac = _resolve_device(hass, entity_id)

    sync_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_SYNC)
    _LOGGER.debug("Forcing refresh for device ending %s", mac[-4:])
    await async_publish_safe(
        hass,
        sync_topic,
        f"#{SYNC_ALL:08X}",
        qos=1,
        logger=_LOGGER,
        description="force_refresh",
    )


async def handle_send_raw(hass: HomeAssistant, call: ServiceCall) -> None:
    """Send a raw command to a custom topic suffix (allowlisted).

    Args:
        hass: Home Assistant instance.
        call: Service call with entity_id, suffix, payload.
    """
    entity_id: str = call.data["entity_id"]
    suffix = _validate_raw_suffix(str(call.data["suffix"]))
    payload = _validate_raw_payload(str(call.data["payload"]))

    mqtt_username, mac = _resolve_device(hass, entity_id)

    topic = make_topic(mqtt_username, mac, NAMESPACE_SET, suffix)
    _LOGGER.debug("Sending raw command to suffix %s", suffix)
    await async_publish_safe(
        hass, topic, payload, qos=1, logger=_LOGGER, description="send_raw_command"
    )


async def handle_set_holiday(hass: HomeAssistant, call: ServiceCall) -> None:
    """Set holiday mode for the device.

    Args:
        hass: Home Assistant instance.
        call: Service call with entity_id, start_date, end_date, temperature.
    """
    entity_id: str = call.data["entity_id"]
    mqtt_username, mac = _resolve_device(hass, entity_id)

    _LOGGER.debug("Publishing holiday for device ending %s", mac[-4:])
    await async_activate_holiday(
        hass,
        mqtt_username,
        mac,
        call.data["start_date"],
        call.data["end_date"],
        float(call.data["temperature"]),
    )


async def handle_clear_holiday(hass: HomeAssistant, call: ServiceCall) -> None:
    """Clear holiday mode for the device.

    Args:
        hass: Home Assistant instance.
        call: Service call with entity_id.
    """
    entity_id: str = call.data["entity_id"]
    mqtt_username, mac = _resolve_device(hass, entity_id)

    _LOGGER.debug("Clearing holiday for device ending %s", mac[-4:])
    await async_clear_holiday(hass, mqtt_username, mac)


async def async_register_services(hass: HomeAssistant) -> None:
    """Register domain services (idempotent — skips if already registered).

    Args:
        hass: Home Assistant instance.
    """

    async def _set_schedule(call: ServiceCall) -> None:
        await handle_set_schedule(hass, call)

    async def _force_refresh(call: ServiceCall) -> None:
        await handle_force_refresh(hass, call)

    async def _send_raw(call: ServiceCall) -> None:
        await handle_send_raw(hass, call)

    async def _set_holiday(call: ServiceCall) -> None:
        await handle_set_holiday(hass, call)

    async def _clear_holiday(call: ServiceCall) -> None:
        await handle_clear_holiday(hass, call)

    if hass.services.has_service(DOMAIN, "set_schedule") is not True:
        hass.services.async_register(
            DOMAIN, "set_schedule", _set_schedule, schema=SET_SCHEDULE_SCHEMA
        )
    if hass.services.has_service(DOMAIN, "force_refresh") is not True:
        hass.services.async_register(
            DOMAIN, "force_refresh", _force_refresh, schema=FORCE_REFRESH_SCHEMA
        )
    if hass.services.has_service(DOMAIN, "send_raw_command") is not True:
        hass.services.async_register(
            DOMAIN, "send_raw_command", _send_raw, schema=SEND_RAW_SCHEMA
        )
    if hass.services.has_service(DOMAIN, "set_holiday") is not True:
        hass.services.async_register(
            DOMAIN, "set_holiday", _set_holiday, schema=SET_HOLIDAY_SCHEMA
        )
    if hass.services.has_service(DOMAIN, "clear_holiday") is not True:
        hass.services.async_register(
            DOMAIN, "clear_holiday", _clear_holiday, schema=CLEAR_HOLIDAY_SCHEMA
        )


__all__ = [
    "CLEAR_HOLIDAY_SCHEMA",
    "FORCE_REFRESH_SCHEMA",
    "SEND_RAW_SCHEMA",
    "SET_HOLIDAY_SCHEMA",
    "SET_SCHEDULE_SCHEMA",
    "_async_get_device_info",
    "async_register_services",
    "handle_clear_holiday",
    "handle_force_refresh",
    "handle_send_raw",
    "handle_set_holiday",
    "handle_set_schedule",
]
