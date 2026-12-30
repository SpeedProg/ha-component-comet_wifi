"""Extra tests for climate properties, fallback decoding, and modes."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.climate.const import PRESET_AWAY, HVACAction, HVACMode
import pytest

from custom_components.comet_wifi.climate import (
    CometWifiClimate,
    _decode_with_codecs,
    async_setup_entry,
)
from custom_components.comet_wifi.const import MIN_TEMP, PRESET_NORMAL


def _climate() -> CometWifiClimate:
    climate = CometWifiClimate(
        entry=MagicMock(),
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
    )
    climate.hass = MagicMock()
    return climate


@pytest.mark.asyncio
async def test_async_setup_entry() -> None:
    """Setup adds one climate entity from entry data."""
    hass = MagicMock()
    entry = MagicMock()
    entry.data = {
        "mqtt_username": "test_device",
        "mac_address": "001122334455",
        "name": "Test Thermostat",
    }
    added: list[CometWifiClimate] = []

    def _add(new_entities: Any, update_before_add: bool = False) -> None:
        _ = update_before_add
        added.extend(new_entities)

    await async_setup_entry(hass, entry, _add)
    assert len(added) == 1
    assert added[0].name == "Test Thermostat"


def test_properties() -> None:
    """Name, modes, actions, and availability reflect telemetry state."""
    climate = _climate()
    assert climate.name == "Test Thermostat"
    assert climate.available is False
    action: HVACAction | None = climate.hvac_action
    assert action is None

    climate._target_temp = MIN_TEMP
    mode: HVACMode = climate.hvac_mode
    assert mode == HVACMode.OFF
    action = climate.hvac_action
    assert action == HVACAction.OFF

    climate._target_temp = 21.5
    mode = climate.hvac_mode
    assert mode == HVACMode.HEAT
    climate._current_temp = 19.0
    action = climate.hvac_action
    assert action == HVACAction.HEATING
    climate._current_temp = 22.0
    action = climate.hvac_action
    assert action == HVACAction.IDLE
    climate._current_temp = None
    action = climate.hvac_action
    assert action is None
    assert climate.available is True


def test_extra_state_attributes_no_hass() -> None:
    """Entities without hass skip the holiday lookup."""
    climate = CometWifiClimate(
        entry=MagicMock(),
        mqtt_username="test_device",
        mac="001122334455",
        name="Test Thermostat",
    )
    attrs = climate.extra_state_attributes
    assert attrs["schedule_monday"] == []
    assert "holiday_entity" not in attrs


def test_extra_state_attributes_registry() -> None:
    """Holiday entity resolves from the registry when present."""
    climate = _climate()
    with patch("custom_components.comet_wifi.climate.er.async_get") as mock_get:
        mock_get.return_value.async_get_entity_id.return_value = None
        assert "holiday_entity" not in climate.extra_state_attributes
        mock_get.return_value.async_get_entity_id.return_value = "binary_sensor.x"
        assert climate.extra_state_attributes["holiday_entity"] == "binary_sensor.x"


def test_decode_with_codecs_happy_and_passthrough() -> None:
    """Valid decodes pass through; non-lists coerce to None."""
    assert _decode_with_codecs("A8", "092B") == [
        {"time": "06:00", "temperature": 21.5, "total_minutes": 360}
    ]
    with patch(
        "custom_components.comet_wifi.codecs.decode_schedule", return_value="not-a-list"
    ):
        assert _decode_with_codecs("A8", "092B") is None


def test_decode_with_codecs_import_failures() -> None:
    """Unloadable codecs fall back to the inline decoder."""
    with patch(
        "custom_components.comet_wifi.climate.importlib.import_module",
        side_effect=ImportError("gone"),
    ):
        assert _decode_with_codecs("A8", "092B") is None
    with patch(
        "custom_components.comet_wifi.climate.importlib.import_module",
        side_effect=SyntaxError("broken"),
    ):
        assert _decode_with_codecs("A8", "092B") is None


def test_decode_with_codecs_missing_or_raising() -> None:
    """Missing or raising decoders fall back to inline."""
    with patch(
        "custom_components.comet_wifi.climate.importlib.import_module",
        return_value=MagicMock(spec=[]),
    ):
        assert _decode_with_codecs("A8", "092B") is None
    with patch(
        "custom_components.comet_wifi.codecs.decode_schedule", return_value=None
    ):
        assert _decode_with_codecs("A8", "092B") is None
    with patch(
        "custom_components.comet_wifi.codecs.decode_schedule",
        side_effect=ValueError("bad"),
    ):
        assert _decode_with_codecs("A8", "092B") is None


def test_decode_schedule_inline_fallback() -> None:
    """Fallback decodes valid chunks and skips bad ones."""
    climate = _climate()
    with patch(
        "custom_components.comet_wifi.climate._decode_with_codecs", return_value=None
    ):
        climate._decode_schedule("A8", "092BZZZZ2E2B09")
    assert climate._schedules["monday"] == [
        {"time": "06:00", "temperature": 21.5, "total_minutes": 360}
    ]


@pytest.mark.asyncio
async def test_set_temperature_edges() -> None:
    """Missing, non-numeric, and clamped temps behave."""
    climate = _climate()
    with patch(
        "custom_components.comet_wifi.climate.async_publish_safe",
        new_callable=AsyncMock,
    ) as mock_pub:
        await climate.async_set_temperature()
        await climate.async_set_temperature(temperature="bad")
        mock_pub.assert_not_awaited()
        await climate.async_set_temperature(temperature=5.0)
        payload = mock_pub.await_args_list[0].args[2]
        assert payload == f"#{int(MIN_TEMP * 2):02X}"
        await climate.async_set_temperature(temperature=30.0)
        assert mock_pub.await_count == 4


@pytest.mark.asyncio
async def test_set_hvac_mode() -> None:
    """OFF clamps to min; HEAT restores or defaults."""
    climate = _climate()
    with patch(
        "custom_components.comet_wifi.climate.async_publish_safe",
        new_callable=AsyncMock,
    ) as mock_pub:
        mock_pub.return_value = True
        await climate.async_set_hvac_mode(HVACMode.OFF)
        assert climate._target_temp is None  # publish path only
        await climate.async_set_hvac_mode(HVACMode.HEAT)
        climate._last_active_target_temp = MIN_TEMP
        await climate.async_set_hvac_mode(HVACMode.HEAT)
        await climate.async_set_hvac_mode(HVACMode.AUTO)
    assert mock_pub.await_count == 6


@pytest.mark.asyncio
async def test_set_preset_calibration_and_unknown() -> None:
    """Calibration publishes; unknown presets warn and return."""
    climate = _climate()
    with patch(
        "custom_components.comet_wifi.climate.async_publish_safe",
        new_callable=AsyncMock,
    ) as mock_pub:
        mock_pub.return_value = True
        await climate.async_set_preset_mode("Calibration")
        assert mock_pub.await_count == 2
        await climate.async_set_preset_mode("Nope")
        assert mock_pub.await_count == 2


@pytest.mark.asyncio
async def test_set_preset_away_and_clear() -> None:
    """AWAY activates holiday; leaving AWAY clears it."""
    climate = _climate()
    with (
        patch.object(climate, "async_write_ha_state"),
        patch(
            "custom_components.comet_wifi.climate.resolve_holiday_from_states",
            return_value=("2026-12-20", "2026-12-27", 18.0),
        ),
        patch(
            "custom_components.comet_wifi.climate.async_activate_holiday",
            new_callable=AsyncMock,
        ) as mock_on,
    ):
        await climate.async_set_preset_mode(PRESET_AWAY)
        mock_on.assert_awaited_once()
        assert climate.preset_mode == PRESET_AWAY
    with (
        patch.object(climate, "async_write_ha_state"),
        patch(
            "custom_components.comet_wifi.climate.async_clear_holiday",
            new_callable=AsyncMock,
        ) as mock_off,
        patch(
            "custom_components.comet_wifi.climate.async_publish_safe",
            new_callable=AsyncMock,
        ),
    ):
        await climate.async_set_preset_mode(PRESET_NORMAL)
        mock_off.assert_awaited_once()
