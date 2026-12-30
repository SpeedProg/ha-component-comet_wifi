"""Tests for the Eurotronic Comet Wi-Fi Device Tracker entity."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

from homeassistant.components.device_tracker.const import SourceType
import pytest

from custom_components.comet_wifi.const import (
    NAMESPACE_SET,
    NAMESPACE_VALUE,
    OFFLINE_TIMEOUT,
    TOPIC_COMM_TEST,
    TOPIC_TARGET_TEMP,
)
from custom_components.comet_wifi.device_tracker import CometWifiDeviceTracker


@pytest.mark.asyncio
async def test_device_tracker_attributes() -> None:
    """Test basic attributes of the device tracker entity."""
    hass = MagicMock()
    entry = MagicMock()

    tracker = CometWifiDeviceTracker(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    assert tracker.translation_key == "connectivity"
    assert tracker.unique_id == "001122334455_tracker"
    assert tracker.source_type == SourceType.ROUTER
    assert tracker.is_connected is False
    assert tracker.location_name == "not_home"


@pytest.mark.asyncio
async def test_device_tracker_update_last_seen() -> None:
    """Test that _update_last_seen marks device online and writes state."""
    hass = MagicMock()
    hass.data = {}
    entry = MagicMock()

    tracker = CometWifiDeviceTracker(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch.object(tracker, "async_write_ha_state") as mock_write_state:
        tracker._update_last_seen()

    assert tracker.is_connected is True
    assert tracker.location_name == "home"
    assert tracker._last_seen is not None
    mock_write_state.assert_called_once()


@pytest.mark.asyncio
async def test_device_tracker_mark_offline() -> None:
    """Test that _mark_offline marks device offline and writes state."""
    hass = MagicMock()
    entry = MagicMock()

    tracker = CometWifiDeviceTracker(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    # Start online
    tracker._is_online = True

    with patch.object(tracker, "async_write_ha_state") as mock_write_state:
        tracker._mark_offline()

    assert tracker.is_connected is False
    assert tracker.location_name == "not_home"
    mock_write_state.assert_called_once()


@pytest.mark.asyncio
async def test_device_tracker_mark_offline_idempotent() -> None:
    """Test that _mark_offline is a no-op when already offline."""
    hass = MagicMock()
    entry = MagicMock()

    tracker = CometWifiDeviceTracker(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch.object(tracker, "async_write_ha_state") as mock_write_state:
        tracker._mark_offline()

    assert tracker.is_connected is False
    # Still writes state because last_seen is updated
    mock_write_state.assert_called_once()


@pytest.mark.asyncio
async def test_device_tracker_check_offline_no_last_seen() -> None:
    """Test _check_offline when no last_seen is set — no transition."""
    hass = MagicMock()
    entry = MagicMock()

    tracker = CometWifiDeviceTracker(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch.object(tracker, "async_write_ha_state") as mock_write_state:
        tracker._check_offline(MagicMock())

    assert tracker.is_connected is False
    mock_write_state.assert_not_called()


@pytest.mark.asyncio
async def test_device_tracker_check_offline_recent_seen() -> None:
    """Test _check_offline when last_seen is recent — no transition."""
    hass = MagicMock()
    entry = MagicMock()

    tracker = CometWifiDeviceTracker(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    now = datetime.now(UTC)
    tracker._is_online = True
    tracker._last_seen = now

    with (
        patch(
            "custom_components.comet_wifi.device_tracker.dt_util.utcnow",
            return_value=now,
        ),
        patch.object(tracker, "async_write_ha_state") as mock_write_state,
    ):
        tracker._check_offline(MagicMock())

    assert tracker.is_connected is True
    mock_write_state.assert_not_called()


@pytest.mark.asyncio
async def test_device_tracker_check_offline_timed_out() -> None:
    """Test _check_offline transitions offline when timeout exceeded."""
    hass = MagicMock()
    entry = MagicMock()

    tracker = CometWifiDeviceTracker(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    now = datetime.now(UTC)
    tracker._is_online = True
    tracker._last_seen = now - OFFLINE_TIMEOUT - timedelta(minutes=1)

    with (
        patch(
            "custom_components.comet_wifi.device_tracker.dt_util.utcnow",
            return_value=now,
        ),
        patch.object(tracker, "async_write_ha_state") as mock_write_state,
    ):
        tracker._check_offline(MagicMock())

    assert tracker.is_connected is False
    mock_write_state.assert_called_once()


@pytest.mark.asyncio
async def test_device_tracker_handle_device_seen_online() -> None:
    """Test _handle_telemetry with non-COMM-LOSS calls _update_last_seen."""
    hass = MagicMock()
    entry = MagicMock()

    tracker = CometWifiDeviceTracker(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch.object(tracker, "_update_last_seen") as mock_update:
        tracker._handle_telemetry((NAMESPACE_VALUE, TOPIC_TARGET_TEMP, "28"))
        mock_update.assert_called_once()


@pytest.mark.asyncio
async def test_device_tracker_handle_device_seen_offline() -> None:
    """Test _handle_telemetry with COMM-LOSS payload calls _mark_offline."""
    hass = MagicMock()
    entry = MagicMock()

    tracker = CometWifiDeviceTracker(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with patch.object(tracker, "_mark_offline") as mock_offline:
        tracker._handle_telemetry((NAMESPACE_SET, TOPIC_COMM_TEST, "COMM-LOSS"))
        mock_offline.assert_called_once()


@pytest.mark.asyncio
async def test_device_tracker_subscribes_to_event() -> None:
    """Test that async_added_to_hass subscribes to the dispatcher signal."""
    hass = MagicMock()
    entry = MagicMock()

    tracker = CometWifiDeviceTracker(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    with (
        patch(
            "custom_components.comet_wifi.device_tracker.async_track_time_interval",
            return_value=lambda: None,
        ),
        patch(
            "custom_components.comet_wifi.device_tracker.async_dispatcher_connect"
        ) as mock_connect,
    ):
        await tracker.async_added_to_hass()

    mock_connect.assert_called_once_with(
        hass, "comet_wifi_telemetry_001122334455", tracker._handle_telemetry
    )
