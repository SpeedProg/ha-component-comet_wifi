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
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    BATTERY_MAX_VOLTAGE,
    BATTERY_MIN_VOLTAGE,
    DOMAIN,
    NAMESPACE_VALUE,
    TOPIC_AP_SECURITY,
    TOPIC_CONNECTION_STATUS,
    TOPIC_DEVICE_CLOCK,
    TOPIC_FIRMWARE_NAME,
    TOPIC_HARDWARE_CONFIG,
    TOPIC_HOLIDAY_CONFIG,
    TOPIC_LOCAL_IP,
    TOPIC_OPERATING_MODE,
    TOPIC_RSSI,
    TOPIC_WIFI_MAC,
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
            CometWifiDeviceClock(hass, config_entry, device_id, mac, name),
            CometWifiLocalIP(hass, config_entry, device_id, mac, name),
            CometWifiUptime(hass, config_entry, device_id, mac, name),
            CometWifiHolidaySensor(hass, config_entry, device_id, mac, name),
            CometWifiFirmwareName(hass, config_entry, device_id, mac, name),
            CometWifiWifiMac(hass, config_entry, device_id, mac, name),
            CometWifiAPSecurity(hass, config_entry, device_id, mac, name),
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


class CometWifiDeviceClock(SensorEntity):
    """Device internal local clock sensor."""

    _attr_has_entity_name = True
    _attr_name = "Device Clock"
    _attr_icon = "mdi:clock"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device_id: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the device clock sensor."""
        self.hass = hass
        self._entry = entry
        self._device_id = device_id
        self._mac = mac
        self._unique_id = f"{device_id}_{mac}_device_clock"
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
            identifiers={(DOMAIN, f"{self._device_id}_{self._mac}")},
            name=self._device_name,
        )

    @property
    def native_value(self) -> str | None:
        """Return native value."""
        return self._native_value

    async def async_added_to_hass(self) -> None:
        """Subscribe to Device Clock topic."""

        @callback
        def async_clock_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            hex_str = payload.lstrip("#")
            if len(hex_str) == 10:
                try:
                    minute = int(hex_str[0:2], 16)
                    hour = int(hex_str[2:4], 16)
                    day = int(hex_str[4:6], 16)
                    month = int(hex_str[6:8], 16)
                    year = int(hex_str[8:10], 16) + 2000
                    if 0 <= hour <= 23 and 0 <= minute <= 59:
                        self._native_value = f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}"
                        self.async_write_ha_state()
                except ValueError:
                    _LOGGER.error("Invalid device clock payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._device_id, self._mac, NAMESPACE_VALUE, TOPIC_DEVICE_CLOCK),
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
        device_id: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the local IP sensor."""
        self.hass = hass
        self._entry = entry
        self._device_id = device_id
        self._mac = mac
        self._unique_id = f"{device_id}_{mac}_local_ip"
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
            identifiers={(DOMAIN, f"{self._device_id}_{self._mac}")},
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
            hex_str = payload.lstrip("#")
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
                make_topic(self._device_id, self._mac, NAMESPACE_VALUE, TOPIC_LOCAL_IP),
                async_ip_received,
            )
        )


class CometWifiUptime(SensorEntity):
    """Uptime sensor."""

    _attr_has_entity_name = True
    _attr_name = "Uptime"
    _attr_icon = "mdi:timer-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device_id: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the uptime sensor."""
        self.hass = hass
        self._entry = entry
        self._device_id = device_id
        self._mac = mac
        self._unique_id = f"{device_id}_{mac}_uptime"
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
        """Subscribe to Connection Status/Uptime topic."""

        @callback
        def async_uptime_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            try:
                self._native_value = int(payload.lstrip("#"), 16)
                self.async_write_ha_state()
            except ValueError:
                _LOGGER.error("Invalid connection status/uptime payload: %s", msg.payload)

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._device_id, self._mac, NAMESPACE_VALUE, TOPIC_CONNECTION_STATUS),
                async_uptime_received,
            )
        )


