"""Tests for the Eurotronic Comet Wi-Fi Select entities."""

from collections.abc import Callable
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
import pytest

from custom_components.comet_wifi.const import (
    DEFAULT_WINDOW_DURATION,
    DOMAIN,
    SENSITIVITY_MIDDLE,
    SYNC_WINDOW_CONFIG,
    WINDOW_CONFIG_KEY,
)
from custom_components.comet_wifi.select import CometWifiWindowSensitivity


def init_hass_shared(mac: str) -> MagicMock:
    """Set up hass with shared window config state in hass.data."""
    hass = MagicMock()
    hass.data = {
        DOMAIN: {
            WINDOW_CONFIG_KEY: {
                mac: {
                    "sensitivity_byte": SENSITIVITY_MIDDLE,
                    "duration_minutes": DEFAULT_WINDOW_DURATION,
                }
            }
        }
    }
    return hass


@pytest.mark.asyncio
async def test_window_sensitivity_attributes() -> None:
    """Test basic attributes of the window sensitivity select entity."""
    hass = MagicMock()
    entry = MagicMock()

    sens = CometWifiWindowSensitivity(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    assert sens.translation_key == "window_sensitivity"
    assert sens.unique_id == "001122334455_window_sensitivity"
    assert sens.options == ["very_sensitive", "middle", "insensitive", "off"]


@pytest.mark.asyncio
async def test_window_sensitivity_select_option() -> None:
    """Test that selecting a sensitivity publishes combined payload with cached duration."""
    hass = init_hass_shared("001122334455")
    entry = MagicMock()

    sens = CometWifiWindowSensitivity(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        await sens.async_select_option("insensitive")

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
    hass = init_hass_shared("001122334455")
    entry = MagicMock()

    sens = CometWifiWindowSensitivity(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        await sens.async_select_option("off")

        # Default duration is 30 minutes (0x1E), Off = 80
        mock_publish.assert_any_call(
            hass, "02/test_device/001122334455/S/A5", "#801E", qos=1, retain=False
        )


@pytest.mark.asyncio
async def test_window_sensitivity_subscription_callback() -> None:
    """Test that telemetry event updates current_option and caches duration."""
    mac = "001122334455"
    hass = init_hass_shared(mac)
    entry = MagicMock()

    sens = CometWifiWindowSensitivity(
        hass, entry, "test_device", mac, "Test Thermostat"
    )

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
        "custom_components.comet_wifi.select.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await sens.async_added_to_hass()

    assert listen_callback is not None

    # Payload: sensitivity=0C (Insensitive), duration=45
    with patch.object(sens, "async_write_ha_state"):
        listen_callback("0C2D")
        assert sens.current_option == "insensitive"
        # Subsequent write should use cached duration 45 (0x2D), not default 30
        with patch(
            "custom_components.comet_wifi.helpers.mqtt.async_publish",
            new_callable=AsyncMock,
        ) as mock_publish:
            await sens.async_select_option("very_sensitive")
            # Very Sensitive = 04, duration = 45 = 0x2D
            mock_publish.assert_any_call(
                hass, "02/test_device/001122334455/S/A5", "#042D", qos=1, retain=False
            )
