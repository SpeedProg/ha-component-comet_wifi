"""Tests for the Eurotronic Comet Wi-Fi Binary Sensor entities."""

from collections.abc import Callable
from unittest.mock import MagicMock, patch

from homeassistant.core import HomeAssistant
import pytest

from custom_components.comet_wifi.binary_sensor import CometWifiHolidaySensor


@pytest.mark.asyncio
async def test_holiday_sensor() -> None:
    """Test CometWifiHolidaySensor behavior."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiHolidaySensor(hass, entry, "test_device", "001122334455", "Test")
    # Unique ID must use _holiday_sensor suffix to avoid collision with
    # CometWifiHolidaySwitch which uses {mac}_holiday.
    assert sensor.unique_id == "001122334455_holiday_sensor"

    listen_callback = None

    def mock_connect(
        hass_obj: HomeAssistant,
        signal: str,
        callback_func: Callable[[str], None],
    ) -> MagicMock:
        nonlocal listen_callback
        listen_callback = callback_func
        return MagicMock()

    with patch(
        "custom_components.comet_wifi.binary_sensor.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await sensor.async_added_to_hass()

    assert listen_callback is not None

    # Happy Path: Active holiday mode
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("0C01061A001E061A15")
        assert sensor.is_on is True
        assert sensor.extra_state_attributes is not None
        assert sensor.extra_state_attributes["start_date"] == "2026-06-01 12:00"
        assert sensor.extra_state_attributes["end_date"] == "2026-06-30 00:00"
        assert sensor.extra_state_attributes["target_temperature"] == 10.5

    # Happy Path: Cleared holiday mode (all Fs)
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("FFFFFFFFFFFFFFFFFF")
        assert sensor.is_on is False
        assert sensor.extra_state_attributes == {}
