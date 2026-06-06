"""Tests for the Eurotronic Comet Wi-Fi Switch entities."""

from unittest.mock import AsyncMock, MagicMock, patch

from comet_wifi.const import BIT_SCHEDULE
from comet_wifi.switch import CometWifiSwitch
import pytest


def make_telemetry_event(mac: str, suffix: str, payload_raw: str) -> MagicMock:
    """Helper to create a mock telemetry event."""
    event = MagicMock()
    event.data = {"mac": mac, "suffix": suffix, "payload_raw": payload_raw}
    return event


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
        entity_name="Heating Schedule",
        key="schedule",
        bitmask=BIT_SCHEDULE,
        on_payload="#0020000000",
        off_payload="#2000000000",
        invert=True,
    )

    assert switch.name == "Heating Schedule"
    assert switch.unique_id == "001122334455_schedule"
    assert switch.is_on is None

    # Mock mqtt.async_publish
    with patch(
        "comet_wifi.switch.mqtt.async_publish", new_callable=AsyncMock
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
        entity_name="Heating Schedule",
        key="schedule",
        bitmask=BIT_SCHEDULE,
        on_payload="#0020000000",
        off_payload="#2000000000",
        invert=True,
    )

    listen_callback = None

    def mock_listen(event_type: str, callback_func: MagicMock) -> MagicMock:
        nonlocal listen_callback
        listen_callback = callback_func
        return MagicMock()

    hass.bus.async_listen = MagicMock(side_effect=mock_listen)
    await switch.async_added_to_hass()

    assert listen_callback is not None
    assert switch.is_on is None

    # Send update where bit 13 (0x2000) is set to 1 (Schedule is OFF / Bypass ON)
    # raw=0x2182 (Auto Timechange and Rotate Display and Schedule Bypass active)
    with patch.object(switch, "async_write_ha_state") as mock_write_state:
        listen_callback(make_telemetry_event("001122334455", "A3", "2182"))
        assert (
            switch.is_on is False
        )  # Inverted: bit 13 set to 1 means schedule is inactive/OFF
        mock_write_state.assert_called_once()

    # Send update where bit 13 (0x2000) is set to 0 (Schedule is ON / Bypass OFF)
    # raw=0x0182 (Auto Timechange and Rotate Display, Schedule Active is ON)
    with patch.object(switch, "async_write_ha_state") as mock_write_state:
        listen_callback(make_telemetry_event("001122334455", "A3", "0182"))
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
        entity_name="Child Lock",
        key="lock",
        bitmask=0x0400,
        on_payload="#0408000000",
        off_payload="#0004000000",
    )
    switch.entity_id = "switch.test_child_lock"

    with (
        patch("comet_wifi.switch.mqtt.async_publish", new_callable=AsyncMock),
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
