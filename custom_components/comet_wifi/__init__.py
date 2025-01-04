"""The Eurotronic Comet Wi-Fi integration."""

from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path  # stdlib — must precede third-party imports (PEP 8 / isort)

import voluptuous as vol
from homeassistant.components import mqtt
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.mqtt import ReceiveMessage
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .const import (
    BROADCAST_DEVICE_ID,
    BROADCAST_MAC,
    BROADCAST_TIME_TOPIC,
    DAYS_OF_WEEK,
    DEFAULT_TIME_SYNC_MODE,
    DISCOVERY_TOPIC_WILDCARD,
    DOMAIN,
    MAX_SCHEDULE_SETPOINTS_PER_DAY,
    NAMESPACE_SET,
    SCHEDULE_TOPICS,
    SLOT_DURATION_MINUTES,
    SLOTS_PER_DAY,
    SUB_SLOT_MINUTES,
    SUB_SLOT_SHIFT,
    SYNC_ALL,
    TIME_SYNC_INTERVAL,
    TIME_SYNC_UTC,
    TIME_SYNC_UTC_12,
    TOPIC_SYNC,
)
from .helpers import make_topic

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.CLIMATE,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.DEVICE_TRACKER,
]

# Service validation schemas
SET_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("day"): vol.In(DAYS_OF_WEEK),  # DRY: reuse const list
        vol.Required("setpoints"): vol.All(
            cv.ensure_list,
            [
                vol.Schema(
                    {
                        vol.Required("time"): cv.time,
                        vol.Required("temperature"): vol.Coerce(float),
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
        vol.Required("suffix"): cv.string,
        vol.Required("payload"): cv.string,
    }
)

# Key used to persist the active time-sync mode in hass.data[DOMAIN].
# Time sync is a global broadcast; the mode is shared across all entries.
_HASS_KEY_TIME_SYNC_MODE = "time_sync_mode"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Eurotronic Comet Wi-Fi component."""
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN]["discovered_devices"] = set()

    # Register static path for Lovelace custom card
    www_path = Path(__file__).parent / "www"
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                url_path="/comet_wifi",
                path=str(www_path),
                cache_headers=False,
            )
        ]
    )

    # Wildcard listener to auto-detect devices
    # Listen on discovery wildcard to parse Device ID and MAC address
    @callback
    def async_handle_discovery_message(msg: ReceiveMessage) -> None:
        """Handle wildcard discovery message."""
        topic_parts = msg.topic.split("/")
        if len(topic_parts) >= 5 and topic_parts[0] == "02":
            device_id = topic_parts[1]
            mac = topic_parts[2]
            # Ignore FFFFFFFF or broadcast MACs
            if device_id != BROADCAST_DEVICE_ID and mac != BROADCAST_MAC:
                device_info = (device_id, mac)
                if device_info not in hass.data[DOMAIN]["discovered_devices"]:
                    _LOGGER.info(
                        "Discovered Eurotronic Comet WiFi: Device ID %s, MAC %s",
                        device_id,
                        mac,
                    )
                    hass.data[DOMAIN]["discovered_devices"].add(device_info)

    # Subscribe to discovery wildcard
    await mqtt.async_subscribe(hass, DISCOVERY_TOPIC_WILDCARD, async_handle_discovery_message)

    # Periodic Time Sync Broadcast task
    async def async_send_time_sync(now=None):
        # Read from shared hass.data rather than iterating all config entries.
        # Time sync is a global broadcast; all devices receive the same timestamp.
        time_sync_mode = hass.data.get(DOMAIN, {}).get(_HASS_KEY_TIME_SYNC_MODE, DEFAULT_TIME_SYNC_MODE)

        if time_sync_mode == TIME_SYNC_UTC:
            current_time = dt_util.utcnow()
        elif time_sync_mode == TIME_SYNC_UTC_12:
            current_time = dt_util.utcnow() - timedelta(hours=12)
        else:
            current_time = dt_util.now()

        # Format: #YY.MM.DD-HH:MM
        payload = f"#{current_time.strftime('%y.%m.%d-%H:%M')}"
        _LOGGER.debug("Broadcasting time sync (%s) to Comet Wi-Fi: %s", time_sync_mode, payload)
        try:
            await mqtt.async_publish(
                hass,
                BROADCAST_TIME_TOPIC,
                payload,
                qos=2,
                retain=False,
            )
        except Exception as ex:  # pylint: disable=broad-except
            _LOGGER.warning("Failed to broadcast time sync: %s", ex)

    # Trigger initial time sync broadcast when MQTT is ready
    hass.async_create_task(async_send_time_sync())

    # Schedule periodic task
    async_track_time_interval(hass, async_send_time_sync, TIME_SYNC_INTERVAL)

    return True


@callback
def _async_get_device_info(hass: HomeAssistant, entity_id: str) -> tuple[str, str]:
    """Resolve an entity ID to its device ID and MAC address."""
    entity_registry = er.async_get(hass)
    entity_entry = entity_registry.async_get(entity_id)
    if not entity_entry or not entity_entry.config_entry_id:
        raise vol.Invalid(f"Entity {entity_id} not found or has no config entry")

    config_entry = hass.config_entries.async_get_entry(entity_entry.config_entry_id)
    if not config_entry or config_entry.domain != DOMAIN:
        raise vol.Invalid(f"Entity {entity_id} is not a Comet Wi-Fi entity")

    return config_entry.data["device_id"], config_entry.data["mac_address"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Eurotronic Comet Wi-Fi config entry."""
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = entry.data

    # Persist the time-sync mode from this entry into shared hass.data.
    # If multiple entries exist, the last one to set up wins — acceptable since
    # time sync is a global broadcast and all devices use the same clock.
    if "time_sync_mode" in entry.options:
        hass.data[DOMAIN][_HASS_KEY_TIME_SYNC_MODE] = entry.options["time_sync_mode"]

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Register services once
    async def handle_set_schedule(call: ServiceCall):
        """Set heating schedule for the device."""
        entity_id = call.data["entity_id"]
        day_name = call.data["day"].lower()
        setpoints = call.data["setpoints"]

        device_id, mac = _async_get_device_info(hass, entity_id)

        # Resolve day index
        day_index = DAYS_OF_WEEK.index(day_name)

        # Enforce limit of setpoints per day
        limit = MAX_SCHEDULE_SETPOINTS_PER_DAY
        if len(setpoints) > limit:
            raise vol.Invalid(f"{day_name.capitalize()} supports at most {limit} schedule setpoints")

        # Encode setpoints — sort ascending by time first
        sorted_setpoints = sorted(setpoints, key=lambda s: s["time"].hour * 60 + s["time"].minute)

        hex_payload = ""
        for s in sorted_setpoints:
            t = s["time"]
            temp = s["temperature"]

            total_minutes = t.hour * 60 + t.minute

            # Validate 10-minute granularity: the device only supports :00/:10/:20/:30/:40/:50
            if total_minutes % SUB_SLOT_MINUTES != 0:
                raise vol.Invalid(
                    f"Schedule time {t.strftime('%H:%M')} has unsupported minute value; "
                    f"must be a multiple of {SUB_SLOT_MINUTES} (i.e. :00, :10, :20, :30, :40, :50)"
                )

            time_byte = (day_index * SLOTS_PER_DAY) + (total_minutes // SLOT_DURATION_MINUTES)

            # Encode temperature: raw value in bits 5:0, sub-slot offset in bits 7:6.
            # The 2-bit sub-slot field captures the 10-minute remainder within each
            # 40-minute base slot, giving full 10-minute schedule resolution.
            sub_slot = (total_minutes % SLOT_DURATION_MINUTES) // SUB_SLOT_MINUTES
            temp_byte = (sub_slot << SUB_SLOT_SHIFT) | int(temp * 2.0)

            hex_payload += f"{time_byte:02X}{temp_byte:02X}"

        # Use the constant topic list
        topic = make_topic(device_id, mac, NAMESPACE_SET, SCHEDULE_TOPICS[day_index])
        full_payload = f"#{hex_payload}"

        _LOGGER.info("Publishing schedule to %s: %s", topic, full_payload)
        await mqtt.async_publish(hass, topic, full_payload, qos=1)

        # Trigger sync request for the updated schedule day
        sync_topic = make_topic(device_id, mac, NAMESPACE_SET, TOPIC_SYNC)
        schedule_mask = 0x00010000 << day_index
        await mqtt.async_publish(hass, sync_topic, f"#{schedule_mask:08X}", qos=1)

    async def handle_force_refresh(call: ServiceCall):
        """Force a refresh of settings from the thermostat."""
        entity_id = call.data["entity_id"]

        device_id, mac = _async_get_device_info(hass, entity_id)

        sync_topic = make_topic(device_id, mac, NAMESPACE_SET, TOPIC_SYNC)
        _LOGGER.info("Forcing refresh on device %s", device_id)
        await mqtt.async_publish(hass, sync_topic, f"#{SYNC_ALL:08X}", qos=1)

    async def handle_send_raw(call: ServiceCall):
        """Send a raw command to a custom topic suffix."""
        entity_id = call.data["entity_id"]
        suffix = call.data["suffix"].strip().lstrip("/")
        payload = call.data["payload"].strip()

        device_id, mac = _async_get_device_info(hass, entity_id)

        topic = make_topic(device_id, mac, NAMESPACE_SET, suffix)
        if not payload.startswith("#"):
            payload = f"#{payload}"

        _LOGGER.info("Sending raw command to %s: %s", topic, payload)
        await mqtt.async_publish(hass, topic, payload, qos=1)

    # Register services in Home Assistant
    if not hass.services.has_service(DOMAIN, "set_schedule"):
        hass.services.async_register(DOMAIN, "set_schedule", handle_set_schedule, schema=SET_SCHEDULE_SCHEMA)
    if not hass.services.has_service(DOMAIN, "force_refresh"):
        hass.services.async_register(DOMAIN, "force_refresh", handle_force_refresh, schema=FORCE_REFRESH_SCHEMA)
    if not hass.services.has_service(DOMAIN, "send_raw_command"):
        hass.services.async_register(DOMAIN, "send_raw_command", handle_send_raw, schema=SEND_RAW_SCHEMA)

    # Send startup force refresh to populate status immediately
    device_id = entry.data["device_id"]
    mac = entry.data["mac_address"]
    sync_topic = make_topic(device_id, mac, NAMESPACE_SET, TOPIC_SYNC)
    await mqtt.async_publish(hass, sync_topic, f"#{SYNC_ALL:08X}", qos=1)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Eurotronic Comet Wi-Fi config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
        # Remove services when the last config entry is removed so they are not
        # left dangling with no backing device.
        if not hass.config_entries.async_entries(DOMAIN):
            for service_name in ("set_schedule", "force_refresh", "send_raw_command"):
                hass.services.async_remove(DOMAIN, service_name)
    return unload_ok
