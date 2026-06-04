"""Support for Eurotronic Comet Wi-Fi Binary Sensor entities."""

from __future__ import annotations

import logging

from homeassistant.components import mqtt
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.components.mqtt import ReceiveMessage
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, NAMESPACE_VALUE, TOPIC_HOLIDAY_CONFIG
from .helpers import decode_payload, make_topic

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Binary Sensor entities."""
    mqtt_username = config_entry.data["mqtt_username"]
    mac = config_entry.data["mac_address"]
    name = config_entry.data["name"]

    async_add_entities(
        [CometWifiHolidaySensor(hass, config_entry, mqtt_username, mac, name)]
    )


class CometWifiHolidaySensor(BinarySensorEntity):
    """Binary sensor representing whether holiday mode is active."""

    _attr_has_entity_name = True
    _attr_name = "Holiday Mode"
    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_icon = "mdi:calendar-heart"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the holiday mode binary sensor."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mqtt_username}_{mac}_holiday"
        self._device_name = name

        self._is_on: bool = False
        self._attributes: dict[str, str | float] = {}

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._mqtt_username}_{self._mac}")},
            name=self._device_name,
        )

    @property
    def is_on(self) -> bool:
        """Return true if holiday mode is active."""
        return self._is_on

    @property
    def extra_state_attributes(self) -> dict[str, str | float]:
        """Return extra state attributes."""
        return self._attributes

    async def async_added_to_hass(self) -> None:
        """Subscribe to holiday configuration topic."""

        @callback
        def async_holiday_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            hex_str = payload
            if hex_str.upper() == "FFFFFFFFFFFFFFFFFF":
                self._is_on = False
                self._attributes = {}
            elif len(hex_str) == 18:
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

                    self._is_on = True
                    self._attributes = {
                        "start_date": f"{start_year:04d}-{start_month:02d}-{start_day:02d} {start_hour:02d}:00",
                        "end_date": f"{end_year:04d}-{end_month:02d}-{end_day:02d} {end_hour:02d}:00",
                        "target_temperature": temp,
                    }
                except ValueError:
                    _LOGGER.error("Invalid holiday configuration payload: %s", msg.payload)
            else:
                self._is_on = False
                self._attributes = {}
            self.async_write_ha_state()

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._mqtt_username, self._mac, NAMESPACE_VALUE, TOPIC_HOLIDAY_CONFIG),
                async_holiday_received,
            )
        )
