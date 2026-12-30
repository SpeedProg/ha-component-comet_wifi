"""Malformed telemetry must never change the state of an entity."""

from collections.abc import Callable
from unittest.mock import MagicMock, patch

from homeassistant.helpers.entity import Entity
import pytest

from custom_components.comet_wifi.climate import CometWifiClimate
from custom_components.comet_wifi.const import (
    BIT_SCHEDULE,
    DOMAIN,
    TOPIC_CURRENT_TEMP,
    TOPIC_DEVICE_CLOCK,
    TOPIC_HARDWARE_CONFIG,
    TOPIC_LOCAL_IP,
    TOPIC_OPERATING_MODE,
    TOPIC_SETTINGS_MASK,
    TOPIC_TARGET_TEMP,
    TOPIC_TEMP_OFFSET,
    TOPIC_WINDOW_CONFIG,
    WINDOW_CONFIG_KEY,
)
from custom_components.comet_wifi.helpers import async_dispatcher_signal
from custom_components.comet_wifi.number import (
    CometWifiTempOffset,
    CometWifiWindowDuration,
)
from custom_components.comet_wifi.select import CometWifiWindowSensitivity
from custom_components.comet_wifi.sensor import (
    CometWifiBatterySensor,
    CometWifiDeviceClock,
    CometWifiLocalIP,
    CometWifiOperatingMode,
)
from custom_components.comet_wifi.switch import CometWifiSwitch

MAC = "001122334455"


def _hass() -> MagicMock:
    hass = MagicMock()
    hass.data = {DOMAIN: {WINDOW_CONFIG_KEY: {MAC: {}}}}
    return hass


def _switch(**kwargs: object) -> CometWifiSwitch:
    return CometWifiSwitch(
        **kwargs,  # type: ignore[arg-type]
        key="schedule",
        bitmask=BIT_SCHEDULE,
        on_payload="#0020000000",
        off_payload="#2000000000",
    )


def _climate(hass: MagicMock, **kwargs: object) -> CometWifiClimate:
    climate = CometWifiClimate(**kwargs)  # type: ignore[arg-type]
    climate.hass = hass
    return climate


@pytest.mark.parametrize(
    ("factory", "platform", "suffix", "valid", "malformed"),
    [
        (_climate, "climate", TOPIC_TARGET_TEMP, "2A", "-1"),
        (_climate, "climate", TOPIC_CURRENT_TEMP, "2A", "-1"),
        (_climate, "climate", TOPIC_OPERATING_MODE, "0010", "+010"),
        (_switch, "switch", TOPIC_SETTINGS_MASK, "2182", "-182"),
        (CometWifiTempOffset, "number", TOPIC_TEMP_OFFSET, "F6", "-6"),
        (CometWifiWindowDuration, "number", TOPIC_WINDOW_CONFIG, "0C1E", "0C-1"),
        (CometWifiWindowSensitivity, "select", TOPIC_WINDOW_CONFIG, "0C1E", "0C-1"),
        (CometWifiBatterySensor, "sensor", TOPIC_HARDWARE_CONFIG, "1E", "-1"),
        (CometWifiOperatingMode, "sensor", TOPIC_OPERATING_MODE, "0010", "+010"),
        (
            CometWifiDeviceClock,
            "sensor",
            TOPIC_DEVICE_CLOCK,
            "1E0C01011A",
            "+10C01011A",
        ),
        (CometWifiLocalIP, "sensor", TOPIC_LOCAL_IP, "04C000020F", "04-1000000"),
    ],
)
@pytest.mark.asyncio
async def test_malformed_payload_is_ignored(
    factory: Callable[..., Entity],
    platform: str,
    suffix: str,
    valid: str,
    malformed: str,
) -> None:
    """A valid payload updates the entity, a malformed one does not."""
    entity = factory(
        hass=_hass(), entry=MagicMock(), mqtt_username="USER", mac=MAC, name="Test"
    )
    listeners: dict[str, Callable[[str], None]] = {}

    def _connect(
        _hass: object, signal: str, listener: Callable[[str], None]
    ) -> MagicMock:
        listeners[signal] = listener
        return MagicMock()

    with (
        patch(
            f"custom_components.comet_wifi.{platform}.async_dispatcher_connect",
            side_effect=_connect,
        ),
        patch.object(entity, "async_write_ha_state") as write_state,
    ):
        await entity.async_added_to_hass()
        listener = listeners[async_dispatcher_signal(MAC, suffix)]
        listener(valid)
        write_state.assert_called_once()
        listener(malformed)
        write_state.assert_called_once()
