"""Support for Eurotronic Comet Wi-Fi Switch entities."""

import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .codecs import parse_hex
from .const import (
    BIT_LOCK,
    BIT_LOCK_PLUS,
    BIT_ROTATE,
    BIT_SCHEDULE,
    BIT_TIMECHANGE,
    NAMESPACE_SET,
    NAMESPACE_VALUE,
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
    SYNC_SETTINGS,
    TOPIC_HOLIDAY_CONFIG,
    TOPIC_SETTINGS_MASK,
    TOPIC_SYNC,
)
from .helpers import (
    async_dispatcher_signal,
    async_publish_safe,
    decode_holiday_payload,
    get_device_info,
    make_topic,
    redact_mac,
)
from .holiday import (
    async_activate_holiday,
    async_clear_holiday,
    resolve_holiday_from_states,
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
        self._attr_entity_category = EntityCategory.CONFIG
        self._is_on: bool | None = None
        self._has_seen_telemetry = False

    @property
    def unique_id(self) -> str:
        """Return the unique ID of the entity."""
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
    def is_on(self) -> bool | None:
        """Return true if switch is on."""
        return self._is_on

    async def async_added_to_hass(self) -> None:
        """Listen for telemetry events for settings mask."""

        @callback
        def async_telemetry_received(payload: str) -> None:
            try:
                val = parse_hex(payload)
                is_set = bool(val & self._bitmask)
                self._is_on = not is_set if self._invert else is_set
                self._has_seen_telemetry = True
                _LOGGER.debug(
                    "%s state updated: %s", self._attr_translation_key, self._is_on
                )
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

    async def async_turn_on(self, **kwargs: str | float | bool) -> None:  # noqa: ARG002
        """Turn the switch on."""
        original = self._is_on
        self._is_on = True
        if self.hass and self.entity_id:
            self.async_write_ha_state()

        topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SETTINGS_MASK
        )
        _LOGGER.debug("Turning ON %s: %s", self._attr_translation_key, self._on_payload)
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

    async def async_turn_off(self, **kwargs: str | float | bool) -> None:  # noqa: ARG002
        """Turn the switch off."""
        original = self._is_on
        self._is_on = False
        if self.hass and self.entity_id:
            self.async_write_ha_state()

        topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SETTINGS_MASK
        )
        _LOGGER.debug(
            "Turning OFF %s: %s", self._attr_translation_key, self._off_payload
        )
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
    _attr_entity_category = EntityCategory.CONFIG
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
    def is_on(self) -> bool:
        """Return true if holiday mode is active."""
        return self._is_on

    async def async_added_to_hass(self) -> None:
        """Listen for holiday configuration telemetry updates."""

        @callback
        def async_telemetry_received(hex_str: str) -> None:
            self._is_on = decode_holiday_payload(hex_str) is not None
            self._has_seen_telemetry = True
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

    async def async_turn_on(self, **kwargs: object) -> None:  # noqa: ARG002
        """Turn on holiday mode with configured or default dates and temperature."""
        start_date, end_date, target_temp = resolve_holiday_from_states(
            self.hass, self._mac
        )
        _LOGGER.debug("Turning ON holiday mode for %s", redact_mac(self._mac))
        await async_activate_holiday(
            self.hass,
            self._mqtt_username,
            self._mac,
            start_date,
            end_date,
            target_temp,
        )

        self._is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: object) -> None:  # noqa: ARG002
        """Turn off (clear) holiday mode."""
        _LOGGER.debug("Turning OFF holiday mode for %s", redact_mac(self._mac))
        await async_clear_holiday(self.hass, self._mqtt_username, self._mac)

        self._is_on = False
        self.async_write_ha_state()
