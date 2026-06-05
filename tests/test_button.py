"""Tests for the Eurotronic Comet Wi-Fi Button entities."""

from unittest.mock import AsyncMock, MagicMock, patch

from comet_wifi.button import CometWifiClearScheduleButton
from comet_wifi.const import SYNC_SETTINGS
import pytest


@pytest.mark.asyncio
async def test_clear_schedule_button_name_and_id() -> None:
    """Test basic attributes of the clear schedule button."""
    hass = MagicMock()
    entry = MagicMock()

    button = CometWifiClearScheduleButton(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    assert button.name == "Clear Heating Schedules"
    assert button.unique_id == "001122334455_clear_schedule"
    assert button.icon == "mdi:calendar-remove"


@pytest.mark.asyncio
async def test_clear_schedule_button_press_publishes_correct_payloads() -> None:
    """Test that async_press publishes the delete mask and SYNC_SETTINGS."""
    hass = MagicMock()
    entry = MagicMock()

    button = CometWifiClearScheduleButton(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch(
        "comet_wifi.helpers.mqtt.async_publish", new_callable=AsyncMock
    ) as mock_publish:
        await button.async_press()

        # Verify delete mask published to A3
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/A3",
            "#0000200000",
            qos=1,
            retain=False,
        )

        # Verify SYNC_SETTINGS published to AF
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_SETTINGS:08X}",
            qos=1,
            retain=False,
        )
