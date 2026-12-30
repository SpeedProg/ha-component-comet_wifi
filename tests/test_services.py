"""Tests for the Eurotronic Comet Wi-Fi domain services."""

from datetime import date, time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import voluptuous as vol

from custom_components import comet_wifi
from custom_components.comet_wifi.const import DOMAIN
from custom_components.comet_wifi.services import (
    _async_get_device_info,
    _resolve_device,
    _validate_raw_payload,
    _validate_raw_suffix,
    async_register_services,
    handle_clear_holiday,
    handle_force_refresh,
    handle_send_raw,
    handle_set_holiday,
    handle_set_schedule,
)


def _call(**data: object) -> MagicMock:
    call = MagicMock()
    call.data = data
    return call


def _patch_device(m_only: bool = True) -> MagicMock:
    mock = MagicMock(return_value=("USER", "001122334455"))
    patcher = patch("custom_components.comet_wifi._async_get_device_info", mock)
    patcher.start()
    return mock


def test_validate_raw_suffix() -> None:
    """Allowlisted suffixes normalize to uppercase."""
    assert _validate_raw_suffix("a0") == "A0"
    assert _validate_raw_suffix("  /A3 ") == "A3"


def test_validate_raw_suffix_invalid() -> None:
    """Non-hex and non-allowlisted suffixes raise."""
    with pytest.raises(vol.Invalid, match="2 hex chars"):
        _validate_raw_suffix("ZZ")
    with pytest.raises(vol.Invalid, match="2 hex chars"):
        _validate_raw_suffix("A")
    with pytest.raises(vol.Invalid, match="not a writable"):
        _validate_raw_suffix("FF")


def test_validate_raw_payload() -> None:
    """Payloads gain a leading hash."""
    assert _validate_raw_payload("2A") == "#2A"
    assert _validate_raw_payload("#2A") == "#2A"


def test_validate_raw_payload_invalid() -> None:
    """Wildcards, spaces, and non-hex raise."""
    for bad in ("02/A0", "A+", "A*B", "A B", "A\nB", "ZZ", "#" + "AA" * 40):
        with pytest.raises(vol.Invalid):
            _validate_raw_payload(bad)


def test_async_get_device_info() -> None:
    """Registry resolution maps entities to device identity."""
    hass = MagicMock()
    entry = MagicMock()
    entry.config_entry_id = "entry-1"
    config_entry = MagicMock()
    config_entry.domain = DOMAIN
    config_entry.data = {"mqtt_username": "USER", "mac_address": "MAC"}
    hass.config_entries.async_get_entry.return_value = config_entry
    with patch("custom_components.comet_wifi.services.er.async_get") as mock_get:
        mock_get.return_value.async_get.return_value = entry
        assert _async_get_device_info(hass, "climate.test") == ("USER", "MAC")


def test_async_get_device_info_unknown() -> None:
    """Unknown entities, missing entries, and foreign domains raise."""
    hass = MagicMock()
    with patch("custom_components.comet_wifi.services.er.async_get") as mock_get:
        mock_get.return_value.async_get.return_value = None
        with pytest.raises(vol.Invalid, match="not found"):
            _async_get_device_info(hass, "climate.test")

        entry = MagicMock()
        entry.config_entry_id = ""
        mock_get.return_value.async_get.return_value = entry
        with pytest.raises(vol.Invalid, match="not found"):
            _async_get_device_info(hass, "climate.test")

        entry.config_entry_id = "entry-1"
        hass.config_entries.async_get_entry.return_value = None
        with pytest.raises(vol.Invalid, match="not a Comet"):
            _async_get_device_info(hass, "climate.test")

        foreign = MagicMock()
        foreign.domain = "other"
        hass.config_entries.async_get_entry.return_value = foreign
        with pytest.raises(vol.Invalid, match="not a Comet"):
            _async_get_device_info(hass, "climate.test")


def test_resolve_device_uses_patch() -> None:
    """A patched entry point overrides canonical resolution."""
    hass = MagicMock()
    mock = _patch_device()
    try:
        assert _resolve_device(hass, "climate.test") == ("USER", "001122334455")
        mock.assert_called_once_with(hass, "climate.test")
    finally:
        patch.stopall()


def test_resolve_device_import_fallback() -> None:
    """Missing patchable falls back to canonical resolution."""
    hass = MagicMock()
    saved = comet_wifi._async_get_device_info
    try:
        del comet_wifi._async_get_device_info
        with patch("custom_components.comet_wifi.services.er.async_get") as mock_get:
            mock_get.return_value.async_get.return_value = None
            with pytest.raises(vol.Invalid, match="not found"):
                _resolve_device(hass, "climate.test")
    finally:
        comet_wifi._async_get_device_info = saved


@pytest.mark.asyncio
async def test_handle_set_schedule_single_day() -> None:
    """Single-day schedules publish payload and sync mask."""
    hass = MagicMock()
    _patch_device()
    try:
        with patch(
            "custom_components.comet_wifi.services.async_publish_safe",
            new_callable=AsyncMock,
        ) as mock_pub:
            mock_pub.return_value = True
            await handle_set_schedule(
                hass,
                _call(
                    entity_id="climate.test",
                    day="monday",
                    setpoints=[{"time": time(6, 0), "temperature": 21.5}],
                ),
            )
    finally:
        patch.stopall()
    assert mock_pub.await_count == 2
    topics = [c.args[1] for c in mock_pub.await_args_list]
    assert "02/USER/001122334455/S/A8" in topics
    assert "02/USER/001122334455/S/AF" in topics


