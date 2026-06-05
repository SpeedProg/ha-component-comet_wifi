"""Support for Eurotronic Comet Wi-Fi Device Tracker."""

from datetime import datetime
import logging

from homeassistant.components.device_tracker import SourceType
from homeassistant.components.device_tracker.config_entry import TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import DOMAIN, OFFLINE_CHECK_INTERVAL, OFFLINE_TIMEOUT

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Device Tracker entity."""
    mqtt_username = config_entry.data["mqtt_username"]
    mac = config_entry.data["mac_address"]
    name = config_entry.data["name"]

    async_add_entities(
        [CometWifiDeviceTracker(hass, config_entry, mqtt_username, mac, name)]
    )


class CometWifiDeviceTracker(TrackerEntity):
    """Tracks thermostat online/offline connectivity."""

    _attr_has_entity_name = True
    _attr_name = "Connectivity"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the device tracker."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mac}"
        self._device_name = name

        self._last_seen: datetime | None = None
        self._is_online = False

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return f"{self._unique_id}_tracker"

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._mac}")},
            name=self._device_name,
        )

    @property
    def source_type(self) -> SourceType:
        """Return router source type."""
        return SourceType.ROUTER

    @property
    def is_connected(self) -> bool:
        """Return true if device is online."""
        return self._is_online

    @property
    def location_name(self) -> str:
        """Return home if online, not_home if offline."""
        return "home" if self._is_online else "not_home"

    @property
    def extra_state_attributes(self) -> dict[str, str | float | None]:
        """Return connectivity details."""
        return {
            "last_seen": self._last_seen.isoformat() if self._last_seen else None,
            "timeout_threshold_hours": OFFLINE_TIMEOUT.total_seconds() / 3600,
        }

    async def async_added_to_hass(self) -> None:
        """Register tracker callback and periodic offline check."""
        # Register callback so the climate entity can signal activity
        self.hass.data[DOMAIN].setdefault("tracker_callbacks", {})[self._unique_id] = (
            self._update_last_seen
        )
        self.hass.data[DOMAIN].setdefault("tracker_offline_callbacks", {})[
            self._unique_id
        ] = self._mark_offline

        # Clean up the callback entries when this entity is removed so hass.data
        # doesn't retain stale references after unload
        def _remove_tracker_callback() -> None:
            self.hass.data.get(DOMAIN, {}).get("tracker_callbacks", {}).pop(
                self._unique_id, None
            )
            self.hass.data.get(DOMAIN, {}).get("tracker_offline_callbacks", {}).pop(
                self._unique_id, None
            )

        self.async_on_remove(_remove_tracker_callback)

        # Start timer to check for offline timeouts periodically
        self.async_on_remove(
            async_track_time_interval(
                self.hass, self._check_offline, OFFLINE_CHECK_INTERVAL
            )
        )

        # Set initial offline state
        self._is_online = False

    @callback
    def _update_last_seen(self) -> None:
        """Update last seen timestamp and set state to online."""
        self._last_seen = dt_util.utcnow()
        if not self._is_online:
            self._is_online = True
            _LOGGER.info("Eurotronic Comet WiFi (%s) is ONLINE", self._mqtt_username)
        self.async_write_ha_state()

    @callback
    def _mark_offline(self) -> None:
        """Mark device offline immediately (triggered by COMM-LOSS)."""
        self._last_seen = dt_util.utcnow()
        if self._is_online:
            self._is_online = False
            _LOGGER.warning(
                "Eurotronic Comet WiFi (%s) reported COMM-LOSS", self._mqtt_username
            )
        self.async_write_ha_state()

    @callback
    def _check_offline(self, now: datetime) -> None:
        """Check if the device has timed out and gone offline."""
        if not self._last_seen:
            if self._is_online:
                self._is_online = False
                self.async_write_ha_state()
            return

        time_since_seen = dt_util.utcnow() - self._last_seen
        if time_since_seen > OFFLINE_TIMEOUT and self._is_online:
            self._is_online = False
            _LOGGER.warning(
                "Eurotronic Comet WiFi (%s) has not broadcasted in %s hours. Marking OFFLINE.",
                self._mqtt_username,
                time_since_seen.total_seconds() / 3600,
            )
            self.async_write_ha_state()
