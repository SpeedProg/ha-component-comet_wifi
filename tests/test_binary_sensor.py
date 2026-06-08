"""Tests for the Eurotronic Comet Wi-Fi Binary Sensor entities."""

from collections.abc import Callable
from unittest.mock import MagicMock, patch

from comet_wifi.binary_sensor import CometWifiHolidaySensor
from homeassistant.core import Event
import pytest


def make_telemetry_event(mac: str, suffix: str, payload_raw: str) -> MagicMock:
    """Helper to create a mock telemetry event."""
    event = MagicMock()
    event.data = {"mac": mac, "suffix": suffix, "payload_raw": payload_raw}
    return event


@pytest.mark.asyncio
async def test_holiday_sensor() -> None:
    """Test CometWifiHolidaySensor behavior."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiHolidaySensor(hass, entry, "test_device", "001122334455", "Test")

    listen_callback: Callable[[Event], None] | None = None

    def mock_listen(event_type: str, callback_func: Callable[[Event], None]) -> MagicMock:
        nonlocal listen_callback
        listen_callback = callback_func
        return MagicMock()

    hass.bus.async_listen = MagicMock(side_effect=mock_listen)
    await sensor.async_added_to_hass()

    assert listen_callback is not None

    # Happy Path: Active holiday mode
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback(
            make_telemetry_event("001122334455", "A7", "0C01061A001E061A15")
        )
        assert sensor.is_on is True
        assert sensor.extra_state_attributes is not None
        assert sensor.extra_state_attributes["start_date"] == "2026-06-01 12:00"
        assert sensor.extra_state_attributes["end_date"] == "2026-06-30 00:00"
        assert sensor.extra_state_attributes["target_temperature"] == 10.5

    # Happy Path: Cleared holiday mode (all Fs)
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback(
            make_telemetry_event("001122334455", "A7", "FFFFFFFFFFFFFFFFFF")
        )
        assert sensor.is_on is False
        assert sensor.extra_state_attributes == {}