@pytest.mark.asyncio
async def test_handle_set_schedule_multi_day() -> None:
    """Day groups fan out per day."""
    hass = MagicMock()
    _patch_device()
    try:
        with patch(
            "custom_components.comet_wifi.services.async_publish_safe",
            new_callable=AsyncMock,
        ) as mock_pub:
            mock_pub.return_value = True
            await handle_set_schedule(
                hass,
                _call(
                    entity_id="climate.test",
                    days=["monday", "tuesday"],
                    setpoints=[{"time": time(6, 0), "temperature": 21.5}],
                ),
            )
    finally:
        patch.stopall()
    assert mock_pub.await_count == 4


@pytest.mark.asyncio
async def test_handle_set_schedule_invalid() -> None:
    """Missing days, too many setpoints, and bad encodes raise."""
    hass = MagicMock()
    _patch_device()
    try:
        with pytest.raises(vol.Invalid, match="either 'day' or 'days'"):
            await handle_set_schedule(
                hass,
                _call(
                    entity_id="climate.test",
                    setpoints=[{"time": time(6, 0), "temperature": 21.5}],
                ),
            )
        with pytest.raises(vol.Invalid, match="At most"):
            await handle_set_schedule(
                hass,
                _call(
                    entity_id="climate.test",
                    day="monday",
                    setpoints=[
                        {"time": time(6, 0), "temperature": 21.5},
                    ]
                    * 10,
                ),
            )
        with pytest.raises(vol.Invalid, match="unsupported minute"):
            await handle_set_schedule(
                hass,
                _call(
                    entity_id="climate.test",
                    day="monday",
                    setpoints=[{"time": time(6, 5), "temperature": 21.5}],
                ),
            )
    finally:
        patch.stopall()


@pytest.mark.asyncio
async def test_handle_force_refresh() -> None:
    """Force refresh publishes the full sync mask."""
    hass = MagicMock()
    _patch_device()
    try:
        with patch(
            "custom_components.comet_wifi.services.async_publish_safe",
            new_callable=AsyncMock,
        ) as mock_pub:
            mock_pub.return_value = True
            await handle_force_refresh(hass, _call(entity_id="climate.test"))
    finally:
        patch.stopall()
    mock_pub.assert_awaited_once()
    sent = mock_pub.await_args_list[0].args
    assert sent[1] == "02/USER/001122334455/S/AF"
    assert sent[2].startswith("#")


@pytest.mark.asyncio
async def test_handle_send_raw() -> None:
    """Raw commands validate then publish to the suffix topic."""
    hass = MagicMock()
    _patch_device()
    try:
        with patch(
            "custom_components.comet_wifi.services.async_publish_safe",
            new_callable=AsyncMock,
        ) as mock_pub:
            mock_pub.return_value = True
            await handle_send_raw(
                hass,
                _call(entity_id="climate.test", suffix="a0", payload="2A"),
            )
    finally:
        patch.stopall()
    mock_pub.assert_awaited_once()
    sent = mock_pub.await_args_list[0].args
    assert sent[1] == "02/USER/001122334455/S/A0"
    assert sent[2] == "#2A"


@pytest.mark.asyncio
async def test_handle_send_raw_invalid() -> None:
    """Invalid suffix or payload aborts before publishing."""
    hass = MagicMock()
    _patch_device()
    try:
        with (
            patch(
                "custom_components.comet_wifi.services.async_publish_safe",
                new_callable=AsyncMock,
            ) as mock_pub,
            pytest.raises(vol.Invalid),
        ):
            await handle_send_raw(
                hass, _call(entity_id="climate.test", suffix="ZZ", payload="2A")
            )
        with (
            patch(
                "custom_components.comet_wifi.services.async_publish_safe",
                new_callable=AsyncMock,
            ) as mock_pub2,
            pytest.raises(vol.Invalid),
        ):
            await handle_send_raw(
                hass,
                _call(entity_id="climate.test", suffix="A0", payload="A/B"),
            )
        mock_pub.assert_not_awaited()
        mock_pub2.assert_not_awaited()
    finally:
        patch.stopall()


@pytest.mark.asyncio
async def test_handle_holidays() -> None:
    """Holiday handlers delegate to the holiday helpers."""
    hass = MagicMock()
    _patch_device()
    try:
        with patch(
            "custom_components.comet_wifi.services.async_activate_holiday",
            new_callable=AsyncMock,
        ) as mock_on:
            await handle_set_holiday(
                hass,
                _call(
                    entity_id="climate.test",
                    start_date=date(2026, 12, 20),
                    end_date=date(2026, 12, 27),
                    temperature=18.0,
                ),
            )
            mock_on.assert_awaited_once()
        with patch(
            "custom_components.comet_wifi.services.async_clear_holiday",
            new_callable=AsyncMock,
        ) as mock_off:
            await handle_clear_holiday(hass, _call(entity_id="climate.test"))
            mock_off.assert_awaited_once()
    finally:
        patch.stopall()


@pytest.mark.asyncio
async def test_async_register_services() -> None:
    """Registration is idempotent across repeated setups."""
    hass = MagicMock()
    hass.services.has_service.return_value = False
    await async_register_services(hass)
    assert hass.services.async_register.call_count == 5

    hass2 = MagicMock()
    hass2.services.has_service.return_value = True
    await async_register_services(hass2)
    hass2.services.async_register.assert_not_called()
