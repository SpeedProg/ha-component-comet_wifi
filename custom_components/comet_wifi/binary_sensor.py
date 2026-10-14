"""Support for Eurotronic Comet Wi-Fi Binary Sensor entities."""

import logging

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import MAX_TEMP, MIN_TEMP, NAMESPACE_VALUE, TOPIC_HOLIDAY_CONFIG
from .helpers import async_dispatcher_signal, decode_holiday_payload, get_device_info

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
    _attr_translation_key = "holiday"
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
        # Suffix _sensor distinguishes this from the CometWifiHolidaySwitch
        # which uses f"{mac}_holiday" — prevents entity registry collision.
        self._unique_id = f"{mac}_holiday_sensor"
        self._device_name = name

        self._is_on: bool = False
        self._attributes: dict[str, str | float] = {}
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

    @property
    def extra_state_attributes(self) -> dict[str, str | float]:
        """Return extra state attributes."""
        return self._attributes

    async def async_added_to_hass(self) -> None:
        """Listen for telemetry events for holiday configuration."""

        @callback
        def async_telemetry_received(hex_str: str) -> None:
            if holiday_data := decode_holiday_payload(hex_str):
                self._is_on = True
                self._attributes = {
                    "start_date": (
                        f"{holiday_data.start_date.isoformat()} "
                        f"{holiday_data.start_hour:02d}:00"
                    )[:32],
                    "end_date": (
                        f"{holiday_data.end_date.isoformat()} "
                        f"{holiday_data.end_hour:02d}:00"
                    )[:32],
                    "target_temperature": max(
                        MIN_TEMP,
                        min(MAX_TEMP, holiday_data.target_temperature),
                    ),
                }
            else:
                self._is_on = False
                self._attributes = {}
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
