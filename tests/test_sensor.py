"""Tests for the Eurotronic Comet Wi-Fi Sensor and Binary Sensor entities."""

from unittest.mock import MagicMock, patch
import pytest

from homeassistant.components.mqtt import ReceiveMessage
from comet_wifi.sensor import CometWifiFaultSensor, CometWifiBatterySensor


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
