"""Tests for the Eurotronic Comet Wi-Fi Number entities."""

from collections.abc import Callable
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
import pytest

from custom_components.comet_wifi.const import (
    DEFAULT_WINDOW_DURATION,
    DOMAIN,
    SENSITIVITY_MIDDLE,
    SYNC_OFFSET,
    SYNC_WINDOW_CONFIG,
    WINDOW_CONFIG_KEY,
)
from custom_components.comet_wifi.number import (
    CometWifiTempOffset,
    CometWifiWindowDuration,
)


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
async def test_temp_offset_attributes() -> None:
    """Test basic attributes of the temperature offset entity."""
    hass = MagicMock()
    entry = MagicMock()

    offset = CometWifiTempOffset(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    assert offset.translation_key == "temp_offset"
    assert offset.unique_id == "001122334455_temp_offset"
    assert offset.native_min_value == -5.0
    assert offset.native_max_value == 5.0
    assert offset.native_step == 0.5


@pytest.mark.asyncio
async def test_temp_offset_set_positive() -> None:
    """Test setting a positive offset value."""
    hass = MagicMock()
    entry = MagicMock()

    offset = CometWifiTempOffset(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        await offset.async_set_native_value(1.5)

        mock_publish.assert_any_call(
            hass, "02/test_device/001122334455/S/A2", "#03", qos=1, retain=False
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_OFFSET:08X}",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_temp_offset_set_negative() -> None:
    """Test setting a negative offset value (two's complement encoding)."""
    hass = MagicMock()
    entry = MagicMock()

    offset = CometWifiTempOffset(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        await offset.async_set_native_value(-3.0)

        # -3.0 * 2 = -6 → two's complement: -6 + 256 = 250 = 0xFA
        mock_publish.assert_any_call(
            hass, "02/test_device/001122334455/S/A2", "#FA", qos=1, retain=False
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_OFFSET:08X}",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_temp_offset_subscription_callback() -> None:
    """Test that telemetry event updates native_value correctly."""
    hass = MagicMock()
    entry = MagicMock()

    offset = CometWifiTempOffset(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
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
        "custom_components.comet_wifi.number.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await offset.async_added_to_hass()

    assert listen_callback is not None

    # +1.5°C → raw payload "03"
    with patch.object(offset, "async_write_ha_state"):
        listen_callback("03")
        assert offset.native_value == 1.5

    # -5.0°C → raw payload "F6" (two's complement: -10 + 256 = 246 = 0xF6)
    with patch.object(offset, "async_write_ha_state"):
        listen_callback("F6")
        assert offset.native_value == -5.0


@pytest.mark.asyncio
async def test_window_duration_subscription_callback() -> None:
    """Test that telemetry event updates duration and caches sensitivity."""
    mac = "001122334455"
    hass = init_hass_shared(mac)
    entry = MagicMock()
    duration = CometWifiWindowDuration(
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
        "custom_components.comet_wifi.number.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await duration.async_added_to_hass()

    assert listen_callback is not None

    # Payload: sensitivity=0C (Insensitive), duration=30
    with patch.object(duration, "async_write_ha_state"):
        listen_callback("0C1E")
        assert duration.native_value == 30.0
        # Subsequent write should use cached 0C, not default 08
        with patch(
            "custom_components.comet_wifi.helpers.mqtt.async_publish",
            new_callable=AsyncMock,
        ) as mock_publish:
            await duration.async_set_native_value(45.0)
            mock_publish.assert_any_call(
                hass, "02/test_device/001122334455/S/A5", "#0C2D", qos=1, retain=False
            )

    assert duration.translation_key == "window_duration"
    assert duration.unique_id == "001122334455_window_duration"
    assert duration.native_min_value == 10.0
    assert duration.native_max_value == 60.0
    assert duration.native_step == 1.0


@pytest.mark.asyncio
async def test_window_duration_set_value() -> None:
    """Test setting window duration publishes combined payload with cached sensitivity."""
    hass = init_hass_shared("001122334455")
    entry = MagicMock()

    duration = CometWifiWindowDuration(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        await duration.async_set_native_value(45.0)

        # Default sensitivity is "Middle" → 0x08, 45 min = 0x2D
        mock_publish.assert_any_call(
            hass, "02/test_device/001122334455/S/A5", "#082D", qos=1, retain=False
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_WINDOW_CONFIG:08X}",
            qos=1,
            retain=False,
        )
