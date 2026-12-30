"""Tests for the Eurotronic Comet Wi-Fi Switch entities."""

from collections.abc import Callable
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
import pytest

from custom_components.comet_wifi.const import (
    BIT_SCHEDULE,
    NAMESPACE_VALUE,
    TOPIC_SETTINGS_MASK,
)
from custom_components.comet_wifi.helpers import async_dispatcher_signal
from custom_components.comet_wifi.switch import CometWifiSwitch


@pytest.mark.asyncio
async def test_heating_schedule_switch_turn_on_off() -> None:
    """Test turning the schedule switch ON and OFF publishes correct MQTT payloads."""
    hass = MagicMock()
    entry = MagicMock()

    # Instantiate CometWifiSwitch configured for schedule
    switch = CometWifiSwitch(
        hass=hass,
        entry=entry,
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
        key="schedule",
        bitmask=BIT_SCHEDULE,
        on_payload="#0020000000",
        off_payload="#2000000000",
        invert=True,
    )

    assert switch.translation_key == "schedule"
    assert switch.unique_id == "001122334455_schedule"
    assert switch.is_on is None

    # Mock mqtt.async_publish
    with patch(
        "custom_components.comet_wifi.helpers.mqtt.async_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        # Happy Path: Turn ON
        await switch.async_turn_on()

        # Verify correct ON payload and settings sync topic
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/A3",
            "#0020000000",
            qos=1,
            retain=False,
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            "#08000000",
            qos=1,
            retain=False,
        )

        mock_publish.reset_mock()

        # Edge Case: Turn OFF (verify correct OFF payload is #2000000000)
        await switch.async_turn_off()
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/A3",
            "#2000000000",
            qos=1,
            retain=False,
        )
        mock_publish.assert_any_call(
            hass,
            "02/test_device/001122334455/S/AF",
            "#08000000",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_heating_schedule_switch_state_updates() -> None:
    """Test that the switch state updates correctly when telemetry is received."""
    hass = MagicMock()
    entry = MagicMock()

    switch = CometWifiSwitch(
        hass=hass,
        entry=entry,
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
        key="schedule",
        bitmask=BIT_SCHEDULE,
        on_payload="#0020000000",
        off_payload="#2000000000",
        invert=True,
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
        "custom_components.comet_wifi.switch.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await switch.async_added_to_hass()

    assert listen_callback is not None
    assert switch.is_on is None

    # Send update where bit 13 (0x2000) is set to 1 (Schedule is OFF / Bypass ON)
    # raw=0x2182 (Auto Timechange and Rotate Display and Schedule Bypass active)
    with patch.object(switch, "async_write_ha_state") as mock_write_state:
        listen_callback("2182")
        assert (
            switch.is_on is False
        )  # Inverted: bit 13 set to 1 means schedule is inactive/OFF
        mock_write_state.assert_called_once()

    # Send update where bit 13 (0x2000) is set to 0 (Schedule is ON / Bypass OFF)
    # raw=0x0182 (Auto Timechange and Rotate Display, Schedule Active is ON)
    with patch.object(switch, "async_write_ha_state") as mock_write_state:
        listen_callback("0182")
        assert (
            switch.is_on is True
        )  # Inverted: bit 13 set to 0 means schedule is active/ON
        mock_write_state.assert_called_once()


@pytest.mark.asyncio
async def test_switch_optimistic_update() -> None:
    """Test that toggling switch changes is_on immediately and calls async_write_ha_state if writable."""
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
    switch.entity_id = "switch.test_child_lock"

    with (
        patch(
            "custom_components.comet_wifi.helpers.mqtt.async_publish",
            new_callable=AsyncMock,
        ),
        patch.object(switch, "async_write_ha_state") as mock_write_state,
    ):
        # Happy Path: Turn ON optimistically
        await switch.async_turn_on()
        assert switch.is_on is True
        mock_write_state.assert_called_once()

        mock_write_state.reset_mock()

        # Edge Case: Turn OFF optimistically
        await switch.async_turn_off()
        assert switch.is_on is False
        mock_write_state.assert_called_once()


@pytest.mark.asyncio
async def test_switch_subscribes_to_v_namespace_signal() -> None:
    """Test that CometWifiSwitch connects to the V-namespaced dispatcher signal."""
    hass = MagicMock()
    entry = MagicMock()

    mac = "001122334455"
    switch = CometWifiSwitch(
        hass=hass,
        entry=entry,
        mqtt_username="test_device",
        mac=mac,
        name="Test Thermostat",
        key="lock",
        bitmask=0x0400,
        on_payload="#0408000000",
        off_payload="#0004000000",
    )

    with patch(
        "custom_components.comet_wifi.switch.async_dispatcher_connect"
    ) as mock_connect:
        await switch.async_added_to_hass()

    assert mock_connect.call_count == 1
    args = mock_connect.call_args[0]
    assert args[0] == hass
    assert args[1] == async_dispatcher_signal(mac, TOPIC_SETTINGS_MASK, NAMESPACE_VALUE)
    assert callable(args[2])
