"""The Eurotronic Comet Wi-Fi integration."""

import asyncio
from datetime import datetime
import json
import logging
from pathlib import Path
from typing import Any

from homeassistant.components import mqtt
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.mqtt import ReceiveMessage
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.helpers.event import async_track_utc_time_change
from homeassistant.helpers.typing import ConfigType

from .codecs import encode_day_schedule, parse_topic
from .comm_test import (
    COMM_TEST_REFRESH_DELAY_SECONDS as _COMM_TEST_REFRESH_DELAY_SECONDS,
    _do_comm_test_reflect,
    _do_comm_test_refresh,
    handle_comm_test_message,
    should_sync,
)
from .const import (
    BROADCAST_TIME_MACS,
    DEFAULT_MAC_OFFSETS,
    DEFAULT_WINDOW_DURATION,
    DISCOVERY_TOPIC_WILDCARD,
    DOMAIN,
    NAMESPACE_SET,
    SENSITIVITY_MIDDLE,
    SYNC_ALL,
    TOPIC_FIRMWARE_VERSION,
    TOPIC_SYNC,
    WINDOW_CONFIG_KEY,
)
from .discovery import parse_and_register
from .helpers import (
    async_dispatcher_device_signal,
    async_dispatcher_signal,
    async_publish_safe,
    decode_payload,
    make_topic,
)
from .services import (
    CLEAR_HOLIDAY_SCHEMA,
    FORCE_REFRESH_SCHEMA,
    SEND_RAW_SCHEMA,
    SET_HOLIDAY_SCHEMA,
    SET_SCHEDULE_SCHEMA,
    _async_get_device_info,
    async_register_services,
)
from .time_sync import async_send_time_sync, merge_offsets

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = [
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.DEVICE_TRACKER,
    Platform.DATE,
]

# Key used to persist the per-MAC UTC offsets in hass.data[DOMAIN].
_HASS_KEY_MAC_OFFSETS = "mac_offsets"
_HASS_KEY_TIME_SYNC_UNSUB = "_time_sync_unsub"

__all__ = [
    "CLEAR_HOLIDAY_SCHEMA",
    "FORCE_REFRESH_SCHEMA",
    "PLATFORMS",
    "SEND_RAW_SCHEMA",
    "SET_HOLIDAY_SCHEMA",
    "SET_SCHEDULE_SCHEMA",
    "_COMM_TEST_REFRESH_DELAY_SECONDS",
    "_async_get_device_info",
    "_do_comm_test_reflect",
    "_do_comm_test_refresh",
    "_encode_day_schedule",
    "async_migrate_entry",
    "async_setup",
    "async_setup_entry",
    "async_unload_entry",
]


def _encode_day_schedule(day_name: str, setpoints: list[dict[str, Any]]) -> str:
    """Encode a single day's schedule (compat wrapper around codecs).

    Args:
        day_name: Weekday name.
        setpoints: List of setpoint dicts with time and temperature.

    Returns:
        Hex payload string without leading '#'.
    """
    return encode_day_schedule(day_name, setpoints)


