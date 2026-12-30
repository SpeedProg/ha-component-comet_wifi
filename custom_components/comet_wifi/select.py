"""Support for Eurotronic Comet Wi-Fi Select entities."""

import logging

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .codecs import decode_window_config
from .const import (
    DEFAULT_SENSITIVITY,
    DEFAULT_WINDOW_DURATION,
    DOMAIN,
    NAMESPACE_SET,
    REVERSE_SENSITIVITY_MAP,
    SENSITIVITY_MAP,
    SENSITIVITY_OPTIONS,
    SYNC_WINDOW_CONFIG,
    TOPIC_SYNC,
    TOPIC_WINDOW_CONFIG,
    WINDOW_CONFIG_KEY,
)
from .helpers import (
    async_dispatcher_signal,
    async_publish_safe,
    get_device_info,
    make_topic,
    redact_topic,
)
from .number import _get_window_lock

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

    Shares window config state with CometWifiWindowDuration via hass.data so
    both entities always see each other's latest value when constructing the
    combined A5 payload.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "window_sensitivity"
    _attr_entity_category = EntityCategory.CONFIG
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
    def current_option(self) -> str | None:
        """Return current selected sensitivity."""
        return self._current_option

    async def async_added_to_hass(self) -> None:
        """Listen for telemetry events for Window Open Config."""

        @callback
        def async_telemetry_received(payload: str) -> None:
            if len(payload) >= 4:
                try:
                    sens_byte, duration_minutes = decode_window_config(payload)
                    self.hass.data[DOMAIN][WINDOW_CONFIG_KEY][self._mac].update(
                        {
                            "sensitivity_byte": sens_byte,
                            "duration_minutes": duration_minutes,
                        }
                    )
                    self._current_option = SENSITIVITY_MAP.get(
                        sens_byte, DEFAULT_SENSITIVITY
                    )
                    self._has_seen_telemetry = True
                    _LOGGER.debug(
                        "Window sensitivity updated: %s", self._current_option
                    )
                    self.async_write_ha_state()
                except ValueError:
                    _LOGGER.error(
                        "Invalid window config sensitivity payload: %s", payload
                    )

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_signal(self._mac, TOPIC_WINDOW_CONFIG),
                async_telemetry_received,
            )
        )

    async def async_select_option(self, option: str) -> None:
        """Select a new sensitivity option."""
        if option not in SENSITIVITY_OPTIONS:
            raise ValueError(
                f"Invalid window sensitivity option {option!r}; "
                f"expected one of {SENSITIVITY_OPTIONS}"
            )
        async with _get_window_lock(self.hass, self._mac):
            shared_config = (
                self.hass.data.get(DOMAIN, {})
                .get(WINDOW_CONFIG_KEY, {})
                .get(self._mac, {})
            )
            duration_minutes = shared_config.get(
                "duration_minutes", DEFAULT_WINDOW_DURATION
            )
            sens_byte = REVERSE_SENSITIVITY_MAP[option]
            dur_byte = f"{duration_minutes:02X}"
            payload = f"#{sens_byte}{dur_byte}"

            topic = make_topic(
                self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_WINDOW_CONFIG
            )
            _LOGGER.debug(
                "Setting window open sensitivity on %s: %s",
                redact_topic(topic),
                payload,
            )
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