class CometWifiHolidaySensor(BinarySensorEntity):
    """Binary sensor representing whether holiday mode is active."""

    _attr_has_entity_name = True
    _attr_name = "Holiday Mode"
    _attr_icon = "mdi:calendar-heart"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device_id: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the holiday mode binary sensor."""
        self.hass = hass
        self._entry = entry
        self._device_id = device_id
        self._mac = mac
        self._unique_id = f"{device_id}_{mac}_holiday"
        self._device_name = name

        self._is_on: bool = False
        self._attributes: dict[str, str | float] = {}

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
        """Return true if holiday mode is active."""
        return self._is_on

    @property
    def extra_state_attributes(self) -> dict[str, str | float]:
        """Return extra state attributes."""
        return self._attributes

    async def async_added_to_hass(self) -> None:
        """Subscribe to holiday configuration topic."""

        @callback
        def async_holiday_received(msg: ReceiveMessage) -> None:
            payload = decode_payload(msg.payload)
            hex_str = payload.lstrip("#")
            if hex_str.upper() == "FFFFFFFFFFFFFFFFFF":
                self._is_on = False
                self._attributes = {}
            elif len(hex_str) == 18:
                try:
                    start_hour = int(hex_str[0:2], 16)
                    start_day = int(hex_str[2:4], 16)
                    start_month = int(hex_str[4:6], 16)
                    start_year = int(hex_str[6:8], 16) + 2000

                    end_hour = int(hex_str[8:10], 16)
                    end_day = int(hex_str[10:12], 16)
                    end_month = int(hex_str[12:14], 16)
                    end_year = int(hex_str[14:16], 16) + 2000

                    temp_byte = int(hex_str[16:18], 16)
                    temp = temp_byte / 2.0

                    self._is_on = True
                    self._attributes = {
                        "start_date": f"{start_year:04d}-{start_month:02d}-{start_day:02d} {start_hour:02d}:00",
                        "end_date": f"{end_year:04d}-{end_month:02d}-{end_day:02d} {end_hour:02d}:00",
                        "target_temperature": temp,
                    }
                except ValueError:
                    _LOGGER.error("Invalid holiday configuration payload: %s", msg.payload)
            else:
                self._is_on = False
                self._attributes = {}
            self.async_write_ha_state()

        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                make_topic(self._device_id, self._mac, NAMESPACE_VALUE, TOPIC_HOLIDAY_CONFIG),
                async_holiday_received,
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
        device_id: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the firmware name sensor."""
        self.hass = hass
        self._entry = entry
        self._device_id = device_id
        self._mac = mac
        self._unique_id = f"{device_id}_{mac}_firmware_name"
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
            identifiers={(DOMAIN, f"{self._device_id}_{self._mac}")},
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
                make_topic(self._device_id, self._mac, NAMESPACE_VALUE, TOPIC_FIRMWARE_NAME),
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
        device_id: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the WiFi MAC sensor."""
        self.hass = hass
        self._entry = entry
        self._device_id = device_id
        self._mac = mac
        self._unique_id = f"{device_id}_{mac}_wifi_mac"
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
            identifiers={(DOMAIN, f"{self._device_id}_{self._mac}")},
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
                make_topic(self._device_id, self._mac, NAMESPACE_VALUE, TOPIC_WIFI_MAC),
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
        device_id: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the AP security sensor."""
        self.hass = hass
        self._entry = entry
        self._device_id = device_id
        self._mac = mac
        self._unique_id = f"{device_id}_{mac}_ap_security"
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
            identifiers={(DOMAIN, f"{self._device_id}_{self._mac}")},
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
                make_topic(self._device_id, self._mac, NAMESPACE_VALUE, TOPIC_AP_SECURITY),
                async_ap_security_received,
            )
        )
