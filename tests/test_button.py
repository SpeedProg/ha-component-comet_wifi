"""Tests for the Eurotronic Comet Wi-Fi Button entities."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.comet_wifi.button import (
    CometWifiClearScheduleButton,
    CometWifiDeprovisionButton,
)
from custom_components.comet_wifi.const import SYNC_MASK_A3, SYNC_SETTINGS


@pytest.mark.asyncio
async def test_clear_schedule_button_name_and_id() -> None:
    """Test basic attributes of the clear schedule button."""
    hass = MagicMock()
    entry = MagicMock()

    button = CometWifiClearScheduleButton(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    assert button.translation_key == "clear_schedule"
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
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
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


@pytest.mark.asyncio
async def test_factory_reset_button_name_and_id() -> None:
    """Test basic attributes of the factory reset button."""
    hass = MagicMock()
    entry = MagicMock()

    button = CometWifiDeprovisionButton(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    assert button.translation_key == "factory_reset"
    assert button.unique_id == "001122334455_factory_reset"
    assert button.icon == "mdi:factory"


@pytest.mark.asyncio
async def test_factory_reset_button_press_publishes_correct_payloads() -> None:
    """Test that async_press publishes the deprovision payload and SYNC_MASK_A3."""
    hass = MagicMock()
    entry = MagicMock()

    button = CometWifiDeprovisionButton(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        await button.async_press()

        # Verify deprovision payload published to A3 at QoS 2
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/A3",
            "#0000100000",
            qos=2,
            retain=False,
        )

        # Verify SYNC_MASK_A3 published to AF at QoS 1
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_MASK_A3:08X}",
            qos=1,
            retain=False,
        )
