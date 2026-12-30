"""Tests for Eurotronic Comet Wi-Fi Date entities."""

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from custom_components.comet_wifi.const import NAMESPACE_VALUE, TOPIC_HOLIDAY_CONFIG
from custom_components.comet_wifi.date import (
    CometWifiHolidayEndDate,
    CometWifiHolidayStartDate,
)
from custom_components.comet_wifi.helpers import async_dispatcher_signal


@pytest.mark.asyncio
async def test_holiday_start_date_attributes() -> None:
    """Test attributes of CometWifiHolidayStartDate."""
    hass = MagicMock()
    entry = MagicMock()

    start_date_entity = CometWifiHolidayStartDate(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    assert start_date_entity.translation_key == "holiday_start_date"
    assert start_date_entity.unique_id == "001122334455_holiday_start_date"
    assert start_date_entity.native_value is None


@pytest.mark.asyncio
async def test_holiday_end_date_attributes() -> None:
    """Test attributes of CometWifiHolidayEndDate."""
    hass = MagicMock()
    entry = MagicMock()

    end_date_entity = CometWifiHolidayEndDate(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )

    assert end_date_entity.translation_key == "holiday_end_date"
    assert end_date_entity.unique_id == "001122334455_holiday_end_date"
    assert end_date_entity.native_value is None


@pytest.mark.asyncio
async def test_holiday_date_telemetry_decoding() -> None:
    """Test date entities decode A7 telemetry payloads correctly."""
    hass = MagicMock()
    entry = MagicMock()

    mac = "001122334455"
    start_entity = CometWifiHolidayStartDate(
        hass, entry, "test_device", mac, "Test Thermostat"
    )
    start_entity.entity_id = "date.test_start"
    end_entity = CometWifiHolidayEndDate(
        hass, entry, "test_device", mac, "Test Thermostat"
    )
    end_entity.entity_id = "date.test_end"

    callbacks: dict[str, list[MagicMock]] = {}

    def mock_connect(
        hass_obj: MagicMock, signal: str, target_func: MagicMock
    ) -> MagicMock:
        callbacks.setdefault(signal, []).append(target_func)
        return MagicMock()

    with patch(
        "custom_components.comet_wifi.date.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await start_entity.async_added_to_hass()
        await end_entity.async_added_to_hass()

        signal = async_dispatcher_signal(mac, TOPIC_HOLIDAY_CONFIG, NAMESPACE_VALUE)
        assert signal in callbacks

        with (
            patch.object(start_entity, "async_write_ha_state"),
            patch.object(end_entity, "async_write_ha_state"),
        ):
            # 1. Active holiday: Start 2026-01-01 12:00 (0C 01 01 1A), End 2026-01-15 15:00 (0F 0F 01 1A), Temp 10.5C (15)
            for cb in callbacks[signal]:
                cb("0C01011A0F0F011A15")

            assert start_entity.native_value == date(2026, 1, 1)
            assert end_entity.native_value == date(2026, 1, 15)

            # 2. Cleared holiday: all Fs
            for cb in callbacks[signal]:
                cb("FFFFFFFFFFFFFFFFFF")
            assert start_entity.native_value is None
            assert end_entity.native_value is None


@pytest.mark.asyncio
async def test_date_entity_manual_set() -> None:
    """Test setting native value manually on date entities."""
    hass = MagicMock()
    entry = MagicMock()

    start_entity = CometWifiHolidayStartDate(
        hass, entry, "test_device", "001122334455", "Test Thermostat"
    )
    start_entity.entity_id = "date.test_start"

    with patch.object(start_entity, "async_write_ha_state"):
        await start_entity.async_set_value(date(2026, 12, 24))
        assert start_entity.native_value == date(2026, 12, 24)
