"""Support for Eurotronic Comet Wi-Fi Button entities."""

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, NAMESPACE_SET, SYNC_SETTINGS, TOPIC_SETTINGS_MASK, TOPIC_SYNC
from .helpers import async_publish_safe, make_topic

_LOGGER = logging.getLogger(__name__)

# A3 command: 3rd byte (DELETE mask) = 0x20 clears schedule data from device memory
PAYLOAD_CLEAR_SCHEDULE = "#0000200000"


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Button entities."""
    mqtt_username = config_entry.data["mqtt_username"]
    mac = config_entry.data["mac_address"]
    name = config_entry.data["name"]

    async_add_entities(
        [CometWifiClearScheduleButton(hass, config_entry, mqtt_username, mac, name)]
    )


class CometWifiClearScheduleButton(ButtonEntity):
    """Button to wipe all weekly heating schedules from device memory.

    Sends the A3 delete mask (#0000200000) which clears schedule data
    for all seven days. This is distinct from the schedule ON/OFF toggle
    which only bypasses schedules without deleting them.
    """

    _attr_has_entity_name = True
    _attr_name = "Clear Heating Schedules"
    _attr_icon = "mdi:calendar-remove"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the clear schedule button."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mac}_clear_schedule"
        self._device_name = name

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._mac}")},
            name=self._device_name,
        )

    async def async_press(self) -> None:
        """Clear all heating schedules from device memory."""
        topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SETTINGS_MASK
        )
        _LOGGER.info("Clearing all heating schedules: %s", PAYLOAD_CLEAR_SCHEDULE)
        await async_publish_safe(
            self.hass,
            topic,
            PAYLOAD_CLEAR_SCHEDULE,
            qos=1,
            logger=_LOGGER,
            description="clear_schedule command",
        )

        # Post-command settings sync
        sync_topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SYNC
        )
        _LOGGER.debug("Schedule clear sync sent to %s", sync_topic)
        await async_publish_safe(
            self.hass,
            sync_topic,
            f"#{SYNC_SETTINGS:08X}",
            qos=1,
            logger=_LOGGER,
            description="clear_schedule sync",
        )
