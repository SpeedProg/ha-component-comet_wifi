"""Support for Eurotronic Comet Wi-Fi Date entities."""

from datetime import date
import logging

from homeassistant.components.date import DateEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import NAMESPACE_VALUE, TOPIC_HOLIDAY_CONFIG
from .helpers import async_dispatcher_signal, decode_holiday_payload, get_device_info

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Eurotronic Comet Wi-Fi date entities."""
    mqtt_username = config_entry.data["mqtt_username"]
    mac = config_entry.data["mac_address"]
    name = config_entry.data["name"]

    async_add_entities(
        [
            CometWifiHolidayStartDate(hass, config_entry, mqtt_username, mac, name),
            CometWifiHolidayEndDate(hass, config_entry, mqtt_username, mac, name),
        ]
    )


class CometWifiHolidayStartDate(DateEntity):
    """Date entity representing holiday start date."""

    _attr_has_entity_name = True
    _attr_translation_key = "holiday_start_date"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:calendar-start"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize holiday start date entity."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._device_name = name
        self._attr_unique_id = f"{mac}_holiday_start_date"
        self._attr_native_value: date | None = None
        self._has_seen_telemetry = False

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return get_device_info(self._mac, self._device_name)

    @property
    def available(self) -> bool:
        """Return True once first telemetry has been seen."""
        return self._has_seen_telemetry

    async def async_added_to_hass(self) -> None:
        """Listen for holiday configuration telemetry updates."""

        @callback
        def async_telemetry_received(hex_str: str) -> None:
            if holiday_data := decode_holiday_payload(hex_str):
                self._attr_native_value = holiday_data.start_date
            else:
                self._attr_native_value = None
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

    async def async_set_value(self, value: date) -> None:
        """Update native date value."""
        self._attr_native_value = value
        self.async_write_ha_state()


class CometWifiHolidayEndDate(DateEntity):
    """Date entity representing holiday end date."""

    _attr_has_entity_name = True
    _attr_translation_key = "holiday_end_date"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:calendar-end"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize holiday end date entity."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._device_name = name
        self._attr_unique_id = f"{mac}_holiday_end_date"
        self._attr_native_value: date | None = None
        self._has_seen_telemetry = False

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return get_device_info(self._mac, self._device_name)

    @property
    def available(self) -> bool:
        """Return True once first telemetry has been seen."""
        return self._has_seen_telemetry

    async def async_added_to_hass(self) -> None:
        """Listen for holiday configuration telemetry updates."""

        @callback
        def async_telemetry_received(hex_str: str) -> None:
            if holiday_data := decode_holiday_payload(hex_str):
                self._attr_native_value = holiday_data.end_date
            else:
                self._attr_native_value = None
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

    async def async_set_value(self, value: date) -> None:
        """Update native date value."""
        self._attr_native_value = value
        self.async_write_ha_state()
