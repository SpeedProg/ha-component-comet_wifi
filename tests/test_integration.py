"""Tests running the integration inside a real Home Assistant instance."""

from collections.abc import AsyncGenerator
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service_info.mqtt import MqttServiceInfo
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_mqtt_message,
    mock_component,
)

from custom_components.comet_wifi.holiday import resolve_holiday_from_states

DOMAIN = "comet_wifi"
MAC = "001122334455"
MAC_2 = "AABBCCDDEEFF"
USER = "ABCD1234"
HOLIDAY = "#0001011B000F011B15"


@pytest.fixture
def expected_lingering_timers() -> bool:
    """Allow the component-wide time broadcast timer."""
    return True


@pytest.fixture(autouse=True)
async def _environment(
    enable_custom_integrations: None, hass: HomeAssistant, mqtt_mock: MagicMock
) -> AsyncGenerator[None]:
    """Provide the web dependencies without starting a server."""
    for component in ("http", "frontend"):
        if component not in hass.config.components:
            mock_component(hass, component)
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    with patch("custom_components.comet_wifi.add_extra_js_url"):
        yield


async def _setup(hass: HomeAssistant, *macs: str) -> list[MockConfigEntry]:
    entries = [
        MockConfigEntry(
            domain=DOMAIN,
            unique_id=mac,
            data={"mqtt_username": USER, "mac_address": mac, "name": mac},
        )
        for mac in macs
    ]
    for entry in entries:
        entry.add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    return entries


async def _receive(
    hass: HomeAssistant,
    suffix: str,
    payload: str,
    namespace: str = "V",
    user: str = USER,
) -> None:
    async_fire_mqtt_message(hass, f"02/{user}/{MAC}/{namespace}/{suffix}", payload)
    await hass.async_block_till_done()


def _entity(hass: HomeAssistant, platform: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{MAC}_{key}")
    assert entity_id is not None
    return entity_id


def _state(hass: HomeAssistant, platform: str, key: str) -> Any:
    state = hass.states.get(_entity(hass, platform, key))
    assert state is not None
    return state


def _commands(mqtt_mock: MagicMock) -> list[tuple[str, str]]:
    return [
        (call.args[0], call.args[1])
        for call in mqtt_mock.async_publish.call_args_list
        if "/S/" in call.args[0]
    ]


async def test_setup_reload_unload(hass: HomeAssistant) -> None:
    """The entry survives a reload and unloads cleanly."""
    (entry,) = await _setup(hass, MAC)
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED  # type: ignore[comparison-overlap]


@pytest.mark.parametrize(
    ("domain", "service"),
    [("button", "press"), ("switch", "turn_off"), ("switch", "turn_on")],
)
async def test_device_target_skips_configuration(
    hass: HomeAssistant, mqtt_mock: MagicMock, domain: str, service: str
) -> None:
    """Device-wide actions must not reset or reconfigure the thermostat."""
    await _setup(hass, MAC)
    await _receive(hass, "A0", "#2A")
    await _receive(hass, "A3", "#0182")
    entry = er.async_get(hass).async_get(_entity(hass, "button", "factory_reset"))
    assert entry is not None
    mqtt_mock.async_publish.reset_mock()
    await hass.services.async_call(
        domain, service, {"device_id": entry.device_id}, blocking=True
    )
    assert _commands(mqtt_mock) == []


async def test_factory_reset_still_works_directly(
    hass: HomeAssistant, mqtt_mock: MagicMock
) -> None:
    """Pressing the button itself still sends the reset."""
    await _setup(hass, MAC)
    mqtt_mock.async_publish.reset_mock()
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": _entity(hass, "button", "factory_reset")},
        blocking=True,
    )
    assert (f"02/{USER}/{MAC}/S/A3", "#0000100000") in _commands(mqtt_mock)


async def test_holiday_entity_follows_rename(hass: HomeAssistant) -> None:
    """The holiday card finds the sensor through the climate attribute."""
    await _setup(hass, MAC)
    await _receive(hass, "A0", "#2A")
    sensor = _entity(hass, "binary_sensor", "holiday_sensor")
    attributes = _state(hass, "climate", "climate").attributes
    assert attributes["holiday_entity"] == sensor

    er.async_get(hass).async_update_entity(sensor, new_entity_id="binary_sensor.away")
    await hass.async_block_till_done()
    await _receive(hass, "A0", "#2B")
    attributes = _state(hass, "climate", "climate").attributes
    assert attributes["holiday_entity"] == "binary_sensor.away"


async def test_away_survives_operating_mode(
    hass: HomeAssistant, mqtt_mock: MagicMock
) -> None:
    """An operating mode reply keeps the holiday, and Normal ends it."""
    await _setup(hass, MAC)
    await _receive(hass, "A0", "#2A")
    await _receive(hass, "A7", HOLIDAY)
    await _receive(hass, "BD", "#0000")
    assert _state(hass, "climate", "climate").attributes["preset_mode"] == "away"

    mqtt_mock.async_publish.reset_mock()
    await hass.services.async_call(
        "climate",
        "set_preset_mode",
        {"entity_id": _entity(hass, "climate", "climate"), "preset_mode": "Normal"},
        blocking=True,
    )
    assert (f"02/{USER}/{MAC}/S/A7", "#FFFFFFFFFFFFFFFFFF") in _commands(mqtt_mock)
    assert _state(hass, "climate", "climate").attributes["preset_mode"] == "Normal"


