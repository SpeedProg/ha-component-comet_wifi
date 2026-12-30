"""Tests for Eurotronic Comet Wi-Fi Holiday Mode integration."""

from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.climate.const import PRESET_AWAY
import pytest

from custom_components.comet_wifi.climate import CometWifiClimate
from custom_components.comet_wifi.const import (
    NAMESPACE_SET,
    NAMESPACE_VALUE,
    PAYLOAD_CLEAR_HOLIDAY,
    PRESET_NORMAL,
    TOPIC_HOLIDAY_CONFIG,
    TOPIC_SYNC,
)
from custom_components.comet_wifi.helpers import (
    async_dispatcher_signal,
    decode_holiday_payload,
    encode_holiday_payload,
)
from custom_components.comet_wifi.number import CometWifiHolidayTemperature
from custom_components.comet_wifi.switch import CometWifiHolidaySwitch


def test_encode_and_decode_holiday_helpers() -> None:
    """Test encode_holiday_payload and decode_holiday_payload helpers."""
    start = date(2026, 12, 24)
    end = date(2027, 1, 2)
    temp = 15.0

    # 1. Encoding normal range
    payload = encode_holiday_payload(start, end, temp)
    assert payload == "00180C1A0002011B1E"

    # 2. Decoding encoded payload
    data = decode_holiday_payload(payload)
    assert data is not None
    assert data.start_date == start
    assert data.end_date == end
    assert data.target_temperature == temp

    # 3. Safeguard: inverted date range auto-correction
    inverted_end = date(2026, 12, 20)
    payload_corrected = encode_holiday_payload(start, inverted_end, temp)
    data_corrected = decode_holiday_payload(payload_corrected)
    assert data_corrected is not None
    assert data_corrected.start_date == start
    assert data_corrected.end_date == start + timedelta(days=1)


