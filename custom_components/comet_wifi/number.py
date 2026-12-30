"""Support for Eurotronic Comet Wi-Fi Number entities."""

import asyncio
import logging

from homeassistant.components.number import NumberEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .codecs import decode_window_config, parse_hex
from .const import (
    DEFAULT_HOLIDAY_TEMP,
    DOMAIN,
    MAX_TEMP,
    MAX_TEMP_OFFSET,
    MAX_WINDOW_DURATION,
    MIN_TEMP,
    MIN_TEMP_OFFSET,
    MIN_WINDOW_DURATION,
    NAMESPACE_SET,
    NAMESPACE_VALUE,
    SENSITIVITY_MIDDLE,
    STEP_TEMP_OFFSET,
    STEP_WINDOW_DURATION,
    SYNC_OFFSET,
    SYNC_WINDOW_CONFIG,
    TOPIC_HOLIDAY_CONFIG,
    TOPIC_SYNC,
    TOPIC_TEMP_OFFSET,
    TOPIC_WINDOW_CONFIG,
    WINDOW_CONFIG_KEY,
)
from .helpers import (
    async_dispatcher_signal,
    async_publish_safe,
    decode_holiday_payload,
    get_device_info,
    make_topic,
    redact_topic,
)

_LOGGER = logging.getLogger(__name__)


def _get_window_lock(hass: HomeAssistant, mac: str) -> asyncio.Lock:
    """Return the per-device lock guarding window-config read-then-publish.

    The lock lives in the shared ``hass.data`` window-config dict so both
    CometWifiWindowDuration and CometWifiWindowSensitivity (see select.py)
    serialize their read-modify-publish sequences on the same mutex. Sync
    dispatcher callbacks stay lock-free: they run on the event loop where
    the dict update itself is atomic. This mitigates the command-path race;
    telemetry callbacks only ever overwrite whole keys.
    """
    shared = hass.data.setdefault(DOMAIN, {}).setdefault(WINDOW_CONFIG_KEY, {})
    mac_config = shared.setdefault(mac, {})
    lock = mac_config.get("_lock")
    if not isinstance(lock, asyncio.Lock):
        lock = asyncio.Lock()
        mac_config["_lock"] = lock
    return lock


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Number entities."""
    mqtt_username = config_entry.data["mqtt_username"]
    mac = config_entry.data["mac_address"]
    name = config_entry.data["name"]

    async_add_entities(
        [
            CometWifiTempOffset(hass, config_entry, mqtt_username, mac, name),
            CometWifiWindowDuration(hass, config_entry, mqtt_username, mac, name),
            CometWifiHolidayTemperature(hass, config_entry, mqtt_username, mac, name),
        ]
    )


class CometWifiTempOffset(NumberEntity):
    """Temperature Calibration Offset entity (-5.0°C to +5.0°C)."""

    _attr_has_entity_name = True
    _attr_translation_key = "temp_offset"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = MIN_TEMP_OFFSET
    _attr_native_max_value = MAX_TEMP_OFFSET
    _attr_native_step = STEP_TEMP_OFFSET
    _attr_native_unit_of_measurement = "°C"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the temp offset entity."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mac}_temp_offset"
        self._device_name = name

        self._native_value: float | None = 0.0
        self._has_seen_telemetry = False

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return get_device_info(self._mac, self._device_name)

    @property
    def available(self) -> bool:
        """Return True once first telemetry has been seen."""
        return self._has_seen_telemetry

    @property
    def native_value(self) -> float | None:
        """Return native value."""
        return self._native_value

    async def async_added_to_hass(self) -> None:
        """Listen for telemetry events for Temp Offset."""

        @callback
        def async_telemetry_received(payload: str) -> None:
            try:
                val = parse_hex(payload)
                # Two's complement conversion
                if val >= 128:
                    val -= 256
                self._native_value = val / 2.0
                self._has_seen_telemetry = True
                _LOGGER.debug("Temperature offset updated: %s", self._native_value)
                self.async_write_ha_state()
            except ValueError:
                _LOGGER.error("Invalid offset payload: %s", payload)

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_signal(self._mac, TOPIC_TEMP_OFFSET),
                async_telemetry_received,
            )
        )

    async def async_set_native_value(self, value: float) -> None:
        """Set new offset value."""
        value = round(value * 2) / 2.0  # Align to step
        # Convert to signed 8-bit hex
        val_int = int(value * 2.0)
        if val_int < 0:
            val_int += 256
        payload = f"#{val_int:02X}"

        topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_TEMP_OFFSET
        )
        _LOGGER.debug(
            "Setting temperature offset on %s: %s", redact_topic(topic), payload
        )
        await async_publish_safe(
            self.hass,
            topic,
            payload,
            qos=1,
            logger=_LOGGER,
            description="temp_offset command",
        )

        # Use SYNC_OFFSET for setting commands
        sync_topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SYNC
        )
        await async_publish_safe(
            self.hass,
            sync_topic,
            f"#{SYNC_OFFSET:08X}",
            qos=1,
            logger=_LOGGER,
            description="temp_offset sync",
        )


class CometWifiWindowDuration(NumberEntity):
    """Window Open Duration configuration (10 to 60 minutes).

    Shares window config state with CometWifiWindowSensitivity via hass.data so
    both entities always see each other's latest value when constructing the
    combined A5 payload.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "window_duration"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = MIN_WINDOW_DURATION
    _attr_native_max_value = MAX_WINDOW_DURATION
    _attr_native_step = STEP_WINDOW_DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the duration slider."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mac}_window_duration"
        self._device_name = name

        self._native_value: float | None = None
        self._has_seen_telemetry = False

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return get_device_info(self._mac, self._device_name)

    @property
    def available(self) -> bool:
        """Return True once first telemetry has been seen."""
        return self._has_seen_telemetry

    @property
    def native_value(self) -> float | None:
        """Return native value."""
        return self._native_value

    async def async_added_to_hass(self) -> None:
        """Listen for telemetry events for Window Open Config."""

        @callback
        def async_telemetry_received(payload: str) -> None:
            if len(payload) >= 4:
                try:
                    sensitivity_byte, duration_minutes = decode_window_config(payload)
                    self.hass.data[DOMAIN][WINDOW_CONFIG_KEY][self._mac].update(
                        {
                            "sensitivity_byte": sensitivity_byte,
                            "duration_minutes": duration_minutes,
                        }
                    )
                    self._native_value = float(duration_minutes)
                    self._has_seen_telemetry = True
                    _LOGGER.debug(
                        "Window duration updated: %s, sensitivity: %s",
                        self._native_value,
                        sensitivity_byte,
                    )
                    self.async_write_ha_state()
                except ValueError:
                    _LOGGER.error("Invalid window config duration payload: %s", payload)

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_signal(self._mac, TOPIC_WINDOW_CONFIG),
                async_telemetry_received,
            )
        )

    async def async_set_native_value(self, value: float) -> None:
        """Set new window open duration."""
        duration_minutes = int(value)
        if not MIN_WINDOW_DURATION <= duration_minutes <= MAX_WINDOW_DURATION:
            raise ValueError(
                f"Window duration {duration_minutes} out of range "
                f"{MIN_WINDOW_DURATION:g}..{MAX_WINDOW_DURATION:g} minutes"
            )
        async with _get_window_lock(self.hass, self._mac):
            dur_byte = f"{duration_minutes:02X}"
            shared_config = (
                self.hass.data.get(DOMAIN, {})
                .get(WINDOW_CONFIG_KEY, {})
                .get(self._mac, {})
            )
            sensitivity_byte = shared_config.get("sensitivity_byte", SENSITIVITY_MIDDLE)
            payload = f"#{sensitivity_byte}{dur_byte}"

            topic = make_topic(
                self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_WINDOW_CONFIG
            )
            _LOGGER.debug(
                "Setting window open duration on %s: %s", redact_topic(topic), payload
            )
            await async_publish_safe(
                self.hass,
                topic,
                payload,
                qos=1,
                logger=_LOGGER,
                description="window_duration command",
            )

            # Use SYNC_WINDOW_CONFIG for setting commands
            sync_topic = make_topic(
                self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SYNC
            )
            await async_publish_safe(
                self.hass,
                sync_topic,
                f"#{SYNC_WINDOW_CONFIG:08X}",
                qos=1,
                logger=_LOGGER,
                description="window_duration sync",
            )


