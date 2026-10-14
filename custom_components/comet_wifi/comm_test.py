"""COMM-TEST reflection with concurrency bounds and SYNC debounce."""

import asyncio
import logging
import time

from homeassistant.core import HomeAssistant

from .codecs import parse_topic
from .const import DOMAIN, NAMESPACE_SET, SYNC_ALL, TOPIC_COMM_TEST, TOPIC_SYNC
from .discovery import is_broadcast
from .helpers import async_publish_safe, decode_payload, make_topic

_LOGGER = logging.getLogger(__name__)

# Delay before SYNC_ALL after a COMM-TEST boot message.
COMM_TEST_REFRESH_DELAY_SECONDS: int = 5
# Max concurrent COMM-TEST reflections (boot storms).
COMM_TEST_SEMAPHORE_LIMIT: int = 4
# Per-device SYNC_ALL cooldown to avoid reply floods.
SYNC_DEBOUNCE_SECONDS: float = 10.0


def _semaphore(hass: HomeAssistant) -> asyncio.Semaphore:
    """Return the shared COMM-TEST semaphore, creating it on first use.

    Args:
        hass: Home Assistant instance.

    Returns:
        Shared asyncio semaphore.
    """
    store = hass.data.setdefault(DOMAIN, {})
    sem = store.get("_comm_test_sem")
    if not isinstance(sem, asyncio.Semaphore):
        sem = asyncio.Semaphore(COMM_TEST_SEMAPHORE_LIMIT)
        store["_comm_test_sem"] = sem
    return sem


def should_sync(hass: HomeAssistant, mac: str) -> bool:
    """Debounce per-device SYNC_ALL requests.

    Args:
        hass: Home Assistant instance.
        mac: Device MAC address.

    Returns:
        True if enough time elapsed since the last SYNC, False otherwise.
    """
    store = hass.data.setdefault(DOMAIN, {})
    last: dict[str, float] = store.setdefault("_last_sync", {})
    now = time.monotonic()
    prev = last.get(mac, 0.0)
    if now - prev < SYNC_DEBOUNCE_SECONDS:
        return False
    last[mac] = now
    return True


async def _do_comm_test_reflect(
    hass: HomeAssistant, mqtt_username: str, mac: str, key: tuple[str, str]
) -> None:
    """Reflect #COMM-TEST back at QoS 2 with bounded concurrency.

    Args:
        hass: Home Assistant instance.
        mqtt_username: Device MQTT username.
        mac: Device MAC address.
        key: Guard key to release when done.
    """
    try:
        async with _semaphore(hass):
            reflect_topic = make_topic(
                mqtt_username, mac, NAMESPACE_SET, TOPIC_COMM_TEST
            )
            _LOGGER.debug("Reflecting COMM-TEST for device ending %s", mac[-4:])
            await async_publish_safe(
                hass,
                reflect_topic,
                "#COMM-TEST",
                qos=2,
                logger=_LOGGER,
                description="COMM-TEST reflect",
            )
    finally:
        hass.data.setdefault(DOMAIN, {}).setdefault(
            "_comm_test_in_progress", set()
        ).discard(key)


async def _do_comm_test_refresh(
    hass: HomeAssistant, mqtt_username: str, mac: str
) -> None:
    """Send debounced SYNC_ALL after boot, cancellable on unload.

    Args:
        hass: Home Assistant instance.
        mqtt_username: Device MQTT username.
        mac: Device MAC address.
    """
    await asyncio.sleep(COMM_TEST_REFRESH_DELAY_SECONDS)
    if not should_sync(hass, mac):
        _LOGGER.debug("Skipping debounced COMM-TEST refresh for %s", mac[-4:])
        return
    _LOGGER.debug("Sending SYNC_ALL refresh after COMM-TEST for %s", mac[-4:])
    sync_topic = make_topic(mqtt_username, mac, NAMESPACE_SET, TOPIC_SYNC)
    await async_publish_safe(
        hass,
        sync_topic,
        f"#{SYNC_ALL:08X}",
        qos=1,
        logger=_LOGGER,
        description="COMM-TEST refresh",
    )


def handle_comm_test_message(
    hass: HomeAssistant, topic: str, payload: bytes | bytearray | str
) -> None:
    """Handle an incoming COMM-TEST message with guard + broadcast ignore.

    Args:
        hass: Home Assistant instance.
        topic: Full MQTT topic string.
        payload: Raw MQTT payload.
    """
    parsed = parse_topic(topic)
    if parsed is None:
        return
    mqtt_username, mac, _namespace, _suffix = parsed
    if is_broadcast(mqtt_username, mac):
        return
    key = (mqtt_username, mac)
    decoded = decode_payload(payload)
    store = hass.data.setdefault(DOMAIN, {})
    in_prog: set[tuple[str, str]] = store.setdefault("_comm_test_in_progress", set())
    if decoded != "COMM-TEST" or key in in_prog:
        return
    in_prog.add(key)
    hass.async_create_background_task(
        _do_comm_test_reflect(hass, mqtt_username, mac, key),
        name=f"{DOMAIN}_comm_test_reflect_{mqtt_username}_{mac}",
    )
    hass.async_create_background_task(
        _do_comm_test_refresh(hass, mqtt_username, mac),
        name=f"{DOMAIN}_comm_test_refresh_{mqtt_username}_{mac}",
    )


__all__ = [
    "COMM_TEST_REFRESH_DELAY_SECONDS",
    "_do_comm_test_reflect",
    "_do_comm_test_refresh",
    "handle_comm_test_message",
    "should_sync",
]
