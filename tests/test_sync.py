"""Tests for the Eurotronic Comet Wi-Fi 32-bit register-to-bit sync mechanism."""

from datetime import time
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.mqtt import ReceiveMessage
from homeassistant.config_entries import ConfigEntry
import pytest

from custom_components.comet_wifi import async_setup, async_setup_entry
from custom_components.comet_wifi.climate import CometWifiClimate
from custom_components.comet_wifi.const import (
    DEFAULT_WINDOW_DURATION,
    DOMAIN,
    NAMESPACE_SET,
    NAMESPACE_VALUE,
    SENSITIVITY_MIDDLE,
    SYNC_ALL,
    SYNC_OFFSET,
    SYNC_SETTINGS,
    SYNC_TEMP_MODE,
    SYNC_WINDOW_CONFIG,
    WINDOW_CONFIG_KEY,
)
from custom_components.comet_wifi.number import (
    CometWifiTempOffset,
    CometWifiWindowDuration,
)
from custom_components.comet_wifi.select import CometWifiWindowSensitivity
from custom_components.comet_wifi.switch import CometWifiSwitch


@pytest.mark.asyncio
async def test_climate_target_temp_sync() -> None:
    """Test that setting target temperature publishes SYNC_TEMP_MODE formatted payload."""
    hass = MagicMock()
    entry = MagicMock()

    climate = CometWifiClimate(
        entry=entry,
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
    )
    climate.hass = hass

    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        # Happy Path: Set target temperature
        await climate.async_set_temperature(temperature=21.5)

        # Expected target temp: 21.5 * 2 = 43 -> 2B in hex
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/A0",
            "#2B",
            qos=1,
            retain=False,
        )
        # Expected sync: SYNC_TEMP_MODE formatted
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_TEMP_MODE:08X}",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_climate_preset_mode_sync() -> None:
    """Test that setting preset mode publishes SYNC_TEMP_MODE formatted payload."""
    hass = MagicMock()
    entry = MagicMock()

    climate = CometWifiClimate(
        entry=entry,
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
    )
    climate.hass = hass

    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        # Happy Path: Set preset mode to Window Open
        await climate.async_set_preset_mode("Window Open")

        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/BD",
            "#0010",
            qos=1,
            retain=False,
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_TEMP_MODE:08X}",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_temp_offset_sync() -> None:
    """Test that setting calibration offset publishes SYNC_OFFSET formatted payload."""
    hass = MagicMock()
    entry = MagicMock()

    offset = CometWifiTempOffset(
        hass=hass,
        entry=entry,
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
    )

    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        # Happy Path: Set offset to +1.5 C (3 = 03)
        await offset.async_set_native_value(1.5)

        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/A2",
            "#03",
            qos=1,
            retain=False,
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_OFFSET:08X}",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_window_duration_sync() -> None:
    """Test that setting window open duration publishes SYNC_WINDOW_CONFIG formatted payload."""
    hass = MagicMock()
    entry = MagicMock()
    mac = "001122334455"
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

    duration = CometWifiWindowDuration(
        hass=hass,
        entry=entry,
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
    )

    # Use default sensitivity cached: Middle -> 08
    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        # Happy Path: Set duration to 45 minutes (0x2D)
        await duration.async_set_native_value(45.0)

        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/A5",
            "#082D",
            qos=1,
            retain=False,
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_WINDOW_CONFIG:08X}",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_window_sensitivity_sync() -> None:
    """Test that setting window open sensitivity publishes SYNC_WINDOW_CONFIG formatted payload."""
    hass = MagicMock()
    entry = MagicMock()
    mac_sens = "001122334455"
    hass.data = {
        DOMAIN: {
            WINDOW_CONFIG_KEY: {
                mac_sens: {
                    "sensitivity_byte": SENSITIVITY_MIDDLE,
                    "duration_minutes": DEFAULT_WINDOW_DURATION,
                }
            }
        }
    }

    sensitivity = CometWifiWindowSensitivity(
        hass=hass,
        entry=entry,
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
    )

    # Use default duration cached: 30 minutes -> 1E
    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        # Happy Path: Set sensitivity to Insensitive (0C)
        await sensitivity.async_select_option("insensitive")

        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/A5",
            "#0C1E",
            qos=1,
            retain=False,
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_WINDOW_CONFIG:08X}",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_switch_toggle_sync() -> None:
    """Test that toggling switch publishes SYNC_SETTINGS formatted payload."""
    hass = MagicMock()
    entry = MagicMock()

    switch = CometWifiSwitch(
        hass=hass,
        entry=entry,
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
        key="lock",
        bitmask=0x0400,
        on_payload="#0408000000",
        off_payload="#0004000000",
    )

    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        # Happy Path: Turn switch ON
        await switch.async_turn_on()

        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/A3",
            "#0408000000",
            qos=1,
            retain=False,
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_SETTINGS:08X}",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_startup_and_force_refresh_sync() -> None:
    """Test that config entry setup and force_refresh service publish SYNC_ALL formatted payload."""
    hass = MagicMock()
    hass.data = {"frontend_extra_module_url": set()}
    hass.services = MagicMock()
    hass.services.has_service = MagicMock(return_value=False)
    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()

    entry = MagicMock(spec=ConfigEntry)
    entry.entry_id = "test_entry"
    entry.data = {
        "mqtt_username": "test_device",
        "mac_address": "001122334455",
        "name": "Test Thermostat",
    }
    entry.options = {}

    with (
        patch(
            "custom_components.comet_wifi.mqtt.async_publish", new_callable=AsyncMock
        ) as mock_publish,
        patch(
            "custom_components.comet_wifi.mqtt.async_subscribe", new_callable=AsyncMock
        ),
    ):
        # Component setup registers services
        await async_setup(hass, {})

        # Happy Path: Config entry setup
        await async_setup_entry(hass, entry)

        # Verify startup sync publishes SYNC_ALL
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_ALL:08X}",
            qos=1,
            retain=False,
        )

        # Retrieve registered force_refresh service callback
        service_calls = hass.services.async_register.call_args_list
        force_refresh_call = None
        for call in service_calls:
            if call[0][1] == "force_refresh":
                force_refresh_call = call[0][2]
                break

        assert force_refresh_call is not None

        # Simulate force refresh service call
        mock_publish.reset_mock()
        service_call_obj = MagicMock()
        service_call_obj.data = {"entity_id": "climate.test_thermostat"}

        with patch(
            "custom_components.comet_wifi._async_get_device_info",
            return_value=("test_device", "001122334455"),
        ):
            await force_refresh_call(service_call_obj)

        mock_publish.assert_called_once_with(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_ALL:08X}",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_comm_test_boot_sync() -> None:
    """Test that boot #COMM-TEST payload triggers a delayed SYNC_ALL sync."""
    hass = MagicMock()
    hass.data = {}
    hass.services = MagicMock()
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()

    subscribe_callback = None

    async def mock_subscribe(
        hass_obj: MagicMock, topic: str, callback_func: MagicMock
    ) -> MagicMock:
        nonlocal subscribe_callback
        if topic == "02/+/+/S/XX":
            subscribe_callback = callback_func
        return MagicMock()

    with (
        patch(
            "custom_components.comet_wifi.mqtt.async_publish", new_callable=AsyncMock
        ),
        patch(
            "custom_components.comet_wifi.mqtt.async_subscribe",
            side_effect=mock_subscribe,
        ),
        patch(
            "custom_components.comet_wifi.async_track_utc_time_change",
            return_value=MagicMock(),
        ),
    ):
        await async_setup(hass, {})

    assert subscribe_callback is not None, (
        "COMM-TEST reflector subscription not captured"
    )

    msg = ReceiveMessage(
        topic="02/test_device/001122334455/S/XX",
        payload=b"#COMM-TEST",
        qos=0,
        retain=False,
        subscribed_topic="02/+/+/S/XX",
        timestamp=0.0,
    )

    with (
        patch(
            "custom_components.comet_wifi.mqtt.async_publish", new_callable=AsyncMock
        ) as mock_publish,
        patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep,
    ):
        # Trigger boot callback
        subscribe_callback(msg)

        # Retrieve and await both tasks created by async_create_background_task
        created_tasks = [
            c[0][0] for c in hass.async_create_background_task.call_args_list
        ]
        # The first background task is _do_comm_test_reflect
        reflect_task = created_tasks[0]
        # The second background task is _do_comm_test_refresh
        refresh_task = created_tasks[1]
        await reflect_task
        await refresh_task

        # Verify it slept for 5 seconds
        mock_sleep.assert_called_once_with(5)

        # Verify both publications occurred
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/XX",
            "#COMM-TEST",
            qos=2,
            retain=False,
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            f"#{SYNC_ALL:08X}",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_set_schedule_sync() -> None:
    """Test that set_schedule service publishes the schedule and triggers targeted daily sync."""
    hass = MagicMock()
    hass.data = {"frontend_extra_module_url": set()}
    hass.services = MagicMock()
    hass.services.has_service = MagicMock(return_value=False)
    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()

    entry = MagicMock(spec=ConfigEntry)
    entry.entry_id = "test_entry"
    entry.data = {
        "mqtt_username": "test_device",
        "mac_address": "001122334455",
        "name": "Test Thermostat",
    }
    entry.options = {}

    with (
        patch(
            "custom_components.comet_wifi.mqtt.async_publish", new_callable=AsyncMock
        ) as mock_publish,
        patch(
            "custom_components.comet_wifi.mqtt.async_subscribe", new_callable=AsyncMock
        ),
    ):
        await async_setup(hass, {})
        await async_setup_entry(hass, entry)

        # Retrieve registered set_schedule service callback
        service_calls = hass.services.async_register.call_args_list
        set_schedule_call = None
        for call in service_calls:
            if call[0][1] == "set_schedule":
                set_schedule_call = call[0][2]
                break

        assert set_schedule_call is not None

        # Simulate set_schedule service call for Tuesday (index 1 -> 0x00020000)
        mock_publish.reset_mock()
        service_call_obj = MagicMock()
        service_call_obj.data = {
            "entity_id": "climate.test_thermostat",
            "day": "tuesday",
            "setpoints": [{"time": time(10, 20), "temperature": 20.5}],
        }

        with patch(
            "custom_components.comet_wifi._async_get_device_info",
            return_value=("test_device", "001122334455"),
        ):
            await set_schedule_call(service_call_obj)

        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/A9",
            "#33A9",
            qos=1,
            retain=False,
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            "#00020000",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_async_setup_entry_subscribes_and_dispatches_namespaced_telemetry() -> (
    None
):
    """Test that async_setup_entry subscribes to MQTT wildcard and routes V and S namespaces."""
    hass = MagicMock()
    hass.data = {"frontend_extra_module_url": set()}
    hass.services = MagicMock()
    hass.services.has_service = MagicMock(return_value=False)
    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()

    mac = "001122334455"
    entry = MagicMock(spec=ConfigEntry)
    entry.entry_id = "test_entry"
    entry.data = {
        "mqtt_username": "test_device",
        "mac_address": mac,
        "name": "Test Thermostat",
    }
    entry.options = {}
    entry.async_on_unload = MagicMock()

    mock_unsub = MagicMock()
    captured_callback = None

    async def mock_subscribe(
        hass_obj: MagicMock, topic: str, callback_func: MagicMock
    ) -> MagicMock:
        nonlocal captured_callback
        if topic == f"02/+/{mac}/+/#":
            captured_callback = callback_func
        return mock_unsub

    with (
        patch(
            "custom_components.comet_wifi.mqtt.async_publish", new_callable=AsyncMock
        ),
        patch(
            "custom_components.comet_wifi.mqtt.async_subscribe",
            side_effect=mock_subscribe,
        ),
        patch(
            "custom_components.comet_wifi.async_dispatcher_send"
        ) as mock_dispatcher_send,
    ):
        await async_setup_entry(hass, entry)

        # 1. Verify subscription and async_on_unload registration
        assert captured_callback is not None
        entry.async_on_unload.assert_any_call(mock_unsub)

        # 2. Simulate V/A1 telemetry message
        msg_v = ReceiveMessage(
            topic=f"02/test_device/{mac}/V/A1",
            payload=b"#2C",
            qos=0,
            retain=False,
            subscribed_topic=f"02/+/{mac}/+/#",
            timestamp=0.0,
        )
        captured_callback(msg_v)

        mock_dispatcher_send.assert_any_call(
            hass,
            f"comet_wifi_telemetry_{mac}_V_A1",
            "2C",
        )
        mock_dispatcher_send.assert_any_call(
            hass,
            f"comet_wifi_telemetry_{mac}",
            (NAMESPACE_VALUE, "A1", "2C"),
        )

        mock_dispatcher_send.reset_mock()

        # 3. Simulate S/A3 command message (e.g. from app or external controller)
        msg_s = ReceiveMessage(
            topic=f"02/test_device/{mac}/S/A3",
            payload=b"#0408000000",
            qos=0,
            retain=False,
            subscribed_topic=f"02/+/{mac}/+/#",
            timestamp=0.0,
        )
        captured_callback(msg_s)

        mock_dispatcher_send.assert_any_call(
            hass,
            f"comet_wifi_telemetry_{mac}_S_A3",
            "0408000000",
        )
        mock_dispatcher_send.assert_any_call(
            hass,
            f"comet_wifi_telemetry_{mac}",
            (NAMESPACE_SET, "A3", "0408000000"),
        )
