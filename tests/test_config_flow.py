"""Tests for the Eurotronic Comet Wi-Fi config flow."""

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.mqtt import MqttServiceInfo
import pytest

from custom_components.comet_wifi.config_flow import (
    CometWifiConfigFlow,
    CometWifiOptionsFlowHandler,
    clean_mac,
)


def test_clean_mac() -> None:
    """Test MAC address cleaning helper."""
    assert clean_mac("00:11:22:33:44:55") == "001122334455"
    assert clean_mac("00-11-22-33-44-55") == "001122334455"
    assert clean_mac("00 11 22 33 44 55") == "001122334455"
    assert clean_mac("aabbccddeeff") == "AABBCCDDEEFF"


def _create_flow() -> CometWifiConfigFlow:
    """Create a configured flow with mutable context."""
    flow = CometWifiConfigFlow()
    flow.context = {}
    return flow


@pytest.mark.asyncio
async def test_manual_entry_valid() -> None:
    """Test happy path manual configuration creates config entry."""
    hass = MagicMock()
    flow = _create_flow()
    flow.hass = hass

    # Step user with no input returns form
    mock_unsub = MagicMock()
    with patch(
        "custom_components.comet_wifi.config_flow.mqtt.async_subscribe",
        new_callable=AsyncMock,
        return_value=mock_unsub,
    ):
        result = await flow.async_step_user(user_input=None)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    # Step user with valid input creates entry
    with (
        patch.object(flow, "_abort_if_unique_id_configured"),
        patch.object(flow, "async_set_unique_id", new_callable=AsyncMock),
    ):
        result = await flow.async_step_user(
            user_input={
                "mqtt_username": "A1B2C3D4",
                "mac_address": "00:11:22:33:44:55",
                "name": "Living Room",
            }
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Living Room"
    assert result["data"] == {
        "mqtt_username": "A1B2C3D4",
        "mac_address": "001122334455",
        "name": "Living Room",
    }


@pytest.mark.asyncio
async def test_manual_entry_invalid_mac() -> None:
    """Test validation errors for invalid MAC address."""
    hass = MagicMock()
    flow = _create_flow()
    flow.hass = hass

    result = await flow.async_step_user(
        user_input={
            "mqtt_username": "A1B2C3D4",
            "mac_address": "invalid_mac",
            "name": "Test",
        }
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"mac_address": "invalid_mac"}


@pytest.mark.asyncio
async def test_manual_entry_invalid_username() -> None:
    """Test validation errors for invalid MQTT username."""
    hass = MagicMock()
    flow = _create_flow()
    flow.hass = hass

    result = await flow.async_step_user(
        user_input={
            "mqtt_username": "INVALID_TOO_LONG",
            "mac_address": "00:11:22:33:44:55",
            "name": "Test",
        }
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"mqtt_username": "invalid_mqtt_username"}


@pytest.mark.asyncio
async def test_mqtt_discovery_creates_flow() -> None:
    """Test MQTT discovery starts user step with discovered device populated."""
    hass = MagicMock()
    flow = _create_flow()
    flow.hass = hass

    discovery_info = MqttServiceInfo(
        topic="02/A1B2C3D4/001122334455/V/01",
        payload="#00",
        qos=0,
        retain=False,
        subscribed_topic="02/+/+/V/#",
        timestamp=0.0,
    )

    with (
        patch.object(flow, "_abort_if_unique_id_configured"),
        patch.object(flow, "async_set_unique_id", new_callable=AsyncMock),
    ):
        result = await flow.async_step_mqtt(discovery_info)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert "001122334455" in flow._discovered


@pytest.mark.asyncio
async def test_mqtt_discovery_aborts_broadcast() -> None:
    """Test MQTT discovery aborts on broadcast topics."""
    hass = MagicMock()
    flow = _create_flow()
    flow.hass = hass

    discovery_info = MqttServiceInfo(
        topic="02/FFFFFFFF/000000000004/V/01",
        payload="#00",
        qos=0,
        retain=False,
        subscribed_topic="02/+/+/V/#",
        timestamp=0.0,
    )

    result = await flow.async_step_mqtt(discovery_info)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "invalid_discovery_info"


@pytest.mark.asyncio
async def test_duplicate_device_aborted() -> None:
    """Test duplicate configuration entry with same MAC address aborts."""
    hass = MagicMock()
    flow = _create_flow()
    flow.hass = hass

    with (
        patch.object(flow, "async_set_unique_id", new_callable=AsyncMock),
        patch.object(
            flow,
            "_abort_if_unique_id_configured",
            side_effect=Exception("already_configured"),
        ),
        pytest.raises(Exception, match="already_configured"),
    ):
        await flow.async_step_user(
            user_input={
                "mqtt_username": "A1B2C3D4",
                "mac_address": "00:11:22:33:44:55",
                "name": "First Entry",
            }
        )


@pytest.mark.asyncio
async def test_options_flow_saves_offsets() -> None:
    """Test options flow allows configuring and persisting UTC offsets."""
    hass = MagicMock()
    config_entry = MagicMock()
    config_entry.options = {
        "offset_000000000000": 1.0,
    }

    options_flow = CometWifiOptionsFlowHandler()
    options_flow.handler = "test_entry_id"
    options_flow.hass = hass
    hass.config_entries.async_get_known_entry.return_value = config_entry

    form_result = await options_flow.async_step_init(user_input=None)
    assert form_result["type"] is FlowResultType.FORM
    assert form_result["step_id"] == "init"

    user_input = {
        "offset_000000000000": 2.0,
        "offset_000000000001": 1.0,
        "offset_000000000002": 0.0,
        "offset_000000000004": 2.0,
    }
    save_result = await options_flow.async_step_init(user_input=user_input)
    assert save_result["type"] is FlowResultType.CREATE_ENTRY
    assert save_result["data"] == user_input


@pytest.mark.asyncio
async def test_async_get_options_flow() -> None:
    """Test async_get_options_flow returns CometWifiOptionsFlowHandler instance."""
    config_entry = MagicMock()
    handler = CometWifiConfigFlow.async_get_options_flow(config_entry)
    assert isinstance(handler, CometWifiOptionsFlowHandler)
