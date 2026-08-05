"""The Eurotronic Comet Wi-Fi integration."""

import asyncio
from datetime import datetime, timedelta
import logging
from pathlib import Path  # stdlib — must precede third-party imports (PEP 8 / isort)
from typing import Any

from homeassistant.components import mqtt
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.mqtt import ReceiveMessage
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.helpers.event import async_track_utc_time_change
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import (
    BROADCAST_MAC,
    BROADCAST_MQTT_USERNAME,
    BROADCAST_TIME_MACS,
    BROADCAST_TIME_TOPIC_TEMPLATE,
    DAYS_OF_WEEK,
    DEFAULT_MAC_OFFSETS,
    DISCOVERY_TOPIC_WILDCARD,
    DOMAIN,
    MAX_SCHEDULE_SETPOINTS_PER_DAY,
    NAMESPACE_SET,
    PAYLOAD_CLEAR_HOLIDAY,
    SCHEDULE_TOPICS,
    SLOT_DURATION_MINUTES,
    SLOTS_PER_DAY,
    SUB_SLOT_MINUTES,
    SUB_SLOT_SHIFT,
    SYNC_ALL,
    TOPIC_COMM_TEST,
    TOPIC_FIRMWARE_VERSION,
    TOPIC_HOLIDAY_CONFIG,
    TOPIC_SYNC,
)
from .helpers import (
    async_dispatcher_device_signal,
    async_dispatcher_signal,
    async_publish_safe,
    decode_payload,
    make_topic,
)

_LOGGER = logging.getLogger(__name__)

# Guard set for COMM-TEST reflection: tracks (mqtt_username, mac) pairs currently
# being reflected to prevent echo loops when our own reflection arrives.
_COMM_TEST_IN_PROGRESS: set[tuple[str, str]] = set()

# Delay before SYNC_ALL after a COMM-TEST boot message.
# The device needs time to finish initialising after boot before it can
# respond to register queries. Without this pause the returned telemetry
# may be stale or incomplete.
_COMM_TEST_REFRESH_DELAY_SECONDS: int = 5


async def _do_comm_test_reflect(
    hass: HomeAssistant, mqtt_username: str, mac: str, key: tuple[str, str]
) -> None:
    reflect_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_COMM_TEST)
    _LOGGER.debug(
        "Reflecting COMM-TEST for %s/%s on %s", mqtt_username, mac, reflect_topic
    )
    try:
        await async_publish_safe(
            hass,
            reflect_topic,
            "#COMM-TEST",
            qos=2,
            logger=_LOGGER,
            description="COMM-TEST reflect",
        )
        _LOGGER.debug("COMM-TEST reflection succeeded for %s/%s", mqtt_username, mac)
    finally:
        _COMM_TEST_IN_PROGRESS.discard(key)


async def _do_comm_test_refresh(
    hass: HomeAssistant, mqtt_username: str, mac: str
) -> None:
    await asyncio.sleep(_COMM_TEST_REFRESH_DELAY_SECONDS)
    _LOGGER.debug(
        "Sending SYNC_ALL refresh for %s/%s after COMM-TEST", mqtt_username, mac
    )
    sync_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_SYNC)
    await async_publish_safe(
        hass,
        sync_topic,
        f"#{SYNC_ALL:08X}",
        qos=1,
        logger=_LOGGER,
        description="COMM-TEST refresh",
    )


