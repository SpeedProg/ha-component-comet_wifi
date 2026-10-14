"""Support for Eurotronic Comet Wi-Fi Sensor entities."""

from datetime import UTC, datetime
import logging

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import (
    TOPIC_AP_SECURITY,
    TOPIC_DEVICE_CLOCK,
    TOPIC_FIRMWARE_NAME,
    TOPIC_HARDWARE_CONFIG,
    TOPIC_LOCAL_IP,
    TOPIC_OPERATING_MODE,
    TOPIC_RSSI,
    TOPIC_WIFI_MAC,
    VAL_MODE_CALIBRATION_BITS,
    VAL_MODE_KEYLOCK_ACTIVE,
    VAL_MODE_WINDOW_OPEN,
)
from .helpers import async_dispatcher_signal, get_device_info

_LOGGER = logging.getLogger(__name__)


class CometWifiSensorBase(SensorEntity):
    """Base class for Comet Wi-Fi diagnostic sensors.

    Availability is telemetry-driven and anon-broker compatible: the entity
    stays unavailable until its first dispatcher message arrives, then
    remains available. No per-entity timers are used (only the device
    tracker runs a periodic check).
    """

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _topic_suffix: str

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
        unique_id_suffix: str,
    ) -> None:
        """Initialize the sensor."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mac}_{unique_id_suffix}"
        self._device_name = name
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

    async def async_added_to_hass(self) -> None:
        """Listen for telemetry events matching this sensor."""

        @callback
        def async_telemetry_received(payload: str) -> None:
            try:
                if self._handle_update(payload):
                    self._has_seen_telemetry = True
                    self.async_write_ha_state()
            except ValueError:
                _LOGGER.error(
                    "Invalid payload for %s on %s/%s: %s",
                    self._topic_suffix,
                    self._mqtt_username,
                    self._mac,
                    payload,
                )

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_signal(self._mac, self._topic_suffix),
                async_telemetry_received,
            )
        )

    def _handle_update(self, payload: str) -> bool:
        """Process incoming sensor payload. Return True to write HA state."""
        raise NotImplementedError


class CometWifiRSSI(CometWifiSensorBase):
    """WiFi RSSI signal strength sensor."""

    _attr_translation_key = "rssi"
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _topic_suffix = TOPIC_RSSI

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the RSSI sensor."""
        super().__init__(hass, entry, mqtt_username, mac, name, "rssi")
        self._native_value: int | None = None

    @property
    def native_value(self) -> int | None:
        """Return native value."""
        return self._native_value

    def _handle_update(self, payload: str) -> bool:
        try:
            self._native_value = int(payload)
        except ValueError:
            try:
                val = int(payload, 16)
            except ValueError:
                return False
            if val >= 128:
                val -= 256
            self._native_value = val
        return True


class CometWifiBatterySensor(CometWifiSensorBase):
    """Battery percentage sensor (direct hex percentage from A6 register)."""

    _attr_translation_key = "battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE
    _topic_suffix = TOPIC_HARDWARE_CONFIG

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the battery sensor."""
        super().__init__(hass, entry, mqtt_username, mac, name, "battery")
        self._native_value: int | None = None

    @property
    def native_value(self) -> int | None:
        """Return native value."""
        return self._native_value

    def _handle_update(self, payload: str) -> bool:
        val = int(payload, 16)
        self._native_value = max(0, min(100, val))
        return True


class CometWifiOperatingMode(CometWifiSensorBase):
    """Sensor for operating mode status display."""

    _attr_translation_key = "operating_mode"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [
        "normal",
        "calibration_active",
        "keylock_active",
        "window_open",
        "unknown",
    ]
    _topic_suffix = TOPIC_OPERATING_MODE

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the operating mode sensor."""
        super().__init__(hass, entry, mqtt_username, mac, name, "operating_mode")
        self._attr_native_value = "normal"
        self._attr_extra_state_attributes = {"raw_mode_code": "0000"}

    def _handle_update(self, payload: str) -> bool:
        val = int(payload, 16)
        known_bits = (
            VAL_MODE_CALIBRATION_BITS | VAL_MODE_KEYLOCK_ACTIVE | VAL_MODE_WINDOW_OPEN
        )
        if val & ~known_bits:
            _LOGGER.warning(
                "Unknown operating mode bits 0x%04X on %s/%s",
                val,
                self._mqtt_username,
                self._mac,
            )
            self._attr_native_value = "unknown"
        elif val & VAL_MODE_CALIBRATION_BITS:
            self._attr_native_value = "calibration_active"
        elif val & VAL_MODE_KEYLOCK_ACTIVE:
            self._attr_native_value = "keylock_active"
        elif val & VAL_MODE_WINDOW_OPEN:
            self._attr_native_value = "window_open"
        else:
            self._attr_native_value = "normal"
        self._attr_extra_state_attributes = {"raw_mode_code": payload}
        return True


