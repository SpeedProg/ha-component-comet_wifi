"""Support for Eurotronic Comet Wi-Fi Sensor entities."""

from __future__ import annotations

import logging
from datetime import datetime

from homeassistant.components import mqtt
from homeassistant.components.mqtt import ReceiveMessage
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
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DOMAIN,
    NAMESPACE_VALUE,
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
from .helpers import decode_payload, make_topic

_LOGGER = logging.getLogger(__name__)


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
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the RSSI sensor."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mqtt_username}_{mac}_rssi"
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
            identifiers={(DOMAIN, f"{self._mqtt_username}_{self._mac}")},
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
                make_topic(self._mqtt_username, self._mac, NAMESPACE_VALUE, TOPIC_RSSI),
                async_rssi_received,
            )
        )


class CometWifiBatterySensor(SensorEntity):
    """Battery percentage sensor (direct hex percentage from A6 register)."""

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
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the battery sensor."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mqtt_username}_{mac}_battery"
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
            identifiers={(DOMAIN, f"{self._mqtt_username}_{self._mac}")},
            name=self._device_name,
        )

    @property
    def native_value(self) -> int | None:
        """Return native value."""
        return self._native_value

    async def async_added_to_hass(self) -> None:
        """Subscribe to Battery Config topic."""

        @callback
        def async_battery_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            try:
                val = int(payload, 16)
                self._native_value = min(100, val)
                self.async_write_ha_state()
            except ValueError:
                _LOGGER.error("Invalid battery voltage payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._mqtt_username, self._mac, NAMESPACE_VALUE, TOPIC_HARDWARE_CONFIG),
                async_battery_received,
            )
        )


class CometWifiOperatingMode(SensorEntity):
    """Sensor for operating mode status display."""

    _attr_has_entity_name = True
    _attr_name = "Operating Mode"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["Normal", "Calibration Active", "Keylock Active", "Window Open", "Unknown Value"]
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the operating mode sensor."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mqtt_username}_{mac}_operating_mode"
        self._device_name = name

        self._attr_native_value = "Normal"
        self._attr_extra_state_attributes = {"raw_mode_code": "0000"}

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

    async def async_added_to_hass(self) -> None:
        """Subscribe to operating mode updates."""

        @callback
        def async_mode_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            try:
                val = int(payload, 16)
                KNOWN_BITS = VAL_MODE_CALIBRATION_BITS | VAL_MODE_KEYLOCK_ACTIVE | VAL_MODE_WINDOW_OPEN
                if val & ~KNOWN_BITS:
                    _LOGGER.warning("Unknown operating mode bits 0x%04X on %s/%s", val, self._mqtt_username, self._mac)
                    self._attr_native_value = "Unknown Value"
                elif val & VAL_MODE_CALIBRATION_BITS:
                    self._attr_native_value = "Calibration Active"
                elif val & VAL_MODE_KEYLOCK_ACTIVE:
                    self._attr_native_value = "Keylock Active"
                elif val & VAL_MODE_WINDOW_OPEN:
                    self._attr_native_value = "Window Open"
                else:
                    self._attr_native_value = "Normal"
                self._attr_extra_state_attributes = {"raw_mode_code": payload}
                self.async_write_ha_state()
            except ValueError:
                _LOGGER.error("Invalid operating mode payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._mqtt_username, self._mac, NAMESPACE_VALUE, TOPIC_OPERATING_MODE),
                async_mode_received,
            )
        )


class CometWifiDeviceClock(SensorEntity):
    """Device internal local clock sensor."""

    _attr_has_entity_name = True
    _attr_name = "Device Clock"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the device clock sensor."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mqtt_username}_{mac}_device_clock"
        self._device_name = name

        self._native_value: datetime | None = None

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
    def native_value(self) -> datetime | None:
        """Return native value."""
        return self._native_value

    async def async_added_to_hass(self) -> None:
        """Subscribe to Device Clock topic."""

        @callback
        def async_clock_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            hex_str = payload
            if len(hex_str) == 10:
                try:
                    minute = int(hex_str[0:2], 16)
                    hour = int(hex_str[2:4], 16)
                    day = int(hex_str[4:6], 16)
                    month = int(hex_str[6:8], 16)
                    year = int(hex_str[8:10], 16) + 2000
                    if 0 <= hour <= 23 and 0 <= minute <= 59:
                        self._native_value = datetime(year, month, day, hour, minute)
                        self.async_write_ha_state()
                except ValueError:
                    _LOGGER.error("Invalid device clock payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._mqtt_username, self._mac, NAMESPACE_VALUE, TOPIC_DEVICE_CLOCK),
                async_clock_received,
            )
        )