PLATFORMS = [
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.BINARY_SENSOR,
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
        vol.Optional("day"): vol.In(DAYS_OF_WEEK),  # DRY: reuse const list
        vol.Optional("days"): vol.All(cv.ensure_list, [vol.In(DAYS_OF_WEEK)]),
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

# Key used to persist the per-MAC UTC offsets in hass.data[DOMAIN].
# Time sync is a global broadcast; offsets are shared across all entries.
_HASS_KEY_MAC_OFFSETS = "mac_offsets"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Eurotronic Comet Wi-Fi component."""
    hass.data.setdefault(DOMAIN, {})

    # If re-setting up, unsubscribe the old COMM-TEST subscription first
    old_unsub = hass.data[DOMAIN].pop("_comm_test_remove_sub", None)
    if old_unsub:
        old_unsub()

    _COMM_TEST_IN_PROGRESS.clear()

    hass.data[DOMAIN]["discovered_devices"] = {}

    # Wildcard listener to auto-detect devices
    # Listen on discovery wildcard to parse MQTT Username and MAC address
    @callback
    def async_handle_discovery_message(msg: ReceiveMessage) -> None:
        """Handle wildcard discovery message."""
        _LOGGER.debug("DEVICE MSG: topic=%s, payload=%s", msg.topic, msg.payload)
        topic_parts = msg.topic.split("/")
        if len(topic_parts) >= 5 and topic_parts[0] == "02":
            mqtt_username = topic_parts[1]
            mac = topic_parts[2]
            # Ignore FFFFFFFF or broadcast MACs
            if mqtt_username != BROADCAST_MQTT_USERNAME and mac != BROADCAST_MAC:
                discovered = hass.data[DOMAIN]["discovered_devices"]
                if mac not in discovered:
                    discovered[mac] = mqtt_username
                    _LOGGER.info(
                        "Discovered Eurotronic Comet WiFi: MQTT Username %s, MAC %s",
                        mqtt_username,
                        mac,
                    )

    # Subscribe to discovery wildcard
    await mqtt.async_subscribe(
        hass, DISCOVERY_TOPIC_WILDCARD, async_handle_discovery_message
    )

    # Periodic Time Sync Broadcast task
    async def async_send_time_sync(now: datetime | None = None) -> None:
        # Read per-MAC offsets from shared hass.data.
        # Time sync is a global broadcast; each Sub-ID topic gets its own timestamp.
        mac_offsets = hass.data.get(DOMAIN, {}).get(
            _HASS_KEY_MAC_OFFSETS, DEFAULT_MAC_OFFSETS
        )
        _LOGGER.debug("Broadcasting time sync with per-MAC offsets: %s", mac_offsets)
        for mac in BROADCAST_TIME_MACS:
            offset = mac_offsets.get(mac, 0.0)
            current_time = dt_util.utcnow() + timedelta(hours=offset)
            payload = f"#{current_time.strftime('%y.%m.%d-%H:%M')}"
            topic = BROADCAST_TIME_TOPIC_TEMPLATE.format(mac=mac)
            await async_publish_safe(
                hass,
                topic,
                payload,
                qos=1,
                logger=_LOGGER,
                description=f"time sync broadcast to {mac}",
                retain=False,
            )

    # Expose for testability — tests can invoke this directly instead of
    # relying on async_track_utc_time_change scheduling internals.
    hass.data[DOMAIN]["_time_sync_cb"] = async_send_time_sync

    # Schedule periodic time sync at the start of each minute
    async_track_utc_time_change(hass, async_send_time_sync, second=0)

    # Global COMM-TEST reflector — lives at component level so devices that
    # boot before they are configured still receive their echo.
    # Matches official cloud server behavior: reflects #COMM-TEST back
    # to the device at QoS 2. The _COMM_TEST_IN_PROGRESS guard prevents
    # echo loops when our own reflection arrives.
    @callback
    def async_comm_test_reflect(msg: ReceiveMessage) -> None:
        _LOGGER.debug("COMM-TEST RAW: topic=%s, payload=%s", msg.topic, msg.payload)
        topic_parts = msg.topic.split("/")
        if len(topic_parts) >= 5 and topic_parts[0] == "02":
            mqtt_username = topic_parts[1]
            mac = topic_parts[2]
            key = (mqtt_username, mac)
            payload = decode_payload(msg.payload)
            guard_active = key in _COMM_TEST_IN_PROGRESS
            _LOGGER.debug(
                "COMM-TEST handler: topic=%s, payload='%s', device=%s/%s, guard_active=%s",
                msg.topic,
                payload,
                mqtt_username,
                mac,
                guard_active,
            )
            if payload == "COMM-TEST" and not guard_active:
                _LOGGER.debug(
                    "COMM-TEST handler: spawning reflection for %s/%s",
                    mqtt_username,
                    mac,
                )
                _COMM_TEST_IN_PROGRESS.add(key)
                hass.async_create_background_task(
                    _do_comm_test_reflect(hass, mqtt_username, mac, key),
                    name=f"{DOMAIN}_comm_test_reflect_{mqtt_username}_{mac}",
                )
                hass.async_create_background_task(
                    _do_comm_test_refresh(hass, mqtt_username, mac),
                    name=f"{DOMAIN}_comm_test_refresh_{mqtt_username}_{mac}",
                )

    remove_sub = await mqtt.async_subscribe(
        hass, f"02/+/+/{NAMESPACE_SET}/{TOPIC_COMM_TEST}", async_comm_test_reflect
    )
    hass.data[DOMAIN]["_comm_test_remove_sub"] = remove_sub
    _LOGGER.info("COMM-TEST reflector subscribed to 02/+/+/S/XX")

    _LOGGER.info("Eurotronic Comet Wi-Fi integration initialized")
    return True


@callback
def _async_get_device_info(hass: HomeAssistant, entity_id: str) -> tuple[str, str]:
    """Resolve an entity ID to its MQTT username and MAC address."""
    entity_registry = er.async_get(hass)
    entity_entry = entity_registry.async_get(entity_id)
    if not entity_entry or not entity_entry.config_entry_id:
        raise vol.Invalid(f"Entity {entity_id} not found or has no config entry")

    config_entry = hass.config_entries.async_get_entry(entity_entry.config_entry_id)
    if not config_entry or config_entry.domain != DOMAIN:
        raise vol.Invalid(f"Entity {entity_id} is not a Comet Wi-Fi entity")

    return config_entry.data["mqtt_username"], config_entry.data["mac_address"]


def _encode_day_schedule(day_name: str, setpoints: list[dict[str, Any]]) -> str:
    """Encode a single day's schedule into a hex payload string."""
    day_index = DAYS_OF_WEEK.index(day_name.lower())
    sorted_setpoints = sorted(
        setpoints, key=lambda s: s["time"].hour * 60 + s["time"].minute
    )
    hex_payload = ""
    for s in sorted_setpoints:
        t = s["time"]
        temp = s["temperature"]
        total_minutes = t.hour * 60 + t.minute
        if total_minutes % SUB_SLOT_MINUTES != 0:
            raise vol.Invalid(
                f"Schedule time {t.strftime('%H:%M')} has unsupported minute value; "
                f"must be a multiple of {SUB_SLOT_MINUTES} (i.e. :00, :10, :20, :30, :40, :50)"
            )
        time_byte = (day_index * SLOTS_PER_DAY) + (
            total_minutes // SLOT_DURATION_MINUTES
        )
        sub_slot = (total_minutes % SLOT_DURATION_MINUTES) // SUB_SLOT_MINUTES
        temp_byte = (sub_slot << SUB_SLOT_SHIFT) | int(temp * 2.0)
        hex_payload += f"{time_byte:02X}{temp_byte:02X}"
    return hex_payload


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Eurotronic Comet Wi-Fi config entry."""
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = entry.data

    # Persist per-MAC UTC offsets from this entry into shared hass.data.
    # Load each offset independently so partial configuration still works.
    offsets = {
        mac: float(entry.options[f"offset_{mac}"])
        for mac in BROADCAST_TIME_MACS
        if f"offset_{mac}" in entry.options
    }
    if offsets:
        hass.data[DOMAIN][_HASS_KEY_MAC_OFFSETS] = offsets

    # Register static paths and inject Lovelace custom cards (one-shot)
    if not hass.data.get(DOMAIN, {}).get("_cards_registered"):
        hass.data[DOMAIN]["_cards_registered"] = True
        www_path = Path(__file__).parent / "www"
        bundle_file = "comet-wifi-bundle.js"

        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    url_path=f"/{DOMAIN}/{bundle_file}",
                    path=str(www_path / bundle_file),
                    cache_headers=True,
                ),
            ]
        )

        add_extra_js_url(hass, f"/{DOMAIN}/{bundle_file}?v=1.0.0")

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    mqtt_username = entry.data["mqtt_username"]
    mac = entry.data["mac_address"]
    _LOGGER.info("Comet Wi-Fi config entry set up for %s/%s", mqtt_username, mac)

    # Ingress MQTT telemetry router for this device
    @callback
    def async_telemetry_received(msg: ReceiveMessage) -> None:
        """Process incoming MQTT telemetry and commands for this device."""
        parts = msg.topic.split("/")
        if len(parts) < 5:
            return

        namespace = parts[-2]
        suffix = parts[-1]
        payload = decode_payload(msg.payload)

        # 1. Targeted dispatch for (mac, suffix, namespace)
        async_dispatcher_send(
            hass,
            async_dispatcher_signal(mac, suffix, namespace),
            payload,
        )

        # 2. General device-level dispatch for device_tracker and diagnostics
        async_dispatcher_send(
            hass,
            async_dispatcher_device_signal(mac),
            (namespace, suffix, payload),
        )

    wildcard_topic = f"02/+/{mac}/+/#"
    unsub_telemetry = await mqtt.async_subscribe(
        hass, wildcard_topic, async_telemetry_received
    )
    entry.async_on_unload(unsub_telemetry)

    # Listen for firmware version telemetry to update Device Registry
    @callback
    def async_firmware_from_telemetry(payload: str) -> None:
        try:
            val = bytes.fromhex(payload).decode("ascii").strip()
            _LOGGER.info("Decoded firmware version for %s: %s", mqtt_username, val)
            device_registry = dr.async_get(hass)
            device = device_registry.async_get_device(identifiers={(DOMAIN, f"{mac}")})
            if device:
                device_registry.async_update_device(device.id, sw_version=val)
        except Exception as ex:  # noqa: BLE001
            _LOGGER.error(
                "Failed to decode firmware version payload %s: %s", payload, ex
            )

    entry.async_on_unload(
        async_dispatcher_connect(
            hass,
            async_dispatcher_signal(mac, TOPIC_FIRMWARE_VERSION),
            async_firmware_from_telemetry,
        )
    )


    # Register services once
    async def handle_set_schedule(call: ServiceCall) -> None:
        """Set heating schedule for one or more days."""
        entity_id = call.data["entity_id"]
        setpoints = call.data["setpoints"]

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

        mqtt_username, mac = _async_get_device_info(hass, entity_id)

        for day_name in days:
            day_name = day_name.lower()
            day_index = DAYS_OF_WEEK.index(day_name)
            hex_payload = _encode_day_schedule(day_name, setpoints)

            topic = make_topic(
                mqtt_username, mac, NAMESPACE_SET, SCHEDULE_TOPICS[day_index]
            )
            full_payload = f"#{hex_payload}"
            _LOGGER.info("Publishing schedule to %s: %s", topic, full_payload)
            await async_publish_safe(
                hass,
                topic,
                full_payload,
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

    async def handle_force_refresh(call: ServiceCall) -> None:
        """Force a refresh of settings from the thermostat."""
        entity_id = call.data["entity_id"]

        mqtt_username, mac = _async_get_device_info(hass, entity_id)

        sync_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_SYNC)
        _LOGGER.info("Forcing refresh on device %s", mqtt_username)
        await async_publish_safe(
            hass,
            sync_topic,
            f"#{SYNC_ALL:08X}",
            qos=1,
            logger=_LOGGER,
            description="force_refresh",
        )

    async def handle_send_raw(call: ServiceCall) -> None:
        """Send a raw command to a custom topic suffix."""
        entity_id = call.data["entity_id"]
        suffix = call.data["suffix"].strip().lstrip("/")
        payload = call.data["payload"].strip()

        mqtt_username, mac = _async_get_device_info(hass, entity_id)

        topic = make_topic(mqtt_username, mac, NAMESPACE_SET, suffix)
        if not payload.startswith("#"):
            payload = f"#{payload}"

        _LOGGER.info("Sending raw command to %s: %s", topic, payload)
        await async_publish_safe(
            hass, topic, payload, qos=1, logger=_LOGGER, description="send_raw_command"
        )

    async def handle_set_holiday(call: ServiceCall) -> None:
        """Set holiday mode for the device."""
        entity_id = call.data["entity_id"]
        start_date = call.data["start_date"]
        end_date = call.data["end_date"]
        temp = call.data["temperature"]

        mqtt_username, mac = _async_get_device_info(hass, entity_id)

        start_year_short = start_date.year % 100
        end_year_short = end_date.year % 100
        temp_val = int(temp * 2.0)

        hex_payload = (
            f"00{start_date.day:02X}{start_date.month:02X}{start_year_short:02X}"
            f"00{end_date.day:02X}{end_date.month:02X}{end_year_short:02X}"
            f"{temp_val:02X}"
        )
        topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_HOLIDAY_CONFIG)
        full_payload = f"#{hex_payload}"

        _LOGGER.info("Publishing holiday to %s: %s", topic, full_payload)
        await async_publish_safe(
            hass,
            topic,
            full_payload,
            qos=1,
            logger=_LOGGER,
            description="set_holiday command",
        )

        # Trigger sync request for holiday config (0x80000000)
        sync_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_SYNC)
        await async_publish_safe(
            hass,
            sync_topic,
            "#80000000",
            qos=1,
            logger=_LOGGER,
            description="set_holiday sync",
        )

    async def handle_clear_holiday(call: ServiceCall) -> None:
        """Clear holiday mode for the device."""
        entity_id = call.data["entity_id"]

        mqtt_username, mac = _async_get_device_info(hass, entity_id)

        topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_HOLIDAY_CONFIG)
        _LOGGER.info("Clearing holiday on topic %s", topic)
        await async_publish_safe(
            hass,
            topic,
            PAYLOAD_CLEAR_HOLIDAY,
            qos=1,
            logger=_LOGGER,
            description="clear_holiday command",
        )

        # Trigger sync request for holiday config (0x80000000)
        sync_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_SYNC)
        await async_publish_safe(
            hass,
            sync_topic,
            "#80000000",
            qos=1,
            logger=_LOGGER,
            description="clear_holiday sync",
        )

    # Register services in Home Assistant
    if not hass.services.has_service(DOMAIN, "set_schedule"):
        hass.services.async_register(
            DOMAIN, "set_schedule", handle_set_schedule, schema=SET_SCHEDULE_SCHEMA
        )
    if not hass.services.has_service(DOMAIN, "force_refresh"):
        hass.services.async_register(
            DOMAIN, "force_refresh", handle_force_refresh, schema=FORCE_REFRESH_SCHEMA
        )
    if not hass.services.has_service(DOMAIN, "send_raw_command"):
        hass.services.async_register(
            DOMAIN, "send_raw_command", handle_send_raw, schema=SEND_RAW_SCHEMA
        )
    if not hass.services.has_service(DOMAIN, "set_holiday"):
        hass.services.async_register(
            DOMAIN, "set_holiday", handle_set_holiday, schema=SET_HOLIDAY_SCHEMA
        )
    if not hass.services.has_service(DOMAIN, "clear_holiday"):
        hass.services.async_register(
            DOMAIN, "clear_holiday", handle_clear_holiday, schema=CLEAR_HOLIDAY_SCHEMA
        )

    # Send startup force refresh to populate status immediately
    sync_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_SYNC)
    await async_publish_safe(
        hass,
        sync_topic,
        f"#{SYNC_ALL:08X}",
        qos=1,
        logger=_LOGGER,
        description="startup SYNC_ALL",
    )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Eurotronic Comet Wi-Fi config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        _LOGGER.info(
            "Comet Wi-Fi config entry unloaded for device %s/%s",
            entry.data.get("mqtt_username"),
            entry.data.get("mac_address"),
        )
        hass.data[DOMAIN].pop(entry.entry_id)
        if not hass.config_entries.async_entries(DOMAIN):
            # Remove services when the last config entry is removed so they are not
            # left dangling with no backing device.
            for service_name in (
                "set_schedule",
                "force_refresh",
                "send_raw_command",
                "set_holiday",
                "clear_holiday",
            ):
                hass.services.async_remove(DOMAIN, service_name)
    return unload_ok
