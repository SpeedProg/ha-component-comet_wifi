"""Support for Eurotronic Comet Wi-Fi Switch entities."""

from contextlib import suppress
from datetime import UTC, datetime, timedelta
import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    BIT_LOCK,
    BIT_LOCK_PLUS,
    BIT_ROTATE,
    BIT_SCHEDULE,
    BIT_TIMECHANGE,
    DEFAULT_HOLIDAY_DAYS,
    DEFAULT_HOLIDAY_TEMP,
    DOMAIN,
    NAMESPACE_SET,
    NAMESPACE_VALUE,
    PAYLOAD_CLEAR_HOLIDAY,
    PAYLOAD_LOCK_OFF,
    PAYLOAD_LOCK_ON,
    PAYLOAD_LOCK_PLUS_OFF,
    PAYLOAD_LOCK_PLUS_ON,
    PAYLOAD_ROTATE_OFF,
    PAYLOAD_ROTATE_ON,
    PAYLOAD_SCHEDULE_OFF,
    PAYLOAD_SCHEDULE_ON,
    PAYLOAD_TIMECHANGE_OFF,
    PAYLOAD_TIMECHANGE_ON,
    SYNC_MASK_A7,
    SYNC_SETTINGS,
    TOPIC_HOLIDAY_CONFIG,
    TOPIC_SETTINGS_MASK,
    TOPIC_SYNC,
)
from .helpers import (
    async_dispatcher_signal,
    async_publish_safe,
    decode_holiday_payload,
    encode_holiday_payload,
    get_device_info,
    make_topic,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Switch entities."""
    mqtt_username = config_entry.data["mqtt_username"]
    mac = config_entry.data["mac_address"]
    name = config_entry.data["name"]

    async_add_entities(
        [
            CometWifiSwitch(
                hass,
                config_entry,
                mqtt_username,
                mac,
                name,
                "lock",
                BIT_LOCK,
                PAYLOAD_LOCK_ON,
                PAYLOAD_LOCK_OFF,
            ),
            CometWifiSwitch(
                hass,
                config_entry,
                mqtt_username,
                mac,
                name,
                "lock_plus",
                BIT_LOCK_PLUS,
                PAYLOAD_LOCK_PLUS_ON,
                PAYLOAD_LOCK_PLUS_OFF,
            ),
            CometWifiSwitch(
                hass,
                config_entry,
                mqtt_username,
                mac,
                name,
                "rotate",
                BIT_ROTATE,
                PAYLOAD_ROTATE_ON,
                PAYLOAD_ROTATE_OFF,
            ),
            CometWifiSwitch(
                hass,
                config_entry,
                mqtt_username,
                mac,
                name,
                "timechange",
                BIT_TIMECHANGE,
                PAYLOAD_TIMECHANGE_ON,
                PAYLOAD_TIMECHANGE_OFF,
            ),
            CometWifiSwitch(
                hass,
                config_entry,
                mqtt_username,
                mac,
                name,
                "schedule",
                BIT_SCHEDULE,
                PAYLOAD_SCHEDULE_ON,
                PAYLOAD_SCHEDULE_OFF,
                invert=True,
            ),
            CometWifiHolidaySwitch(
                hass,
                config_entry,
                mqtt_username,
                mac,
                name,
            ),
        ]
    )


class CometWifiSwitch(SwitchEntity):
    """Generic switch class for Comet Wi-Fi settings."""

    _attr_has_entity_name = True

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
        key: str,
        bitmask: int,
        on_payload: str,
        off_payload: str,
        invert: bool = False,
    ) -> None:
        """Initialize the switch."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mac}_{key}"
        self._device_name = name
        self._bitmask = bitmask
        self._on_payload = on_payload
        self._off_payload = off_payload
        self._invert = invert

        self._attr_translation_key = key
        self._is_on: bool | None = None

    @property
    def unique_id(self) -> str:
        """Return the unique ID of the entity."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return get_device_info(self._mac, self._device_name)

    @property
    def is_on(self) -> bool | None:
        """Return true if switch is on."""
        return self._is_on

    async def async_added_to_hass(self) -> None:
        """Listen for telemetry events for settings mask."""

        @callback
        def async_telemetry_received(payload: str) -> None:
            try:
                val = int(payload, 16)
                is_set = bool(val & self._bitmask)
                self._is_on = not is_set if self._invert else is_set
                _LOGGER.debug("%s state updated: %s", self._attr_translation_key, self._is_on)
                self.async_write_ha_state()
            except ValueError:
                _LOGGER.error("Invalid settings mask payload: %s", payload)

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_signal(self._mac, TOPIC_SETTINGS_MASK),
                async_telemetry_received,
            )
        )

    async def async_turn_on(self, **kwargs: str | float | bool) -> None:
        """Turn the switch on."""
        original = self._is_on
        self._is_on = True
        if self.hass and self.entity_id:
            self.async_write_ha_state()

        topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SETTINGS_MASK
        )
        _LOGGER.info("Turning ON %s: %s", self._attr_translation_key, self._on_payload)
        success = await async_publish_safe(
            self.hass,
            topic,
            self._on_payload,
            qos=1,
            logger=_LOGGER,
            description=f"turn_on {self._attr_translation_key}",
            retain=False,
        )
        if not success:
            self._is_on = original
            self.async_write_ha_state()
            return

        # Post-command settings sync
        sync_topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SYNC
        )
        await async_publish_safe(
            self.hass,
            sync_topic,
            f"#{SYNC_SETTINGS:08X}",
            qos=1,
            logger=_LOGGER,
            description=f"turn_on sync {self._attr_translation_key}",
            retain=False,
        )

    async def async_turn_off(self, **kwargs: str | float | bool) -> None:
        """Turn the switch off."""
        original = self._is_on
        self._is_on = False
        if self.hass and self.entity_id:
            self.async_write_ha_state()

        topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SETTINGS_MASK
        )
        _LOGGER.info("Turning OFF %s: %s", self._attr_translation_key, self._off_payload)
        success = await async_publish_safe(
            self.hass,
            topic,
            self._off_payload,
            qos=1,
            logger=_LOGGER,
            description=f"turn_off {self._attr_translation_key}",
            retain=False,
        )
        if not success:
            self._is_on = original
            self.async_write_ha_state()
            return

        # Post-command settings sync
        sync_topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SYNC
        )
        await async_publish_safe(
            self.hass,
            sync_topic,
            f"#{SYNC_SETTINGS:08X}",
            qos=1,
            logger=_LOGGER,
            description=f"turn_off sync {self._attr_translation_key}",
            retain=False,
        )


class CometWifiHolidaySwitch(SwitchEntity):
    """Switch entity for enabling and clearing holiday mode."""

    _attr_has_entity_name = True
    _attr_translation_key = "holiday"
    _attr_icon = "mdi:calendar-heart"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize holiday mode switch."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._device_name = name
        self._unique_id = f"{mac}_holiday"
        self._is_on: bool = False

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return get_device_info(self._mac, self._device_name)

    @property
    def is_on(self) -> bool:
        """Return true if holiday mode is active."""
        return self._is_on

    async def async_added_to_hass(self) -> None:
        """Listen for holiday configuration telemetry updates."""

        @callback
        def async_telemetry_received(hex_str: str) -> None:
            self._is_on = decode_holiday_payload(hex_str) is not None
            self.async_write_ha_state()

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_signal(self._mac, TOPIC_HOLIDAY_CONFIG, NAMESPACE_VALUE),
                async_telemetry_received,
            )
        )

    async def async_turn_on(self, **kwargs: object) -> None:
        """Turn on holiday mode with configured or default dates and temperature."""
        now = datetime.now(UTC).date()

        start_date = now
        end_date = now + timedelta(days=DEFAULT_HOLIDAY_DAYS)
        target_temp = DEFAULT_HOLIDAY_TEMP

        # Retrieve helper entity values if set in hass registry
        if self.hass:
            registry = er.async_get(self.hass)
            start_eid = registry.async_get_entity_id("date", DOMAIN, f"{self._mac}_holiday_start_date")
            end_eid = registry.async_get_entity_id("date", DOMAIN, f"{self._mac}_holiday_end_date")
            temp_eid = registry.async_get_entity_id("number", DOMAIN, f"{self._mac}_holiday_temperature")

            if start_eid and (state := self.hass.states.get(start_eid)) and isinstance(state.state, str) and state.state not in ("unknown", "unavailable"):
                with suppress(ValueError, TypeError):
                    start_date = datetime.strptime(state.state, "%Y-%m-%d").date()

            if end_eid and (state := self.hass.states.get(end_eid)) and isinstance(state.state, str) and state.state not in ("unknown", "unavailable"):
                with suppress(ValueError, TypeError):
                    end_date = datetime.strptime(state.state, "%Y-%m-%d").date()

            if temp_eid and (state := self.hass.states.get(temp_eid)) and isinstance(state.state, str) and state.state not in ("unknown", "unavailable"):
                with suppress(ValueError, TypeError):
                    target_temp = float(state.state)

        hex_payload = encode_holiday_payload(start_date, end_date, target_temp)

        topic = make_topic(self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_HOLIDAY_CONFIG)
        full_payload = f"#{hex_payload}"

        _LOGGER.info("Turning ON holiday mode: %s -> %s", topic, full_payload)
        await async_publish_safe(
            self.hass, topic, full_payload, qos=1, logger=_LOGGER, description="turn_on holiday"
        )

        sync_topic = make_topic(self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SYNC)
        await async_publish_safe(
            self.hass, sync_topic, f"#{SYNC_MASK_A7:08X}", qos=1, logger=_LOGGER, description="turn_on holiday sync"
        )

        self._is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: object) -> None:
        """Turn off (clear) holiday mode."""
        topic = make_topic(self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_HOLIDAY_CONFIG)
        _LOGGER.info("Turning OFF holiday mode: %s -> %s", topic, PAYLOAD_CLEAR_HOLIDAY)

        await async_publish_safe(
            self.hass, topic, PAYLOAD_CLEAR_HOLIDAY, qos=1, logger=_LOGGER, description="turn_off holiday"
        )

        sync_topic = make_topic(self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SYNC)
        await async_publish_safe(
            self.hass, sync_topic, f"#{SYNC_MASK_A7:08X}", qos=1, logger=_LOGGER, description="turn_off holiday sync"
        )

        self._is_on = False
        self.async_write_ha_state()

