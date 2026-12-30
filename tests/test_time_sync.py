"""Tests for the Eurotronic Comet Wi-Fi time-sync broadcast helpers."""

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.comet_wifi.const import (
    BROADCAST_TIME_MACS,
    DEFAULT_MAC_OFFSETS,
    DOMAIN,
)
from custom_components.comet_wifi.time_sync import (
    async_send_time_sync,
    get_offsets,
    merge_offsets,
    register_time_sync,
    unregister_time_sync,
)


def _hass() -> MagicMock:
    hass = MagicMock()
    hass.data = {}
    return hass


def test_merge_offsets() -> None:
    """New offsets merge over stored ones without clobbering."""
    hass = _hass()
    assert merge_offsets(hass, {"A": 1.0}) == {"A": 1.0}
    assert merge_offsets(hass, {"B": 2.0}) == {"A": 1.0, "B": 2.0}
    assert merge_offsets(hass, {"A": 3.0}) == {"A": 3.0, "B": 2.0}


def test_get_offsets_defaults_and_stored() -> None:
    """Missing store falls back to defaults; stored values win."""
    assert get_offsets(_hass()) == dict(DEFAULT_MAC_OFFSETS)
    hass = _hass()
    hass.data[DOMAIN] = {"mac_offsets": {"X": 5.0}}
    assert get_offsets(hass) == {"X": 5.0}


def test_get_offsets_non_dict() -> None:
    """Corrupt stored offsets fall back to defaults."""
    hass = _hass()
    hass.data[DOMAIN] = {"mac_offsets": "garbage"}
    assert get_offsets(hass) == dict(DEFAULT_MAC_OFFSETS)


@pytest.mark.asyncio
async def test_async_send_time_sync_publishes_all() -> None:
    """One publish per broadcast MAC with offset-adjusted payloads."""
    hass = _hass()
    with patch(
        "custom_components.comet_wifi.time_sync.async_publish_safe",
        new_callable=AsyncMock,
    ) as mock_pub:
        mock_pub.return_value = True
        await async_send_time_sync(hass)
    assert mock_pub.await_count == len(BROADCAST_TIME_MACS)
    topics = [call.args[1] for call in mock_pub.await_args_list]
    for mac in BROADCAST_TIME_MACS:
        assert any(mac in topic for topic in topics)
    payloads = [call.args[2] for call in mock_pub.await_args_list]
    assert all(p.startswith("#") for p in payloads)


@pytest.mark.asyncio
async def test_async_send_time_sync_bad_offset() -> None:
    """Non-numeric offsets degrade to zero instead of raising."""
    hass = _hass()
    hass.data[DOMAIN] = {"mac_offsets": {BROADCAST_TIME_MACS[0]: "bad"}}
    with patch(
        "custom_components.comet_wifi.time_sync.async_publish_safe",
        new_callable=AsyncMock,
    ) as mock_pub:
        mock_pub.return_value = True
        await async_send_time_sync(hass)
    assert mock_pub.await_count == len(BROADCAST_TIME_MACS)


@pytest.mark.asyncio
async def test_async_send_time_sync_failures_logged() -> None:
    """Timeouts and publish errors log without raising."""
    hass = _hass()
    with patch(
        "custom_components.comet_wifi.time_sync.async_publish_safe",
        new_callable=AsyncMock,
    ) as mock_pub:
        mock_pub.side_effect = [TimeoutError("slow")] + [True] * 10
        await async_send_time_sync(hass)
    with patch(
        "custom_components.comet_wifi.time_sync.async_publish_safe",
        new_callable=AsyncMock,
    ) as mock_pub:
        mock_pub.side_effect = RuntimeError("boom")
        await async_send_time_sync(hass)


def test_register_time_sync_registers_tracker() -> None:
    """Registration stores the callback and tracker handle."""
    hass = _hass()
    with patch(
        "custom_components.comet_wifi.time_sync.async_track_utc_time_change",
        return_value="unsub",
    ) as mock_track:
        register_time_sync(hass)
    assert hass.data[DOMAIN]["_time_sync_cb"] is not None
    assert hass.data[DOMAIN]["_time_sync_unsub"] == "unsub"
    mock_track.assert_called_once()


@pytest.mark.asyncio
async def test_register_time_sync_callback_invokes_send() -> None:
    """The stored test callback delegates to the sender."""
    hass = _hass()
    with patch("custom_components.comet_wifi.time_sync.async_track_utc_time_change"):
        register_time_sync(hass)
    with patch(
        "custom_components.comet_wifi.time_sync.async_send_time_sync",
        new_callable=AsyncMock,
    ) as mock_send:
        await hass.data[DOMAIN]["_time_sync_cb"]()
        await hass.data[DOMAIN]["_time_sync_cb"](datetime(2026, 1, 1))
    assert mock_send.await_count == 2


def test_register_time_sync_replaces_old_listener() -> None:
    """Re-registration removes the previous listener first."""
    hass = _hass()
    old_unsub = MagicMock()
    hass.data[DOMAIN] = {"_time_sync_unsub": old_unsub}
    with patch("custom_components.comet_wifi.time_sync.async_track_utc_time_change"):
        register_time_sync(hass)
    old_unsub.assert_called_once()


def test_register_time_sync_old_listener_failure() -> None:
    """Failing old-listener removal still registers the new tracker."""
    hass = _hass()
    old_unsub = MagicMock(side_effect=TypeError("gone"))
    hass.data[DOMAIN] = {"_time_sync_unsub": old_unsub}
    with patch(
        "custom_components.comet_wifi.time_sync.async_track_utc_time_change",
        return_value="new",
    ):
        register_time_sync(hass)
    assert hass.data[DOMAIN]["_time_sync_unsub"] == "new"


def test_register_time_sync_tracker_failure() -> None:
    """Tracker registration failure leaves no handle."""
    hass = _hass()
    with patch(
        "custom_components.comet_wifi.time_sync.async_track_utc_time_change",
        side_effect=ValueError("bad"),
    ):
        register_time_sync(hass)
    assert "_time_sync_unsub" not in hass.data[DOMAIN]


def test_unregister_time_sync() -> None:
    """Unregister calls and drops the handle."""
    hass = _hass()
    unsub = MagicMock()
    hass.data[DOMAIN] = {"_time_sync_unsub": unsub}
    unregister_time_sync(hass)
    unsub.assert_called_once()
    assert "_time_sync_unsub" not in hass.data[DOMAIN]


def test_unregister_time_sync_missing_or_broken() -> None:
    """Missing handles and stores degrade silently."""
    unregister_time_sync(_hass())
    hass = _hass()
    hass.data[DOMAIN] = {"_time_sync_unsub": MagicMock(side_effect=TypeError("x"))}
    unregister_time_sync(hass)
    hass2 = MagicMock()
    hass2.data.get.return_value = "not-a-dict"
    unregister_time_sync(hass2)
