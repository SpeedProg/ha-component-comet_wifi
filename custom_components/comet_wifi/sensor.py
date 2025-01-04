"""Support for Eurotronic Comet Wi-Fi Sensor and Binary Sensor entities."""

from __future__ import annotations

import logging

from homeassistant.components import mqtt
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.components.mqtt import ReceiveMessage
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, SIGNAL_STRENGTH_DECIBELS_MILLIWATT, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    BATTERY_MAX_VOLTAGE,
    BATTERY_MIN_VOLTAGE,
    DOMAIN,
    NAMESPACE_VALUE,
    TOPIC_HARDWARE_CONFIG,
    TOPIC_OPERATING_MODE,
    TOPIC_RSSI,
    VAL_MODE_CALIBRATION_CMD,
    VAL_MODE_CALIBRATION_PHASE,
    VAL_MODE_KEYLOCK_ACTIVE,
    VAL_MODE_NORMAL,
    VAL_MODE_WINDOW_OPEN,
)
from .helpers import decode_payload, make_topic

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Sensor and Binary Sensor entities."""
    device_id = config_entry.data["device_id"]
    mac = config_entry.data["mac_address"]
    name = config_entry.data["name"]

    async_add_entities(
        [
            CometWifiRSSI(hass, config_entry, device_id, mac, name),
            CometWifiBatterySensor(hass, config_entry, device_id, mac, name),
            CometWifiFaultSensor(hass, config_entry, device_id, mac, name),
        ]
    )


class CometWifiRSSI(SensorEntity):
    """WiFi RSSI signal strength sensor."""

    _attr_has_entity_name = True
    _attr_name = "Signal Strength"
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device_id: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the RSSI sensor."""
        self.hass = hass
        self._entry = entry
        self._device_id = device_id
        self._mac = mac
        self._unique_id = f"{device_id}_{mac}_rssi"
        self._device_name = name

        self._native_value: int | None = None

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._device_id}_{self._mac}")},
            name=self._device_name,
        )

    @property
    def native_value(self) -> int | None:
        """Return native value."""
        return self._native_value

    async def async_added_to_hass(self) -> None:
        """Subscribe to RSSI topic."""

        @callback
        def async_rssi_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            try:
                self._native_value = int(payload)
                self.async_write_ha_state()
            except ValueError:
                # Fallback to hex if needed
                try:
                    val = int(payload, 16)
                    if val >= 128:
                        val -= 256
                    self._native_value = val
                    self.async_write_ha_state()
                except ValueError:
                    _LOGGER.error("Invalid RSSI payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._device_id, self._mac, NAMESPACE_VALUE, TOPIC_RSSI),
                async_rssi_received,
            )
        )


class CometWifiBatterySensor(SensorEntity):
    """Battery percentage sensor based on voltage."""

    _attr_has_entity_name = True
    _attr_name = "Battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device_id: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the battery sensor."""
        self.hass = hass
        self._entry = entry
        self._device_id = device_id
        self._mac = mac
        self._unique_id = f"{device_id}_{mac}_battery"
        self._device_name = name

        self._native_value: int | None = None
        self._voltage: float | None = None

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._device_id}_{self._mac}")},
            name=self._device_name,
        )

    @property
    def native_value(self) -> int | None:
        """Return native value."""
        return self._native_value

    @property
    def extra_state_attributes(self) -> dict[str, float]:
        """Return diagnostic attributes."""
        if self._voltage is not None:
            return {"voltage": self._voltage}
        return {}

    async def async_added_to_hass(self) -> None:
        """Subscribe to Battery Config topic."""

        @callback
        def async_battery_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            try:
                val = int(payload, 16)
                self._voltage = val / 10.0
                # Map min to 0% and max to 100%
                span = BATTERY_MAX_VOLTAGE - BATTERY_MIN_VOLTAGE
                pct = int((self._voltage - BATTERY_MIN_VOLTAGE) / span * 100.0)
                self._native_value = max(0, min(100, pct))
                self.async_write_ha_state()
            except ValueError:
                _LOGGER.error("Invalid battery voltage payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._device_id, self._mac, NAMESPACE_VALUE, TOPIC_HARDWARE_CONFIG),
                async_battery_received,
            )
        )


class CometWifiFaultSensor(BinarySensorEntity):
    """Binary sensor for fault and calibration diagnostics."""

    _attr_has_entity_name = True
    _attr_name = "Status Fault"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device_id: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the binary fault sensor."""
        self.hass = hass
        self._entry = entry
        self._device_id = device_id
        self._mac = mac
        self._unique_id = f"{device_id}_{mac}_fault"
        self._device_name = name

        self._is_on = False
        self._status = "Normal"

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._device_id}_{self._mac}")},
            name=self._device_name,
        )

    @property
    def is_on(self) -> bool:
        """Return true if active fault/problem exists."""
        return self._is_on

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        """Return diagnostic status description."""
        return {"status": self._status}

    async def async_added_to_hass(self) -> None:
        """Subscribe to operating mode updates."""

        @callback
        def async_mode_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            try:
                val = int(payload, 16)
                if val in (VAL_MODE_CALIBRATION_CMD, VAL_MODE_CALIBRATION_PHASE):
                    # Calibration mode active (diagnostic warning, not a hardware fault)
                    self._is_on = True
                    self._status = "Calibration Active"
                elif val == VAL_MODE_KEYLOCK_ACTIVE:
                    # Keylock active (status update, not a hardware fault)
                    self._is_on = False
                    self._status = "Keylock Active"
                elif val != VAL_MODE_NORMAL and val != VAL_MODE_WINDOW_OPEN:
                    # Any other mode code than normal or window open represents a fault
                    self._is_on = True
                    self._status = f"Hardware Fault (Mode Code {payload})"
                else:
                    self._is_on = False
                    self._status = "Normal"
                self.async_write_ha_state()
            except ValueError:
                _LOGGER.error("Invalid operating mode payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._device_id, self._mac, NAMESPACE_VALUE, TOPIC_OPERATING_MODE),
                async_mode_received,
            )
        )
