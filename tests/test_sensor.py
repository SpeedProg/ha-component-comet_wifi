"""Tests for the Eurotronic Comet Wi-Fi Sensor entities."""

from collections.abc import Callable
from unittest.mock import MagicMock, patch

from homeassistant.core import HomeAssistant
import pytest

from custom_components.comet_wifi.sensor import (
    CometWifiAPSecurity,
    CometWifiBatterySensor,
    CometWifiDeviceClock,
    CometWifiFirmwareName,
    CometWifiLocalIP,
    CometWifiOperatingMode,
    CometWifiWifiMac,
)


@pytest.mark.asyncio
async def test_operating_mode_sensor_states() -> None:
    """Test CometWifiOperatingMode behavior across various operating modes."""
    hass = MagicMock()
    entry = MagicMock()

    sensor = CometWifiOperatingMode(
        hass=hass,
        entry=entry,
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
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
        "custom_components.comet_wifi.sensor.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await sensor.async_added_to_hass()

    assert listen_callback is not None

    # Test Case 1: Normal mode (Happy Path)
    with patch.object(sensor, "async_write_ha_state") as mock_write_state:
        listen_callback("0000")
        assert sensor.native_value == "normal"
        mock_write_state.assert_called_once()

    # Test Case 2: Calibration Active (0x0006)
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("0006")
        assert sensor.native_value == "calibration_active"

    # Test Case 3: Calibration Active (0x0007 - New Discovery)
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("0007")
        assert sensor.native_value == "calibration_active"

    # Test Case 4: Keylock Active (0x0040 - Non-fault Status update)
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("0040")
        assert sensor.native_value == "keylock_active"

    # Test Case 5: Unmapped code (Edge Case) — should be unknown with raw mode code in attributes
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("0099")
        assert sensor.native_value == "unknown"
        assert sensor.extra_state_attributes is not None
        assert sensor.extra_state_attributes["raw_mode_code"] == "0099"


@pytest.mark.asyncio
async def test_battery_sensor() -> None:
    """Test CometWifiBatterySensor direct hex percentage decoding."""
    hass = MagicMock()
    entry = MagicMock()

    sensor = CometWifiBatterySensor(
        hass=hass,
        entry=entry,
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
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
        "custom_components.comet_wifi.sensor.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await sensor.async_added_to_hass()

    assert listen_callback is not None

    # Test Case 1: 30% battery - Happy Path
    with patch.object(sensor, "async_write_ha_state") as mock_write_state:
        listen_callback("1E")
        assert sensor.native_value == 30
        mock_write_state.assert_called_once()

    # Test Case 2: 25% battery - Happy Path
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("19")
        assert sensor.native_value == 25

    # Test Case 3: Over 100% capping to 100% - Edge Case
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("6E")
        assert sensor.native_value == 100

    # Test Case 4: 20% battery - Happy Path
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("14")
        assert sensor.native_value == 20


@pytest.mark.asyncio
async def test_device_clock_sensor() -> None:
    """Test CometWifiDeviceClock parsing behavior."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiDeviceClock(hass, entry, "test_device", "001122334455", "Test")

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
        "custom_components.comet_wifi.sensor.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await sensor.async_added_to_hass()

    assert listen_callback is not None

    # Happy Path: valid clock payload
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("1E0A01011A")
        assert sensor.native_value is not None
        assert sensor.native_value.tzinfo is not None
        assert sensor.native_value.year == 2026
        assert sensor.native_value.month == 1
        assert sensor.native_value.day == 1

    # Edge Case: Hour 22, Minute 45
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("2D1601011A")
        assert sensor.native_value is not None
        assert sensor.native_value.tzinfo is not None
        assert sensor.native_value.year == 2026


@pytest.mark.asyncio
async def test_local_ip_sensor() -> None:
    """Test CometWifiLocalIP parsing behavior."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiLocalIP(hass, entry, "test_device", "001122334455", "Test")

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
        "custom_components.comet_wifi.sensor.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await sensor.async_added_to_hass()

    assert listen_callback is not None

    # Happy Path: valid IP config payload
    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("10C000020F0142190101")
        assert sensor.native_value == "192.0.2.15"


@pytest.mark.asyncio
async def test_firmware_name_sensor() -> None:
    """Test CometWifiFirmwareName hex-to-ASCII decoding."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiFirmwareName(hass, entry, "test_device", "001122334455", "Test")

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
        "custom_components.comet_wifi.sensor.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await sensor.async_added_to_hass()

    assert listen_callback is not None

    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("436F6D65742057696669205665722E20362E31")
        assert sensor.native_value == "Comet Wifi Ver. 6.1"


@pytest.mark.asyncio
async def test_wifi_mac_sensor() -> None:
    """Test CometWifiWifiMac raw string display."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiWifiMac(hass, entry, "test_device", "001122334455", "Test")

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
        "custom_components.comet_wifi.sensor.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await sensor.async_added_to_hass()

    assert listen_callback is not None

    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("00:11:22:33:44:55")
        assert sensor.native_value == "00:11:22:33:44:55"


@pytest.mark.asyncio
async def test_ap_security_sensor() -> None:
    """Test CometWifiAPSecurity hex-to-ASCII decoding."""
    hass = MagicMock()
    entry = MagicMock()
    sensor = CometWifiAPSecurity(hass, entry, "test_device", "001122334455", "Test")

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
        "custom_components.comet_wifi.sensor.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await sensor.async_added_to_hass()

    assert listen_callback is not None

    with patch.object(sensor, "async_write_ha_state"):
        listen_callback("5B575041322D50534B2D43434D505D5B4553535D")
        assert sensor.native_value == "[WPA2-PSK-CCMP][ESS]"