class CometWifiDeviceClock(CometWifiSensorBase):
    """Device internal local clock sensor."""

    _attr_translation_key = "device_clock"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _topic_suffix = TOPIC_DEVICE_CLOCK

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the device clock sensor."""
        super().__init__(hass, entry, mqtt_username, mac, name, "device_clock")
        self._native_value: datetime | None = None

    @property
    def native_value(self) -> datetime | None:
        """Return native value."""
        return self._native_value

    def _handle_update(self, payload: str) -> bool:
        if len(payload) != 10:
            return False
        try:
            minute = int(payload[0:2], 16)
            hour = int(payload[2:4], 16)
            day = int(payload[4:6], 16)
            month = int(payload[6:8], 16)
            year = int(payload[8:10], 16) + 2000
        except ValueError:
            return False
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return False
        try:
            naive = datetime(year, month, day, hour, minute)
        except ValueError:
            return False
        self._native_value = dt_util.as_local(naive.replace(tzinfo=UTC))
        return True


class CometWifiLocalIP(CometWifiSensorBase):
    """Local IP Address sensor."""

    _attr_translation_key = "local_ip"
    _attr_icon = "mdi:ip"
    _topic_suffix = TOPIC_LOCAL_IP

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the local IP sensor."""
        super().__init__(hass, entry, mqtt_username, mac, name, "local_ip")
        self._native_value: str | None = None

    @property
    def native_value(self) -> str | None:
        """Return native value."""
        return self._native_value

    def _handle_update(self, payload: str) -> bool:
        if len(payload) < 10:
            return False
        try:
            ip_bytes = [int(payload[i : i + 2], 16) for i in range(2, 10, 2)]
        except ValueError:
            return False
        self._native_value = ".".join(str(b) for b in ip_bytes)
        return True


class CometWifiFirmwareName(CometWifiSensorBase):
    """Firmware name string (register B1) decoded from hex."""

    _attr_translation_key = "firmware_name"
    _attr_icon = "mdi:counter"
    _topic_suffix = TOPIC_FIRMWARE_NAME

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the firmware name sensor."""
        super().__init__(hass, entry, mqtt_username, mac, name, "firmware_name")
        self._native_value: str | None = None

    @property
    def native_value(self) -> str | None:
        """Return native value."""
        return self._native_value

    def _handle_update(self, payload: str) -> bool:
        try:
            decoded = bytes.fromhex(payload).decode("ascii").strip()
        except (ValueError, UnicodeDecodeError):
            return False
        self._native_value = decoded[:64]
        return True


class CometWifiWifiMac(CometWifiSensorBase):
    """Wi-Fi MAC address (register BA) as a readable string."""

    _attr_translation_key = "wifi_mac"
    _attr_icon = "mdi:network-outline"
    _topic_suffix = TOPIC_WIFI_MAC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the WiFi MAC sensor."""
        super().__init__(hass, entry, mqtt_username, mac, name, "wifi_mac")
        self._native_value: str | None = None

    @property
    def native_value(self) -> str | None:
        """Return native value."""
        return self._native_value

    def _handle_update(self, payload: str) -> bool:
        cleaned = payload.replace(":", "").replace("-", "").replace(" ", "")
        try:
            raw = bytes.fromhex(cleaned)
        except ValueError:
            raw = None
        if raw is None or len(raw) != 6:
            _LOGGER.debug("Unexpected Wi-Fi MAC payload (kept verbatim): %s", payload)
        self._native_value = payload.upper()[:32]
        return True


class CometWifiAPSecurity(CometWifiSensorBase):
    """Wi-Fi AP security capabilities (register BF) decoded from hex."""

    _attr_translation_key = "ap_security"
    _attr_icon = "mdi:wifi-lock"
    _topic_suffix = TOPIC_AP_SECURITY

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the AP security sensor."""
        super().__init__(hass, entry, mqtt_username, mac, name, "ap_security")
        self._native_value: str | None = None

    @property
    def native_value(self) -> str | None:
        """Return native value."""
        return self._native_value

    def _handle_update(self, payload: str) -> bool:
        try:
            decoded = bytes.fromhex(payload).decode("ascii").strip()
        except (ValueError, UnicodeDecodeError):
            return False
        self._native_value = decoded[:64]
        return True


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Sensor and Binary Sensor entities."""
    mqtt_username = config_entry.data["mqtt_username"]
    mac = config_entry.data["mac_address"]
    name = config_entry.data["name"]

    async_add_entities(
        [
            CometWifiRSSI(hass, config_entry, mqtt_username, mac, name),
            CometWifiBatterySensor(hass, config_entry, mqtt_username, mac, name),
            CometWifiOperatingMode(hass, config_entry, mqtt_username, mac, name),
            CometWifiDeviceClock(hass, config_entry, mqtt_username, mac, name),
            CometWifiLocalIP(hass, config_entry, mqtt_username, mac, name),
            CometWifiFirmwareName(hass, config_entry, mqtt_username, mac, name),
            CometWifiWifiMac(hass, config_entry, mqtt_username, mac, name),
            CometWifiAPSecurity(hass, config_entry, mqtt_username, mac, name),
        ]
    )