async def _read_manifest_version() -> str:
    """Read integration version without blocking the event loop.

    Returns:
        Version string from manifest.json, or "1.0.0" fallback.
    """
    manifest_path = Path(__file__).parent / "manifest.json"
    try:
        loop = asyncio.get_running_loop()
        text = await loop.run_in_executor(None, manifest_path.read_text, "utf-8")
    except (OSError, ValueError, RuntimeError, UnicodeDecodeError) as ex:
        _LOGGER.debug("Manifest read via executor failed, trying sync: %s", ex)
        try:
            text = manifest_path.read_text(encoding="utf-8")
        except (OSError, ValueError, UnicodeDecodeError) as ex2:
            _LOGGER.debug("Manifest read failed: %s", ex2)
            return "1.0.0"
    try:
        data = json.loads(text)
        version = data.get("version")
        return str(version) if isinstance(version, str) else "1.0.0"
    except ValueError, TypeError, AttributeError:
        return "1.0.0"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:  # noqa: ARG001
    """Set up the Eurotronic Comet Wi-Fi component."""
    hass.data.setdefault(DOMAIN, {})

    # If re-setting up, unsubscribe the old COMM-TEST subscription first.
    old_unsub = hass.data[DOMAIN].pop("_comm_test_remove_sub", None)
    if old_unsub:
        try:
            old_unsub()
        except (TypeError, ValueError) as ex:
            _LOGGER.debug("Failed to remove old COMM-TEST subscription: %s", ex)

    in_progress = hass.data[DOMAIN].setdefault("_comm_test_in_progress", set())
    if isinstance(in_progress, set):
        in_progress.clear()

    hass.data[DOMAIN]["discovered_devices"] = {}

    # Wildcard listener to auto-detect devices (redacted logging).
    @callback
    def async_handle_discovery_message(msg: ReceiveMessage) -> None:
        """Handle wildcard discovery message."""
        _LOGGER.debug("Discovery message received")
        if msg.retain:
            # May stem from a username used before re-provisioning.
            return
        parse_and_register(hass, msg.topic)

    await mqtt.async_subscribe(
        hass, DISCOVERY_TOPIC_WILDCARD, async_handle_discovery_message
    )

    # Periodic Time Sync Broadcast — registered here so the callback symbol
    # stays patchable as `comet_wifi.async_track_utc_time_change` in tests.
    async def _time_sync_cb(now: datetime | None = None) -> None:
        await async_send_time_sync(hass, now)

    hass.data[DOMAIN]["_time_sync_cb"] = _time_sync_cb

    async def _time_sync_tracker_cb(now: datetime) -> None:
        await async_send_time_sync(hass, now)

    old_time_unsub = hass.data[DOMAIN].pop(_HASS_KEY_TIME_SYNC_UNSUB, None)
    if old_time_unsub:
        try:
            old_time_unsub()
        except (TypeError, ValueError) as ex:
            _LOGGER.debug("Failed to remove old time-sync listener: %s", ex)
    try:
        hass.data[DOMAIN][_HASS_KEY_TIME_SYNC_UNSUB] = async_track_utc_time_change(
            hass, _time_sync_tracker_cb, second=0
        )
    except (TypeError, ValueError) as ex:
        _LOGGER.debug("Failed to register time-sync tracker: %s", ex)

    # Global COMM-TEST reflector — lives at component level so devices that
    # boot before they are configured still receive their echo.
    @callback
    def async_comm_test_reflect(msg: ReceiveMessage) -> None:
        _LOGGER.debug("COMM-TEST message received")
        handle_comm_test_message(hass, msg.topic, msg.payload)

    remove_sub = await mqtt.async_subscribe(
        hass, f"02/+/+/{NAMESPACE_SET}/XX", async_comm_test_reflect
    )
    hass.data[DOMAIN]["_comm_test_remove_sub"] = remove_sub
    _LOGGER.info("COMM-TEST reflector subscribed")

    # Domain services — idempotent registration for automations.
    await async_register_services(hass)

    _LOGGER.info("Eurotronic Comet Wi-Fi integration initialized")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Eurotronic Comet Wi-Fi config entry."""
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = entry.data

    # Merge per-MAC UTC offsets so multi-entry setups don't clobber each other.
    offsets = {
        mac: float(entry.options[f"offset_{mac}"])
        for mac in BROADCAST_TIME_MACS
        if f"offset_{mac}" in entry.options
    }
    if offsets:
        merge_offsets(hass, offsets)
    else:
        # Ensure defaults exist without overwriting user configuration.
        store = hass.data[DOMAIN]
        if _HASS_KEY_MAC_OFFSETS not in store:
            store[_HASS_KEY_MAC_OFFSETS] = dict(DEFAULT_MAC_OFFSETS)

    # Register static paths and inject Lovelace custom cards (one-shot).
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

        manifest_version = await _read_manifest_version()
        add_extra_js_url(hass, f"/{DOMAIN}/{bundle_file}?v={manifest_version}")

    mac = entry.data["mac_address"]

    # Seed shared window config so duration/sensitivity entities always find
    # an initialised dict, preserving any existing lock.
    window_store: dict[str, Any] = hass.data[DOMAIN].setdefault(WINDOW_CONFIG_KEY, {})
    existing = window_store.get(mac)
    if not isinstance(existing, dict):
        window_store[mac] = {
            "sensitivity_byte": SENSITIVITY_MIDDLE,
            "duration_minutes": DEFAULT_WINDOW_DURATION,
        }
    else:
        existing.setdefault("sensitivity_byte", SENSITIVITY_MIDDLE)
        existing.setdefault("duration_minutes", DEFAULT_WINDOW_DURATION)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    mqtt_username = entry.data["mqtt_username"]
    _LOGGER.debug("Comet Wi-Fi config entry set up for device ending %s", mac[-4:])

    # Ingress MQTT telemetry router for this device.
    @callback
    def async_telemetry_received(msg: ReceiveMessage) -> None:
        """Process incoming MQTT telemetry and commands for this device."""
        parsed = parse_topic(msg.topic)
        if parsed is None:
            return
        _parsed_user, _parsed_mac, namespace, suffix = parsed
        payload = decode_payload(msg.payload)

        async_dispatcher_send(
            hass,
            async_dispatcher_signal(mac, suffix, namespace),
            payload,
        )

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

    # Listen for firmware version telemetry to update Device Registry.
    @callback
    def async_firmware_from_telemetry(payload: str) -> None:
        try:
            val = bytes.fromhex(payload).decode("ascii").strip()[:64]
            _LOGGER.debug("Decoded firmware version for device ending %s", mac[-4:])
            device_registry = dr.async_get(hass)
            device = device_registry.async_get_device(identifiers={(DOMAIN, f"{mac}")})
            if device:
                device_registry.async_update_device(device.id, sw_version=val)
        except (ValueError, UnicodeDecodeError) as ex:
            _LOGGER.warning("Failed to decode firmware version payload: %s", ex)
        except Exception as ex:  # noqa: BLE001
            _LOGGER.warning("Firmware registry update failed: %s", ex)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass,
            async_dispatcher_signal(mac, TOPIC_FIRMWARE_VERSION),
            async_firmware_from_telemetry,
        )
    )

    # Startup refresh with debounce to avoid reply floods on HA restart.
    if should_sync(hass, mac):
        sync_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_SYNC)
        await async_publish_safe(
            hass,
            sync_topic,
            f"#{SYNC_ALL:08X}",
            qos=1,
            logger=_LOGGER,
            description="startup SYNC_ALL",
        )
    else:
        _LOGGER.debug("Skipping debounced startup SYNC for %s", mac[-4:])

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Eurotronic Comet Wi-Fi config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        _LOGGER.debug("Comet Wi-Fi config entry unloaded")
        hass.data[DOMAIN].pop(entry.entry_id, None)
        # Prune per-device window config when no remaining entry uses the MAC.
        mac = entry.data.get("mac_address")
        if isinstance(mac, str):
            still_used = any(
                isinstance(v, dict) and v.get("mac_address") == mac
                for k, v in hass.data.get(DOMAIN, {}).items()
                if not k.startswith("_")
                and k not in (WINDOW_CONFIG_KEY, _HASS_KEY_MAC_OFFSETS)
                and k != "discovered_devices"
            )
            if not still_used:
                window_store = hass.data.get(DOMAIN, {}).get(WINDOW_CONFIG_KEY, {})
                if isinstance(window_store, dict):
                    window_store.pop(mac, None)
            # Allow a fresh startup SYNC on reload.
            last_sync = hass.data.get(DOMAIN, {}).get("_last_sync", {})
            if isinstance(last_sync, dict):
                last_sync.pop(mac, None)
    return unload_ok


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:  # noqa: ARG001
    """Migrate an existing config entry to a newer schema version.

    Increment ConfigFlow.VERSION when the data schema changes.
    Each migration block transforms from version N → N+1.
    """
    _LOGGER.debug(
        "Migrating %s config entry from version %s.%s",
        DOMAIN,
        entry.version,
        entry.minor_version,
    )
    return True
