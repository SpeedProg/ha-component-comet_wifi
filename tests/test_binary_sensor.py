"""Tests for the Eurotronic Comet Wi-Fi Binary Sensor entities."""

from unittest.mock import MagicMock, patch

from comet_wifi.binary_sensor import CometWifiHolidaySensor
from homeassistant.components.mqtt import ReceiveMessage
import pytest


@pytest.mark.asyncio
async def test_holiday_sensor() -> None:
    """Test CometWifiHolidaySensor behavior."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiHolidaySensor(hass, entry, "test_device", "001122334455", "Test")

    subscribe_callback = None

    async def mock_subscribe(
        hass_obj: MagicMock, topic: str, callback_func: MagicMock
    ) -> MagicMock:
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch(
        "comet_wifi.binary_sensor.mqtt.async_subscribe", side_effect=mock_subscribe
    ):
        await sensor.async_added_to_hass()

    # Happy Path: Active holiday mode
    msg_active = ReceiveMessage(
        topic="02/test_device/001122334455/V/A7",
        payload=b"#0C01061A001E061A15",  # Start: 12:00 01.06.26, End: 00:00 30.06.26, Temp: 10.5C
        qos=0,
        retain=False,
        subscribed_topic="02/+/001122334455/V/A7",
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
        subscribed_topic="02/+/001122334455/V/A7",
        timestamp=0.0,
    )
    with patch.object(sensor, "async_write_ha_state"):
        subscribe_callback(msg_cleared)
        assert sensor.is_on is False
        assert sensor.extra_state_attributes == {}
