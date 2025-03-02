"""Tests for the Eurotronic Comet Wi-Fi Sensor and Binary Sensor entities."""

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from comet_wifi.sensor import (
    CometWifiAPSecurity,
    CometWifiBatterySensor,
    CometWifiDeviceClock,
    CometWifiFaultSensor,
    CometWifiFirmwareName,
    CometWifiHolidaySensor,
    CometWifiLocalIP,
    CometWifiUptime,
    CometWifiWifiMac,
)
from homeassistant.components.mqtt import ReceiveMessage


@pytest.mark.asyncio
async def test_fault_sensor_states() -> None:
    """Test CometWifiFaultSensor behavior across various operating modes."""
    hass = MagicMock()
    entry = MagicMock()

    sensor = CometWifiFaultSensor(
        hass=hass,
        entry=entry,
        device_id="test_device",
        mac="001122334455",
        name="Test Thermostat",
    )

    subscribe_callback = None

    async def mock_subscribe(hass_obj: MagicMock, topic: str, callback_func: MagicMock) -> MagicMock:
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.sensor.mqtt.async_subscribe", side_effect=mock_subscribe):
        await sensor.async_added_to_hass()

    assert subscribe_callback is not None

    # Test Case 1: Normal mode (Happy Path)
    msg_normal = ReceiveMessage(
        topic="02/test_device/001122334455/V/BD",
        payload=b"#0000",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/BD",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state") as mock_write_state:
        subscribe_callback(msg_normal)
        assert sensor.is_on is False
        assert sensor.extra_state_attributes["status"] == "Normal"
        mock_write_state.assert_called_once()

    # Test Case 2: Calibration Active (0x0006)
    msg_cal = ReceiveMessage(
        topic="02/test_device/001122334455/V/BD",
        payload=b"#0006",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/BD",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg_cal)
        assert sensor.is_on is True
        assert sensor.extra_state_attributes["status"] == "Calibration Active"

    # Test Case 3: Calibration Active (0x0007 - New Discovery)
    msg_cal_trans = ReceiveMessage(
        topic="02/test_device/001122334455/V/BD",
        payload=b"#0007",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/BD",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg_cal_trans)
        assert sensor.is_on is True
        assert sensor.extra_state_attributes["status"] == "Calibration Active"

    # Test Case 4: Keylock Active (0x0040 - Non-fault Status update)
    msg_lock = ReceiveMessage(
        topic="02/test_device/001122334455/V/BD",
        payload=b"#0040",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/BD",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg_lock)
        assert sensor.is_on is False
        assert sensor.extra_state_attributes["status"] == "Keylock Active"

    # Test Case 5: Real Hardware Fault / Unmapped code (Edge Case)
    msg_fault = ReceiveMessage(
        topic="02/test_device/001122334455/V/BD",
        payload=b"#0099",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/BD",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg_fault)
        assert sensor.is_on is True
        assert sensor.extra_state_attributes["status"] == "Hardware Fault (Mode Code 0099)"


@pytest.mark.asyncio
async def test_battery_sensor() -> None:
    """Test CometWifiBatterySensor percentage mapping and voltage calculation."""
    hass = MagicMock()
    entry = MagicMock()

    sensor = CometWifiBatterySensor(
        hass=hass,
        entry=entry,
        device_id="test_device",
        mac="001122334455",
        name="Test Thermostat",
    )

    subscribe_callback = None

    async def mock_subscribe(hass_obj: MagicMock, topic: str, callback_func: MagicMock) -> MagicMock:
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.sensor.mqtt.async_subscribe", side_effect=mock_subscribe):
        await sensor.async_added_to_hass()

    assert subscribe_callback is not None

    # Test Case 1: Fresh Battery (3.0V -> 100%) - Happy Path
    msg_fresh = ReceiveMessage(
        topic="02/test_device/001122334455/V/A6",
        payload=b"#1E",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/A6",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state") as mock_write_state:
        subscribe_callback(msg_fresh)
        assert sensor.native_value == 100
        assert sensor.extra_state_attributes["voltage"] == 3.0
        mock_write_state.assert_called_once()

    # Test Case 2: Depleted Battery (2.5V -> 0%) - Happy Path
    msg_depleted = ReceiveMessage(
        topic="02/test_device/001122334455/V/A6",
        payload=b"#19",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/A6",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg_depleted)
        assert sensor.native_value == 0
        assert sensor.extra_state_attributes["voltage"] == 2.5

    # Test Case 3: Over-charged Battery capping (3.2V -> 100%) - Edge Case
    msg_over = ReceiveMessage(
        topic="02/test_device/001122334455/V/A6",
        payload=b"#20",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/A6",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg_over)
        assert sensor.native_value == 100
        assert sensor.extra_state_attributes["voltage"] == 3.2

    # Test Case 4: Deeply discharged Battery capping (2.0V -> 0%) - Edge Case
    msg_under = ReceiveMessage(
        topic="02/test_device/001122334455/V/A6",
        payload=b"#14",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/A6",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg_under)
        assert sensor.native_value == 0
        assert sensor.extra_state_attributes["voltage"] == 2.0


@pytest.mark.asyncio
async def test_device_clock_sensor() -> None:
    """Test CometWifiDeviceClock parsing behavior."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiDeviceClock(hass, entry, "test_device", "001122334455", "Test")

    subscribe_callback: Any = None
    async def mock_subscribe(hass_obj: MagicMock, topic: str, callback_func: MagicMock) -> MagicMock:
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.sensor.mqtt.async_subscribe", side_effect=mock_subscribe):
        await sensor.async_added_to_hass()

    # Happy Path: valid clock payload
    msg = ReceiveMessage(
        topic="02/test_device/001122334455/V/A4",
        payload=b"#1E0A01011A",  # Minute: 30 (0x1E), Hour: 10 (0x0A), Day: 1, Month: 1, Year: 2026
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/A4",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg)
        assert sensor.native_value == "2026-01-01 10:30"

    # Edge Case: Hour 22, Minute 45
    msg_edge = ReceiveMessage(
        topic="02/test_device/001122334455/V/A4",
        payload=b"#2D1601011A",  # Minute: 45 (0x2D), Hour: 22 (0x16), Day: 1, Month: 1, Year: 2026
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/A4",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg_edge)
        assert sensor.native_value == "2026-01-01 22:45"


@pytest.mark.asyncio
async def test_local_ip_sensor() -> None:
    """Test CometWifiLocalIP parsing behavior."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiLocalIP(hass, entry, "test_device", "001122334455", "Test")

    subscribe_callback: Any = None
    async def mock_subscribe(hass_obj: MagicMock, topic: str, callback_func: MagicMock) -> MagicMock:
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.sensor.mqtt.async_subscribe", side_effect=mock_subscribe):
        await sensor.async_added_to_hass()

    # Happy Path: valid IP config payload
    msg = ReceiveMessage(
        topic="02/test_device/001122334455/V/B6",
        payload=b"#10C000020F0142190101",  # 192.0.2.15
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/B6",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg)
        assert sensor.native_value == "192.0.2.15"


@pytest.mark.asyncio
async def test_uptime_sensor() -> None:
    """Test CometWifiUptime parsing behavior."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiUptime(hass, entry, "test_device", "001122334455", "Test")

    subscribe_callback: Any = None
    async def mock_subscribe(hass_obj: MagicMock, topic: str, callback_func: MagicMock) -> MagicMock:
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.sensor.mqtt.async_subscribe", side_effect=mock_subscribe):
        await sensor.async_added_to_hass()

    # Happy Path: valid uptime payload (e.g. 0x0100 seconds)
    msg = ReceiveMessage(
        topic="02/test_device/001122334455/V/B4",
        payload=b"#00000100",  # 256 seconds
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/B4",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg)
        assert sensor.native_value == 256


@pytest.mark.asyncio
async def test_holiday_sensor() -> None:
    """Test CometWifiHolidaySensor behavior."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiHolidaySensor(hass, entry, "test_device", "001122334455", "Test")

    subscribe_callback: Any = None
    async def mock_subscribe(hass_obj: MagicMock, topic: str, callback_func: MagicMock) -> MagicMock:
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.sensor.mqtt.async_subscribe", side_effect=mock_subscribe):
        await sensor.async_added_to_hass()

    # Happy Path: Active holiday mode
    msg_active = ReceiveMessage(
        topic="02/test_device/001122334455/V/A7",
        payload=b"#0C01061A001E061A15",  # Start: 12:00 01.06.26, End: 00:00 30.06.26, Temp: 10.5C
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/A7",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg_active)
        assert sensor.is_on is True
        assert sensor.extra_state_attributes["start_date"] == "2026-06-01 12:00"
        assert sensor.extra_state_attributes["end_date"] == "2026-06-30 00:00"
        assert sensor.extra_state_attributes["target_temperature"] == 10.5

    # Happy Path: Cleared holiday mode (all Fs)
    msg_cleared = ReceiveMessage(
        topic="02/test_device/001122334455/V/A7",
        payload=b"#FFFFFFFFFFFFFFFFFF",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/A7",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg_cleared)
        assert sensor.is_on is False
        assert sensor.extra_state_attributes == {}


@pytest.mark.asyncio
async def test_firmware_name_sensor() -> None:
    """Test CometWifiFirmwareName hex-to-ASCII decoding."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiFirmwareName(hass, entry, "test_device", "001122334455", "Test")

    subscribe_callback: Any = None

    async def mock_subscribe(hass_obj: MagicMock, topic: str, callback_func: MagicMock) -> MagicMock:
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.sensor.mqtt.async_subscribe", side_effect=mock_subscribe):
        await sensor.async_added_to_hass()

    msg = ReceiveMessage(
        topic="02/test_device/001122334455/V/B1",
        payload=b"#436F6D65742057696669205665722E20362E31",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/B1",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg)
        assert sensor.native_value == "Comet Wifi Ver. 6.1"


@pytest.mark.asyncio
async def test_wifi_mac_sensor() -> None:
    """Test CometWifiWifiMac raw string display."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiWifiMac(hass, entry, "test_device", "001122334455", "Test")

    subscribe_callback: Any = None

    async def mock_subscribe(hass_obj: MagicMock, topic: str, callback_func: MagicMock) -> MagicMock:
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.sensor.mqtt.async_subscribe", side_effect=mock_subscribe):
        await sensor.async_added_to_hass()

    msg = ReceiveMessage(
        topic="02/test_device/001122334455/V/BA",
        payload=b"#00:11:22:33:44:55",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/BA",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg)
        assert sensor.native_value == "00:11:22:33:44:55"


@pytest.mark.asyncio
async def test_ap_security_sensor() -> None:
    """Test CometWifiAPSecurity hex-to-ASCII decoding."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiAPSecurity(hass, entry, "test_device", "001122334455", "Test")

    subscribe_callback: Any = None

    async def mock_subscribe(hass_obj: MagicMock, topic: str, callback_func: MagicMock) -> MagicMock:
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.sensor.mqtt.async_subscribe", side_effect=mock_subscribe):
        await sensor.async_added_to_hass()

    msg = ReceiveMessage(
        topic="02/test_device/001122334455/V/BF",
        payload=b"#5B575041322D50534B2D43434D505D5B4553535D",
        qos=0,
        retain=False,
        subscribed_topic="02/test_device/001122334455/V/BF",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg)
        assert sensor.native_value == "[WPA2-PSK-CCMP][ESS]"