class CometWifiLocalIP(SensorEntity):
    """Local IP Address sensor."""

    _attr_has_entity_name = True
    _attr_name = "IP Address"
    _attr_icon = "mdi:ip"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the local IP sensor."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mqtt_username}_{mac}_local_ip"
        self._device_name = name

        self._native_value: str | None = None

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
    def native_value(self) -> str | None:
        """Return native value."""
        return self._native_value

    async def async_added_to_hass(self) -> None:
        """Subscribe to Local IP topic."""

        @callback
        def async_ip_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            hex_str = payload
            if len(hex_str) >= 10:
                try:
                    ip_bytes = [int(hex_str[i:i+2], 16) for i in range(2, 10, 2)]
                    self._native_value = ".".join(str(b) for b in ip_bytes)
                    self.async_write_ha_state()
                except ValueError:
                    _LOGGER.error("Invalid local IP payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._mqtt_username, self._mac, NAMESPACE_VALUE, TOPIC_LOCAL_IP),
                async_ip_received,
            )
        )


class CometWifiFirmwareName(SensorEntity):
    """Firmware name string (register B1) decoded from hex."""

    _attr_has_entity_name = True
    _attr_name = "Firmware Name"
    _attr_icon = "mdi:counter"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the firmware name sensor."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mqtt_username}_{mac}_firmware_name"
        self._device_name = name

        self._native_value: str | None = None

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
    def native_value(self) -> str | None:
        """Return native value."""
        return self._native_value

    async def async_added_to_hass(self) -> None:
        """Subscribe to firmware name topic."""

        @callback
        def async_firmware_name_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            try:
                self._native_value = bytes.fromhex(payload).decode("ascii").strip()
                self.async_write_ha_state()
            except (ValueError, UnicodeDecodeError):
                _LOGGER.error("Invalid firmware name payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._mqtt_username, self._mac, NAMESPACE_VALUE, TOPIC_FIRMWARE_NAME),
                async_firmware_name_received,
            )
        )


class CometWifiWifiMac(SensorEntity):
    """Wi-Fi MAC address (register BA) as a readable string."""

    _attr_has_entity_name = True
    _attr_name = "WiFi MAC Address"
    _attr_icon = "mdi:network-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the WiFi MAC sensor."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mqtt_username}_{mac}_wifi_mac"
        self._device_name = name

        self._native_value: str | None = None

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
    def native_value(self) -> str | None:
        """Return native value."""
        return self._native_value

    async def async_added_to_hass(self) -> None:
        """Subscribe to WiFi MAC topic."""

        @callback
        def async_wifi_mac_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            self._native_value = payload.upper()
            self.async_write_ha_state()

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._mqtt_username, self._mac, NAMESPACE_VALUE, TOPIC_WIFI_MAC),
                async_wifi_mac_received,
            )
        )


class CometWifiAPSecurity(SensorEntity):
    """Wi-Fi AP security capabilities (register BF) decoded from hex."""

    _attr_has_entity_name = True
    _attr_name = "WiFi Security"
    _attr_icon = "mdi:wifi-lock"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the AP security sensor."""
        self.hass = hass
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._unique_id = f"{mqtt_username}_{mac}_ap_security"
        self._device_name = name

        self._native_value: str | None = None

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
    def native_value(self) -> str | None:
        """Return native value."""
        return self._native_value

    async def async_added_to_hass(self) -> None:
        """Subscribe to AP security topic."""

        @callback
        def async_ap_security_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            try:
                self._native_value = bytes.fromhex(payload).decode("ascii").strip()
                self.async_write_ha_state()
            except (ValueError, UnicodeDecodeError):
                _LOGGER.error("Invalid AP security payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._mqtt_username, self._mac, NAMESPACE_VALUE, TOPIC_AP_SECURITY),
                async_ap_security_received,
            )
        )