@pytest.mark.asyncio
async def test_holiday_temperature_entity() -> None:
    """Test attributes and telemetry of CometWifiHolidayTemperature."""
    hass = MagicMock()
    entry = MagicMock()
    mac = "001122334455"

    num = CometWifiHolidayTemperature(
        hass, entry, "test_device", mac, "Test Thermostat"
    )
    num.entity_id = "number.test_holiday_temp"

    assert num.translation_key == "holiday_temperature"
    assert num.unique_id == "001122334455_holiday_temperature"
    assert num.native_min_value == 7.5
    assert num.native_max_value == 28.5
    assert num.native_step == 0.5

    callbacks: dict[str, MagicMock] = {}

    def mock_connect(
        hass_obj: MagicMock, signal: str, target_func: MagicMock
    ) -> MagicMock:
        callbacks[signal] = target_func
        return MagicMock()

    with patch(
        "custom_components.comet_wifi.number.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await num.async_added_to_hass()

        signal = async_dispatcher_signal(mac, TOPIC_HOLIDAY_CONFIG, NAMESPACE_VALUE)
        assert signal in callbacks

        with patch.object(num, "async_write_ha_state"):
            # 1. Telemetry with 15.0C -> byte hex 1E (30 decimal)
            callbacks[signal]("0C01011A0F0F011A1E")
            assert num.native_value == 15.0

            # 2. Cleared telemetry
            callbacks[signal](PAYLOAD_CLEAR_HOLIDAY.lstrip("#"))
            assert (
                num.native_value == 15.0
            )  # Retains default/previous value for configuration UI


@pytest.mark.asyncio
async def test_holiday_switch_telemetry_and_toggle() -> None:
    """Test CometWifiHolidaySwitch telemetry update and turn_off / turn_on."""
    hass = MagicMock()
    entry = MagicMock()
    mac = "001122334455"

    switch = CometWifiHolidaySwitch(hass, entry, "test_device", mac, "Test Thermostat")
    switch.entity_id = "switch.test_holiday"

    assert switch.translation_key == "holiday"
    assert switch.unique_id == "001122334455_holiday"
    assert switch.is_on is False

    callbacks: dict[str, MagicMock] = {}

    def mock_connect(
        hass_obj: MagicMock, signal: str, target_func: MagicMock
    ) -> MagicMock:
        callbacks[signal] = target_func
        return MagicMock()

    with patch(
        "custom_components.comet_wifi.switch.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await switch.async_added_to_hass()

        signal = async_dispatcher_signal(mac, TOPIC_HOLIDAY_CONFIG, NAMESPACE_VALUE)
        with patch.object(switch, "async_write_ha_state"):
            callbacks[signal]("0C01011A0F0F011A1E")
            assert switch.is_on is True

            callbacks[signal]("FFFFFFFFFFFFFFFFFF")
            assert switch.is_on is False

    with (
        patch(
            "custom_components.comet_wifi.helpers.mqtt.async_publish",
            new_callable=AsyncMock,
        ) as mock_pub,
        patch.object(switch, "async_write_ha_state"),
    ):
        await switch.async_turn_off()

        # Should publish clear payload to S/A7 and sync payload to S/AF
        mock_pub.assert_any_call(
            hass,
            f"02/test_device/{mac}/{NAMESPACE_SET}/{TOPIC_HOLIDAY_CONFIG}",
            PAYLOAD_CLEAR_HOLIDAY,
            qos=1,
            retain=False,
        )
        mock_pub.assert_any_call(
            hass,
            f"02/test_device/{mac}/{NAMESPACE_SET}/{TOPIC_SYNC}",
            "#80000000",
            qos=1,
            retain=False,
        )


@pytest.mark.asyncio
async def test_climate_preset_away_integration() -> None:
    """Test climate PRESET_AWAY reflection from telemetry and setting PRESET_AWAY."""
    hass = MagicMock()
    entry = MagicMock()
    mac = "001122334455"

    climate = CometWifiClimate(
        entry=entry,
        mqtt_username="test_device",
        mac=mac,
        name="Test Thermostat",
    )
    climate.hass = hass
    climate.entity_id = "climate.test_thermostat"

    assert climate.preset_modes is not None and PRESET_AWAY in climate.preset_modes

    callbacks: dict[str, MagicMock] = {}

    def mock_connect(
        hass_obj: MagicMock, signal: str, target_func: MagicMock
    ) -> MagicMock:
        callbacks[signal] = target_func
        return MagicMock()

    with patch(
        "custom_components.comet_wifi.climate.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await climate.async_added_to_hass()

        signal = async_dispatcher_signal(mac, TOPIC_HOLIDAY_CONFIG, NAMESPACE_VALUE)
        assert signal in callbacks

        with patch.object(climate, "async_write_ha_state"):
            # 1. Telemetry indicates holiday active
            callbacks[signal]("0C01011A0F0F011A1E")
            assert climate.preset_mode == PRESET_AWAY

            # 2. Telemetry indicates holiday cleared
            callbacks[signal]("FFFFFFFFFFFFFFFFFF")
            assert climate.preset_mode == PRESET_NORMAL

    with (
        patch(
            "custom_components.comet_wifi.helpers.mqtt.async_publish",
            new_callable=AsyncMock,
        ) as mock_pub,
        patch.object(climate, "async_write_ha_state"),
    ):
        # 3. Set preset_mode to PRESET_AWAY
        await climate.async_set_preset_mode(PRESET_AWAY)

        assert mock_pub.call_count >= 2

        # 4. Set preset_mode back to PRESET_NORMAL -> clears holiday
        mock_pub.reset_mock()
        await climate.async_set_preset_mode(PRESET_NORMAL)

        mock_pub.assert_any_call(
            hass,
            f"02/test_device/{mac}/{NAMESPACE_SET}/{TOPIC_HOLIDAY_CONFIG}",
            PAYLOAD_CLEAR_HOLIDAY,
            qos=1,
            retain=False,
        )