async def test_own_commands_are_no_sign_of_life(hass: HomeAssistant) -> None:
    """Commands echoed by the broker do not mark the thermostat as online."""
    await _setup(hass, MAC)
    assert _state(hass, "device_tracker", "tracker").state != "home"
    await _receive(hass, "A0", "#2A")
    assert _state(hass, "device_tracker", "tracker").state == "home"
    await _receive(hass, "XX", "#COMM-LOSS", namespace="S")
    await _receive(hass, "A0", "#2A", namespace="S")
    assert _state(hass, "device_tracker", "tracker").state == "not_home"


async def test_new_username_is_used_after_reprovisioning(
    hass: HomeAssistant, mqtt_mock: MagicMock
) -> None:
    """Commands follow the device to its new username without manual reload."""
    (entry,) = await _setup(hass, MAC)
    await _receive(hass, "A0", "#2A", user="feed0001")
    assert entry.data["mqtt_username"] == "feed0001"
    assert entry.state is ConfigEntryState.LOADED
    await _receive(hass, "A0", "#2A", user="feed0001")

    # Retained messages of the old username must not switch back.
    async_fire_mqtt_message(hass, f"02/{USER}/{MAC}/V/A0", "#2A", retain=True)
    await hass.async_block_till_done()
    assert entry.data["mqtt_username"] == "feed0001"

    mqtt_mock.async_publish.reset_mock()
    await hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": _entity(hass, "climate", "climate"), "temperature": 22},
        blocking=True,
    )
    assert (f"02/feed0001/{MAC}/S/A0", "#2C") in _commands(mqtt_mock)


async def test_publish_error_hides_identity(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """The error text of the MQTT integration contains the full topic."""
    await _setup(hass, MAC)
    await _receive(hass, "A0", "#2A")
    caplog.clear()
    with patch(
        "homeassistant.components.mqtt.client.mqtt_config_entry_enabled",
        return_value=False,
    ):
        await hass.services.async_call(
            "climate",
            "set_temperature",
            {"entity_id": _entity(hass, "climate", "climate"), "temperature": 22},
            blocking=True,
        )
    own = [r.getMessage() for r in caplog.records if DOMAIN in r.name]
    assert any("MQTT publish failed" in message for message in own)
    assert not any(USER in message or MAC in message for message in own)


async def test_default_holiday_starts_on_local_day(
    hass: HomeAssistant, freezer: Any
) -> None:
    """In the evening in the US the UTC date is already tomorrow."""
    await hass.config.async_set_time_zone("America/Los_Angeles")
    freezer.move_to("2026-07-16T02:00:00+00:00")
    start, end, _temperature = resolve_holiday_from_states(hass, MAC)
    assert (start, end) == (date(2026, 7, 15), date(2026, 7, 22))


async def _discover(hass: HomeAssistant) -> Any:
    return await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_MQTT},
        data=MqttServiceInfo(
            topic=f"02/{USER}/{MAC}/V/A0",
            payload="#2A",
            qos=0,
            retain=False,
            subscribed_topic="02/+/+/V/#",
            timestamp=0.0,
        ),
    )


async def test_discovery_confirms_with_defaults(hass: HomeAssistant) -> None:
    """A discovered thermostat can be added without typing anything."""
    form = await _discover(hass)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {})
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    assert result["data"]["mac_address"] == MAC
    assert result["data"]["mqtt_username"] == USER


async def test_manual_setup_while_discovered(hass: HomeAssistant) -> None:
    """A pending discovery does not block manual setup; user name case is kept."""
    await _discover(hass)
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"],
        {"mqtt_username": "abcd1234", "mac_address": MAC, "name": "Bath"},
    )
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    assert result["data"]["mqtt_username"] == "abcd1234"
    assert hass.config_entries.flow.async_progress_by_handler(DOMAIN) == []


async def test_offsets_apply_to_all_entries(hass: HomeAssistant) -> None:
    """Saved offsets apply immediately and survive a reload of any entry."""
    first, second = await _setup(hass, MAC, MAC_2)
    form = await hass.config_entries.options.async_init(first.entry_id)
    await hass.config_entries.options.async_configure(
        form["flow_id"], {"offset_000000000004": 5.5}
    )
    await hass.async_block_till_done()
    assert hass.data[DOMAIN]["mac_offsets"]["000000000004"] == 5.5
    assert second.options["offset_000000000004"] == 5.5

    await hass.config_entries.async_reload(second.entry_id)
    await hass.async_block_till_done()
    assert hass.data[DOMAIN]["mac_offsets"]["000000000004"] == 5.5
