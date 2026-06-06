"""Support for Eurotronic Comet Wi-Fi Switch entities."""

import logging

from homeassistant.components import mqtt
from homeassistant.components.mqtt import ReceiveMessage
from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    BIT_LOCK,
    BIT_LOCK_PLUS,
    BIT_ROTATE,
    BIT_SCHEDULE,
    BIT_TIMECHANGE,
    DOMAIN,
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
    TOPIC_SETTINGS_MASK,
    TOPIC_SYNC,
)
from .helpers import decode_payload, make_topic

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
                "Child Lock",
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
                "Keylock Plus",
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
                "Screen Rotation",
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
                "Auto Timechange",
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
                "Heating Schedule",
                "schedule",
                BIT_SCHEDULE,
                PAYLOAD_SCHEDULE_ON,
                PAYLOAD_SCHEDULE_OFF,
                invert=True,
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
        entity_name: str,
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

        self._attr_name = entity_name
        self._is_on: bool | None = None

    @property
    def unique_id(self) -> str:
        """Return the unique ID of the entity."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._mac}")},
            name=self._device_name,
        )

    @property
    def is_on(self) -> bool | None:
        """Return true if switch is on."""
        return self._is_on

    async def async_added_to_hass(self) -> None:
        """Subscribe to settings mask updates."""

        @callback
        def async_settings_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            try:
                val = int(payload, 16)
                is_set = bool(val & self._bitmask)
                self._is_on = not is_set if self._invert else is_set
                _LOGGER.debug(
                    "%s state updated via MQTT: %s", self._attr_name, self._is_on
                )
                self.async_write_ha_state()
            except ValueError:
                _LOGGER.error("Invalid settings mask payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic("+", self._mac, NAMESPACE_VALUE, TOPIC_SETTINGS_MASK),
                async_settings_received,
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
        _LOGGER.info("Turning ON %s: %s", self._attr_name, self._on_payload)
        try:
            await mqtt.async_publish(
                self.hass, topic, self._on_payload, qos=1, retain=False
            )
        except Exception as ex:  # noqa: BLE001
            self._is_on = original
            _LOGGER.error("Failed to turn on %s: %s", self._attr_name, ex)
            self.async_write_ha_state()
            return

        # Post-command settings sync
        sync_topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SYNC
        )
        try:
            await mqtt.async_publish(
                self.hass, sync_topic, f"#{SYNC_SETTINGS:08X}", qos=1, retain=False
            )
        except Exception as ex:  # noqa: BLE001
            _LOGGER.error("Failed to sync after turning on %s: %s", self._attr_name, ex)

    async def async_turn_off(self, **kwargs: str | float | bool) -> None:
        """Turn the switch off."""
        original = self._is_on
        self._is_on = False
        if self.hass and self.entity_id:
            self.async_write_ha_state()

        topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SETTINGS_MASK
        )
        _LOGGER.info("Turning OFF %s: %s", self._attr_name, self._off_payload)
        try:
            await mqtt.async_publish(
                self.hass, topic, self._off_payload, qos=1, retain=False
            )
        except Exception as ex:  # noqa: BLE001
            self._is_on = original
            _LOGGER.error("Failed to turn off %s: %s", self._attr_name, ex)
            self.async_write_ha_state()
            return

        # Post-command settings sync
        sync_topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SYNC
        )
        try:
            await mqtt.async_publish(
                self.hass, sync_topic, f"#{SYNC_SETTINGS:08X}", qos=1, retain=False
            )
        except Exception as ex:  # noqa: BLE001
            _LOGGER.error(
                "Failed to sync after turning off %s: %s", self._attr_name, ex
            )
