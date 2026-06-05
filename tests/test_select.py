"""Tests for the Eurotronic Comet Wi-Fi Select entities."""

from unittest.mock import AsyncMock, MagicMock, patch

from comet_wifi.const import SYNC_WINDOW_CONFIG
from comet_wifi.select import CometWifiWindowSensitivity
from homeassistant.components.mqtt import ReceiveMessage
import pytest


@pytest.mark.asyncio
async def test_window_sensitivity_attributes() -> None:
    """Test basic attributes of the window sensitivity select entity."""
    hass = MagicMock()
    entry = MagicMock()

    sens = CometWifiWindowSensitivity(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    assert sens.name == "Window Sensitivity"
    assert sens.unique_id == "001122334455_window_sensitivity"
    assert sens.options == ["Very Sensitive", "Middle", "Insensitive", "Off"]


@pytest.mark.asyncio
async def test_window_sensitivity_select_option() -> None:
    """Test that selecting a sensitivity publishes combined payload with cached duration."""
    hass = MagicMock()
    entry = MagicMock()

    sens = CometWifiWindowSensitivity(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch(
        "comet_wifi.select.mqtt.async_publish", new_callable=AsyncMock
    ) as mock_publish:
        await sens.async_select_option("Insensitive")

        # Default duration is 30 minutes (0x1E), Insensitive = 0C
        mock_publish.assert_any_call(
            hass, "02/test_device/001122334455/S/A5", "#0C1E", qos=1, retain=False
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_WINDOW_CONFIG:08X}",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_window_sensitivity_select_off() -> None:
    """Test selecting Off sensitivity publishes correct payload."""
    hass = MagicMock()
    entry = MagicMock()

    sens = CometWifiWindowSensitivity(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch(
        "comet_wifi.select.mqtt.async_publish", new_callable=AsyncMock
    ) as mock_publish:
        await sens.async_select_option("Off")

        # Default duration is 30 minutes (0x1E), Off = 80
        mock_publish.assert_any_call(
            hass, "02/test_device/001122334455/S/A5", "#801E", qos=1, retain=False
        )


@pytest.mark.asyncio
async def test_window_sensitivity_subscription_callback() -> None:
    """Test that subscription callback updates current_option and caches duration."""
    hass = MagicMock()
    entry = MagicMock()

    sens = CometWifiWindowSensitivity(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    subscribe_callback = None

    async def mock_subscribe(hass_obj, topic, callback_func):
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.select.mqtt.async_subscribe", side_effect=mock_subscribe):
        await sens.async_added_to_hass()

    assert subscribe_callback is not None

    # Payload: sensitivity=0C (Insensitive), duration=45
    msg = ReceiveMessage(
        topic="02/test_device/001122334455/+/A5",
        payload=b"#0C2D",
        qos=0,
        retain=False,
        subscribed_topic="02/+/001122334455/+/A5",
        timestamp=0.0,
    )
    with patch.object(sens, "async_write_ha_state"):
        subscribe_callback(msg)
        assert sens.current_option == "Insensitive"

        # Subsequent write should use cached duration 45 (0x2D), not default 30
        with patch(
            "comet_wifi.select.mqtt.async_publish", new_callable=AsyncMock
        ) as mock_publish:
            await sens.async_select_option("Very Sensitive")
            # Very Sensitive = 04, duration = 45 = 0x2D
            mock_publish.assert_any_call(
                hass, "02/test_device/001122334455/S/A5", "#042D", qos=1, retain=False
            )
