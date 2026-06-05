"""Tests for the Eurotronic Comet Wi-Fi Number entities."""

from unittest.mock import AsyncMock, MagicMock, patch

from comet_wifi.const import SYNC_OFFSET, SYNC_WINDOW_CONFIG
from comet_wifi.number import CometWifiTempOffset, CometWifiWindowDuration
from homeassistant.components.mqtt import ReceiveMessage
import pytest


@pytest.mark.asyncio
async def test_temp_offset_attributes() -> None:
    """Test basic attributes of the temperature offset entity."""
    hass = MagicMock()
    entry = MagicMock()

    offset = CometWifiTempOffset(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    assert offset.name == "Temperature Offset"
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
        "comet_wifi.number.mqtt.async_publish", new_callable=AsyncMock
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
        "comet_wifi.number.mqtt.async_publish", new_callable=AsyncMock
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
    """Test that subscription callback updates native_value correctly."""
    hass = MagicMock()
    entry = MagicMock()

    offset = CometWifiTempOffset(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    subscribe_callback = None

    async def mock_subscribe(hass_obj, topic, callback_func):
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.number.mqtt.async_subscribe", side_effect=mock_subscribe):
        await offset.async_added_to_hass()

    assert subscribe_callback is not None

    # +1.5°C → payload 0x03
    msg = ReceiveMessage(
        topic="02/test_device/001122334455/+/A2",
        payload=b"#03",
        qos=0,
        retain=False,
        subscribed_topic="02/+/001122334455/+/A2",
        timestamp=0.0,
    )
    with patch.object(offset, "async_write_ha_state"):
        subscribe_callback(msg)
        assert offset.native_value == 1.5

    # -5.0°C → payload 0xF6 (two's complement: -10 + 256 = 246 = 0xF6)
    msg_neg = ReceiveMessage(
        topic="02/test_device/001122334455/+/A2",
        payload=b"#F6",
        qos=0,
        retain=False,
        subscribed_topic="02/+/001122334455/+/A2",
        timestamp=0.0,
    )
    with patch.object(offset, "async_write_ha_state"):
        subscribe_callback(msg_neg)
        assert offset.native_value == -5.0


@pytest.mark.asyncio
async def test_window_duration_attributes() -> None:
    """Test basic attributes of the window duration entity."""
    hass = MagicMock()
    entry = MagicMock()

    duration = CometWifiWindowDuration(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    assert duration.name == "Window Open Duration"
    assert duration.unique_id == "001122334455_window_duration"
    assert duration.native_min_value == 10.0
    assert duration.native_max_value == 60.0
    assert duration.native_step == 1.0


@pytest.mark.asyncio
async def test_window_duration_set_value() -> None:
    """Test setting window duration publishes combined payload with cached sensitivity."""
    hass = MagicMock()
    entry = MagicMock()

    duration = CometWifiWindowDuration(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch(
        "comet_wifi.number.mqtt.async_publish", new_callable=AsyncMock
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


@pytest.mark.asyncio
async def test_window_duration_subscription_callback() -> None:
    """Test that subscription callback updates duration and caches sensitivity."""
    hass = MagicMock()
    entry = MagicMock()

    duration = CometWifiWindowDuration(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    subscribe_callback = None

    async def mock_subscribe(hass_obj, topic, callback_func):
        nonlocal subscribe_callback
        subscribe_callback = callback_func
        return MagicMock()

    with patch("comet_wifi.number.mqtt.async_subscribe", side_effect=mock_subscribe):
        await duration.async_added_to_hass()

    assert subscribe_callback is not None

    # Payload: sensitivity=0C (Insensitive), duration=30
    msg = ReceiveMessage(
        topic="02/test_device/001122334455/+/A5",
        payload=b"#0C1E",
        qos=0,
        retain=False,
        subscribed_topic="02/+/001122334455/+/A5",
        timestamp=0.0,
    )
    with patch.object(duration, "async_write_ha_state"):
        subscribe_callback(msg)
        assert duration.native_value == 30.0
        # Subsequent write should use cached 0C, not default 08
        with patch(
            "comet_wifi.number.mqtt.async_publish", new_callable=AsyncMock
        ) as mock_publish:
            await duration.async_set_native_value(45.0)
            mock_publish.assert_any_call(
                hass, "02/test_device/001122334455/S/A5", "#0C2D", qos=1, retain=False
            )
