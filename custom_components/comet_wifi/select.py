"""Support for Eurotronic Comet Wi-Fi Select entities."""

import logging

from homeassistant.components import mqtt
from homeassistant.components.mqtt import ReceiveMessage
from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
import voluptuous as vol

from .const import (
    DEFAULT_SENSITIVITY,
    DEFAULT_WINDOW_DURATION,
    DOMAIN,
    NAMESPACE_SET,
    NAMESPACE_VALUE,
    REVERSE_SENSITIVITY_MAP,
    SENSITIVITY_MAP,
    SENSITIVITY_MIDDLE,
    SENSITIVITY_OPTIONS,
    SYNC_WINDOW_CONFIG,
    TOPIC_SYNC,
    TOPIC_WINDOW_CONFIG,
)
from .helpers import async_publish_safe, decode_payload, make_topic

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Select entities."""
    mqtt_username = config_entry.data["mqtt_username"]
    mac = config_entry.data["mac_address"]
    name = config_entry.data["name"]

    async_add_entities(
        [CometWifiWindowSensitivity(hass, config_entry, mqtt_username, mac, name)]
    )


class CometWifiWindowSensitivity(SelectEntity):
    """Dropdown selector for Window Open Sensitivity.

    This entity subscribes to the same A5 topic as CometWifiWindowDuration and
    caches the last-known duration so it can construct a valid combined payload
    without coupling to the sibling entity via a magic entity-ID string.
    """

    _attr_has_entity_name = True
    _attr_name = "Window Sensitivity"
    _attr_options = SENSITIVITY_OPTIONS

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the sensitivity selector."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mac}_window_sensitivity"
        self._device_name = name

        self._current_option: str | None = None
        # Cache the last-seen duration to include it when writing sensitivity.
        # Defaults to DEFAULT_WINDOW_DURATION so writes are safe before telemetry arrives.
        self._duration_minutes: int = DEFAULT_WINDOW_DURATION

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

    @property
    def current_option(self) -> str | None:
        """Return current selected sensitivity."""
        return self._current_option

    async def async_added_to_hass(self) -> None:
        """Subscribe to Window Open Config topic."""

        @callback
        def async_config_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            if len(payload) >= 4:
                try:
                    # Parse both fields so writes stay consistent without querying sibling entity
                    sens_byte = payload[0:2]
                    self._duration_minutes = int(payload[2:4], 16)
                    self._current_option = SENSITIVITY_MAP.get(
                        sens_byte, DEFAULT_SENSITIVITY
                    )
                    _LOGGER.debug(
                        "Window sensitivity updated: %s", self._current_option
                    )
                    self.async_write_ha_state()
                except ValueError:
                    _LOGGER.error(
                        "Invalid window config sensitivity payload: %s", msg.payload
                    )

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic("+", self._mac, NAMESPACE_VALUE, TOPIC_WINDOW_CONFIG),
                async_config_received,
            )
        )

    async def async_select_option(self, option: str) -> None:
        """Select a new sensitivity option."""
        if option not in SENSITIVITY_OPTIONS:
            raise vol.Invalid(f"Invalid sensitivity option: {option}")

        # Use cached duration — avoids magic entity-ID lookup on sibling entity
        sens_byte = REVERSE_SENSITIVITY_MAP.get(option, SENSITIVITY_MIDDLE)
        dur_byte = f"{self._duration_minutes:02X}"
        payload = f"#{sens_byte}{dur_byte}"

        topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_WINDOW_CONFIG
        )
        _LOGGER.info("Setting window open sensitivity on %s: %s", topic, payload)
        await async_publish_safe(
            self.hass,
            topic,
            payload,
            qos=1,
            logger=_LOGGER,
            description="sensitivity command",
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
            description="sensitivity sync",
        )
