"""Time-sync broadcast helpers for Comet Wi-Fi."""

import asyncio
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_utc_time_change
from homeassistant.util import dt as dt_util

from .const import (
    BROADCAST_TIME_MACS,
    BROADCAST_TIME_TOPIC_TEMPLATE,
    DEFAULT_MAC_OFFSETS,
    DOMAIN,
)
from .helpers import async_publish_safe

_LOGGER = logging.getLogger(__name__)

_HASS_KEY_MAC_OFFSETS = "mac_offsets"
_HASS_KEY_TIME_SYNC_UNSUB = "_time_sync_unsub"


def merge_offsets(
    hass: HomeAssistant, new_offsets: dict[str, float]
) -> dict[str, float]:
    """Merge per-MAC UTC offsets instead of last-writer-wins overwrite.

    Args:
        hass: Home Assistant instance.
        new_offsets: Offsets from the entry being set up.

    Returns:
        The merged offset mapping stored in hass.data.
    """
    store = hass.data.setdefault(DOMAIN, {})
    current: dict[str, float] = dict(store.get(_HASS_KEY_MAC_OFFSETS, {}))
    current.update(new_offsets)
    store[_HASS_KEY_MAC_OFFSETS] = current
    return current


def get_offsets(hass: HomeAssistant) -> dict[str, float]:
    """Return the shared per-MAC UTC offsets with defaults fallback.

    Args:
        hass: Home Assistant instance.

    Returns:
        Mapping of broadcast MAC to UTC offset hours.
    """
    data: Any = hass.data.get(DOMAIN, {}).get(
        _HASS_KEY_MAC_OFFSETS, DEFAULT_MAC_OFFSETS
    )
    if isinstance(data, dict):
        return dict(data)
    return dict(DEFAULT_MAC_OFFSETS)


async def async_send_time_sync(
    hass: HomeAssistant, now: datetime | None = None
) -> None:
    """Broadcast current time to all four Sub-ID topics concurrently.

    Args:
        hass: Home Assistant instance.
        now: Unused UTC timestamp from the time tracker (kept for signature).
    """
    _ = now
    mac_offsets = get_offsets(hass)
    _LOGGER.debug("Broadcasting time sync with per-MAC offsets")

    async def _publish_one(mac: str) -> None:
        offset = mac_offsets.get(mac, 0.0)
        try:
            offset_f = float(offset)
        except TypeError, ValueError:
            offset_f = 0.0
        current_time = dt_util.utcnow() + timedelta(hours=offset_f)
        payload = f"#{current_time.strftime('%y.%m.%d-%H:%M')}"
        topic = BROADCAST_TIME_TOPIC_TEMPLATE.format(mac=mac)
        try:
            await asyncio.wait_for(
                async_publish_safe(
                    hass,
                    topic,
                    payload,
                    qos=1,
                    logger=_LOGGER,
                    description=f"time sync broadcast to {mac}",
                    retain=False,
                ),
                timeout=10.0,
            )
        except TimeoutError as ex:
            _LOGGER.warning("Time sync publish timed out: %s", ex)
        except Exception as ex:  # noqa: BLE001
            _LOGGER.warning("Time sync publish failed: %s", ex)

    await asyncio.gather(*(_publish_one(mac) for mac in BROADCAST_TIME_MACS))


def register_time_sync(hass: HomeAssistant) -> None:
    """Register the per-minute time-sync tracker, storing the handle.

    Args:
        hass: Home Assistant instance.
    """
    store = hass.data.setdefault(DOMAIN, {})

    # Expose closure for testability — tests invoke this with no args.
    async def _cb(now: datetime | None = None) -> None:
        await async_send_time_sync(hass, now)

    store["_time_sync_cb"] = _cb
    old_unsub = store.pop(_HASS_KEY_TIME_SYNC_UNSUB, None)
    if old_unsub:
        try:
            old_unsub()
        except (TypeError, ValueError) as ex:
            _LOGGER.debug("Failed to remove old time-sync listener: %s", ex)

    async def _tracker_cb(now: datetime) -> None:
        await async_send_time_sync(hass, now)

    try:
        unsub = async_track_utc_time_change(hass, _tracker_cb, second=0)
    except (TypeError, ValueError) as ex:
        _LOGGER.debug("Failed to register time-sync tracker: %s", ex)
        return
    store[_HASS_KEY_TIME_SYNC_UNSUB] = unsub


def unregister_time_sync(hass: HomeAssistant) -> None:
    """Cancel the time-sync tracker if registered.

    Args:
        hass: Home Assistant instance.
    """
    store = hass.data.get(DOMAIN, {})
    if not isinstance(store, dict):
        return
    unsub = store.pop(_HASS_KEY_TIME_SYNC_UNSUB, None)
    if unsub:
        try:
            unsub()
        except (TypeError, ValueError) as ex:
            _LOGGER.debug("Failed to cancel time-sync listener: %s", ex)


__all__ = [
    "async_send_time_sync",
    "get_offsets",
    "merge_offsets",
    "register_time_sync",
    "unregister_time_sync",
]
