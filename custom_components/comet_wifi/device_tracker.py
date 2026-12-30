"""Support for Eurotronic Comet Wi-Fi Device Tracker."""

from datetime import datetime
import logging

from homeassistant.components.device_tracker.config_entry import TrackerEntity
from homeassistant.components.device_tracker.const import SourceType
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import (
    NAMESPACE_SET,
    OFFLINE_CHECK_INTERVAL,
    OFFLINE_TIMEOUT,
    TOPIC_COMM_TEST,
)
from .helpers import async_dispatcher_device_signal, get_device_info, redact_mac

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
    _attr_translation_key = "connectivity"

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
        self._unique_id = f"{mac}_tracker"
        self._device_name = name

        self._last_seen: datetime | None = None
        self._is_online = False
        # Timestamp of the last COMM-LOSS report. Kept separate from
        # _last_seen so timeout detection in _check_offline keeps working:
        # _mark_offline must never refresh _last_seen.
        self._comm_loss_at: datetime | None = None
        # Timestamp of the last async_write_ha_state triggered by telemetry,
        # used to throttle state writes to at most one per 60 s while online.
        self._last_write: datetime | None = None

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return get_device_info(self._mac, self._device_name)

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
            "comm_loss_at": self._comm_loss_at.isoformat()
            if self._comm_loss_at
            else None,
            "timeout_threshold_hours": OFFLINE_TIMEOUT.total_seconds() / 3600,
        }

    async def async_added_to_hass(self) -> None:
        """Listen for telemetry events and start periodic offline check."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_device_signal(self._mac),
                self._handle_telemetry,
            )
        )

        self.async_on_remove(
            async_track_time_interval(
                self.hass, self._check_offline, OFFLINE_CHECK_INTERVAL
            )
        )

        self._is_online = False

    @callback
    def _handle_telemetry(self, msg: tuple[str, str, str] | tuple[str, str]) -> None:
        if len(msg) == 3:
            namespace, suffix, payload = msg
            if namespace == NAMESPACE_SET and suffix != TOPIC_COMM_TEST:
                # Commands from Home Assistant, not a sign of life.
                return
        else:
            suffix, payload = msg

        if suffix == TOPIC_COMM_TEST and payload == "COMM-LOSS":
            self._mark_offline()
        else:
            self._update_last_seen()

    @callback
    def _update_last_seen(self) -> None:
        """Update last seen timestamp and set state to online.

        The timestamp is refreshed on every telemetry ping, but HA state
        writes are throttled: a write happens only on an offline->online
        flip or when more than 60 s elapsed since the previous write, so a
        chatty device does not spam the state machine.
        """
        now = dt_util.utcnow()
        self._last_seen = now
        if not self._is_online:
            self._is_online = True
            _LOGGER.info("Eurotronic Comet WiFi (%s) is ONLINE", redact_mac(self._mac))
            self._last_write = now
            self.async_write_ha_state()
            return
        if self._last_write is None or (now - self._last_write).total_seconds() > 60:
            self._last_write = now
            self.async_write_ha_state()

    @callback
    def _mark_offline(self) -> None:
        """Mark device offline immediately (triggered by COMM-LOSS).

        Deliberately does NOT touch _last_seen so the periodic timeout
        check keeps measuring silence from the last real telemetry.
        """
        self._comm_loss_at = dt_util.utcnow()
        if self._is_online:
            self._is_online = False
            _LOGGER.warning(
                "Eurotronic Comet WiFi (%s) reported COMM-LOSS", redact_mac(self._mac)
            )
        self.async_write_ha_state()

    @callback
    def _check_offline(self, _now: datetime) -> None:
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
                redact_mac(self._mac),
                time_since_seen.total_seconds() / 3600,
            )
            self.async_write_ha_state()