class CometWifiHolidayTemperature(NumberEntity):
    """Number entity representing target temperature during holiday mode."""

    _attr_has_entity_name = True
    _attr_translation_key = "holiday_temperature"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = MIN_TEMP
    _attr_native_max_value = MAX_TEMP
    _attr_native_step = 0.5
    _attr_icon = "mdi:calendar-star"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize holiday temperature entity."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._device_name = name
        self._unique_id = f"{mac}_holiday_temperature"
        self._native_value: float = DEFAULT_HOLIDAY_TEMP
        self._has_seen_telemetry = False

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return get_device_info(self._mac, self._device_name)

    @property
    def available(self) -> bool:
        """Return True once first telemetry has been seen."""
        return self._has_seen_telemetry

    @property
    def native_value(self) -> float | None:
        """Return native value."""
        return self._native_value

    async def async_added_to_hass(self) -> None:
        """Listen for holiday configuration telemetry updates."""

        @callback
        def async_telemetry_received(hex_str: str) -> None:
            self._has_seen_telemetry = True
            if holiday_data := decode_holiday_payload(hex_str):
                self._native_value = holiday_data.target_temperature
            self.async_write_ha_state()

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_signal(
                    self._mac, TOPIC_HOLIDAY_CONFIG, NAMESPACE_VALUE
                ),
                async_telemetry_received,
            )
        )

    async def async_set_native_value(self, value: float) -> None:
        """Update native temperature value."""
        self._native_value = value
        self.async_write_ha_state()
