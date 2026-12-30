"""Tests for the Eurotronic Comet Wi-Fi Climate entity."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
import pytest

from custom_components.comet_wifi import async_setup
from custom_components.comet_wifi.climate import CometWifiClimate
from custom_components.comet_wifi.const import (
    DOMAIN,
    NAMESPACE_VALUE,
    PRESET_CALIBRATION,
    PRESET_NORMAL,
    PRESET_WINDOW_OPEN,
    SCHEDULE_TOPICS,
    TOPIC_CURRENT_TEMP,
    TOPIC_OPERATING_MODE,
    TOPIC_TARGET_TEMP,
)
from custom_components.comet_wifi.helpers import async_dispatcher_signal


@pytest.mark.asyncio
async def test_climate_dispatcher_listeners_connected() -> None:
    """Test that CometWifiClimate connects to namespaced V telemetry dispatcher signals."""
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

    connected_signals: list[str] = []

    def mock_connect(
        hass_obj: HomeAssistant,
        signal: str,
        callback_func: Callable[[str], None],
    ) -> MagicMock:
        connected_signals.append(signal)
        return MagicMock()

    with patch(
        "custom_components.comet_wifi.climate.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await climate.async_added_to_hass()

    # Verify connected signals for target temp, current temp, operating mode, and all 7 schedule topics
    expected_signals = [
        async_dispatcher_signal(mac, TOPIC_TARGET_TEMP, NAMESPACE_VALUE),
        async_dispatcher_signal(mac, TOPIC_CURRENT_TEMP, NAMESPACE_VALUE),
        async_dispatcher_signal(mac, TOPIC_OPERATING_MODE, NAMESPACE_VALUE),
        *[
            async_dispatcher_signal(mac, suffix, NAMESPACE_VALUE)
            for suffix in SCHEDULE_TOPICS
        ],
    ]
    for sig in expected_signals:
        assert sig in connected_signals, f"Expected signal {sig} not connected"


@pytest.mark.asyncio
async def test_climate_telemetry_updates_state() -> None:
    """Test that incoming telemetry via dispatcher updates target and current temperatures."""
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

    callbacks: dict[str, Callable[[str], None]] = {}

    def mock_connect(
        hass_obj: HomeAssistant,
        signal: str,
        callback_func: Callable[[str], None],
    ) -> MagicMock:
        callbacks[signal] = callback_func
        return MagicMock()

    with patch(
        "custom_components.comet_wifi.climate.async_dispatcher_connect",
        side_effect=mock_connect,
    ):
        await climate.async_added_to_hass()

    # 1. Target temperature update: 0x2A = 42 -> 21.0C
    target_signal = async_dispatcher_signal(mac, TOPIC_TARGET_TEMP, NAMESPACE_VALUE)
    assert target_signal in callbacks
    with patch.object(climate, "async_write_ha_state") as mock_write:
        callbacks[target_signal]("2A")
        assert climate.target_temperature == 21.0
        mock_write.assert_called_once()

    # 2. Current temperature update: 0x2C = 44 -> 22.0C
    current_signal = async_dispatcher_signal(mac, TOPIC_CURRENT_TEMP, NAMESPACE_VALUE)
    assert current_signal in callbacks
    with patch.object(climate, "async_write_ha_state") as mock_write:
        callbacks[current_signal]("2C")
        assert climate.current_temperature == 22.0
        mock_write.assert_called_once()

    # 3. Operating mode update: 0x0006 -> calibration_active
    mode_signal = async_dispatcher_signal(mac, TOPIC_OPERATING_MODE, NAMESPACE_VALUE)
    assert mode_signal in callbacks
    with patch.object(climate, "async_write_ha_state") as mock_write:
        callbacks[mode_signal]("0006")
        assert climate.preset_mode == PRESET_CALIBRATION
        mock_write.assert_called_once()

    # 4. Operating mode update: 0x0010 -> window_open
    with patch.object(climate, "async_write_ha_state") as mock_write:
        callbacks[mode_signal]("0010")
        assert climate.preset_mode == PRESET_WINDOW_OPEN
        mock_write.assert_called_once()

    # 5. Operating mode update: 0x0000 -> normal
    with patch.object(climate, "async_write_ha_state") as mock_write:
        callbacks[mode_signal]("0000")
        assert climate.preset_mode == PRESET_NORMAL
        mock_write.assert_called_once()


@pytest.mark.asyncio
async def test_schedule_decoding_weekdays() -> None:
    """Test decoding weekday schedules with 2 setpoints."""
    hass = MagicMock()
    entry = MagicMock()
    hass.data = {DOMAIN: {}}

    mac = "001122334455"
    climate = CometWifiClimate(
        entry=entry,
        mqtt_username="test_device",
        mac=mac,
        name="Test Thermostat",
    )
    climate.hass = hass

    callbacks: dict[str, Callable[[str], None]] = {}

    def mock_connect(
        hass_obj: HomeAssistant,
        signal: str,
        callback_func: Callable[[str], None],
    ) -> MagicMock:
        callbacks[signal] = callback_func
        return MagicMock()

    with patch("homeassistant.helpers.entity_registry.async_get") as mock_er_get:
        mock_er_get.return_value.async_get_entity_id.return_value = None
        with patch(
            "custom_components.comet_wifi.climate.async_dispatcher_connect",
            side_effect=mock_connect,
        ):
            await climate.async_added_to_hass()

            monday_signal = async_dispatcher_signal(
                mac, SCHEDULE_TOPICS[0], NAMESPACE_VALUE
            )
            assert monday_signal in callbacks

            with patch.object(climate, "async_write_ha_state"):
                callbacks[monday_signal]("07A41838")

            # Monday payload: 07A41838
            # Slot 07: day=Mon(0), interval=7, base=7*40=280min=04:40
            #   temp A4 -> sub_slot=(A4>>6)&3=2, offset=2*10=20min, time=04:40+0:20=05:00, temp=(A4&3F)=36/2=18.0C
            # Slot 18: day=Mon(0), interval=24, base=24*40=960min=16:00
            #   temp 38 -> sub_slot=(38>>6)&3=0, offset=0, time=16:00, temp=(38&3F)=56/2=28.0C
            schedules = climate.extra_state_attributes
            monday_schedule = schedules["schedule_monday"]
            assert len(monday_schedule) == 2
            assert monday_schedule[0] == {
                "time": "05:00",
                "temperature": 18.0,
                "total_minutes": 300,
            }
            assert monday_schedule[1] == {
                "time": "16:00",
                "temperature": 28.0,
                "total_minutes": 960,
            }


@pytest.mark.asyncio
async def test_schedule_decoding_weekends() -> None:
    """Test decoding weekend schedules with 4 setpoints."""
    hass = MagicMock()
    entry = MagicMock()
    hass.data = {DOMAIN: {}}

    mac = "001122334455"
    climate = CometWifiClimate(
        entry=entry,
        mqtt_username="test_device",
        mac=mac,
        name="Test Thermostat",
    )
    climate.hass = hass

    callbacks: dict[str, Callable[[str], None]] = {}

    def mock_connect(
        hass_obj: HomeAssistant,
        signal: str,
        callback_func: Callable[[str], None],
    ) -> MagicMock:
        callbacks[signal] = callback_func
        return MagicMock()

    with patch("homeassistant.helpers.entity_registry.async_get") as mock_er_get:
        mock_er_get.return_value.async_get_entity_id.return_value = None
        with patch(
            "custom_components.comet_wifi.climate.async_dispatcher_connect",
            side_effect=mock_connect,
        ):
            await climate.async_added_to_hass()

            saturday_signal = async_dispatcher_signal(
                mac, SCHEDULE_TOPICS[5], NAMESPACE_VALUE
            )
            assert saturday_signal in callbacks

            with patch.object(climate, "async_write_ha_state"):
                callbacks[saturday_signal]("BA15CA69D51ED7B9")

            # Saturday payload: BA15CA69D51ED7B9
            # BA15: slot=0xBA=186, day=Sat(5), interval=186-180=6, base=240min=04:00
            #   temp 15 -> sub_slot=0, time=04:00, temp=0x15&3F=21/2=10.5C
            # CA69: slot=0xCA=202, interval=22, base=880min=14:40
            #   temp 69 -> sub_slot=(69>>6)&3=1, offset=10min, time=14:50, temp=0x29=41/2=20.5C
            # D51E: slot=0xD5=213, interval=33, base=1320min=22:00
            #   temp 1E -> sub_slot=0, time=22:00, temp=0x1E=30/2=15.0C
            # D7B9: slot=0xD7=215, interval=35, base=1400min=23:20
            #   temp B9 -> sub_slot=(B9>>6)&3=2, offset=20min, time=23:40, temp=0x39=57/2=28.5C
            schedules = climate.extra_state_attributes
            saturday_schedule = schedules["schedule_saturday"]
            assert len(saturday_schedule) == 4
            assert saturday_schedule[0] == {
                "time": "04:00",
                "temperature": 10.5,
                "total_minutes": 240,
            }
            assert saturday_schedule[1] == {
                "time": "14:50",
                "temperature": 20.5,
                "total_minutes": 890,
            }
            assert saturday_schedule[2] == {
                "time": "22:00",
                "temperature": 15.0,
                "total_minutes": 1320,
            }
            assert saturday_schedule[3] == {
                "time": "23:40",
                "temperature": 28.5,
                "total_minutes": 1420,
            }


@pytest.mark.asyncio
async def test_time_sync_broadcast_utc() -> None:
    """Test time sync broadcast in UTC mode."""
    hass = MagicMock()
    hass.data = {}
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()

    entry = MagicMock()
    entry.data = {"mqtt_username": "test_device", "mac_address": "001122334455"}
    entry.options = {"time_sync_mode": "utc"}
    hass.config_entries.async_entries = MagicMock(return_value=[entry])

    with (
        patch(
            "custom_components.comet_wifi.mqtt.async_publish", new_callable=AsyncMock
        ) as mock_publish,
        patch(
            "custom_components.comet_wifi.mqtt.async_subscribe", new_callable=AsyncMock
        ),
    ):
        # Perform setup which triggers the initial broadcast task
        await async_setup(hass, {})

        # Run the time sync task directly via the stored callback reference,
        # avoiding fragility from async_track_utc_time_change mock internals.
        await hass.data["comet_wifi"]["_time_sync_cb"]()

        # Verify async_publish was called 4 times: once for each of the 4 broadcast MACs
        assert mock_publish.call_count == 4
        utc_now = datetime.now(UTC)
        expected_payload = f"#{utc_now.strftime('%y.%m.%d-%H:%M')}"

        # Verify all 4 broadcast topics were published to
        expected_topics = [
            f"02/FFFFFFFF/{mac}/T/B7"
            for mac in ["000000000001", "000000000002", "000000000003", "000000000004"]
        ]
        published_topics = [call[0][1] for call in mock_publish.call_args_list]
        assert sorted(published_topics) == sorted(expected_topics)

        # Verify payload and QoS for each call
        for call in mock_publish.call_args_list:
            assert call[0][2][:7] == expected_payload[:7]
            assert call[1].get("qos") == 1
            assert call[1].get("retain") is False


@pytest.mark.asyncio
async def test_time_sync_broadcast_utc_12() -> None:
    """Test time sync broadcast in UTC-12 mode."""
    hass = MagicMock()
    hass.data = {}
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()

    entry = MagicMock()
    entry.data = {"mqtt_username": "test_device", "mac_address": "001122334455"}
    entry.options = {"time_sync_mode": "utc-12"}
    hass.config_entries.async_entries = MagicMock(return_value=[entry])

    with (
        patch(
            "custom_components.comet_wifi.mqtt.async_publish", new_callable=AsyncMock
        ) as mock_publish,
        patch(
            "custom_components.comet_wifi.mqtt.async_subscribe", new_callable=AsyncMock
        ),
    ):
        await async_setup(hass, {})

        # Run the time sync task directly via the stored callback reference.
        await hass.data["comet_wifi"]["_time_sync_cb"]()

        assert mock_publish.call_count == 4
        expected_time = datetime.now(UTC) - timedelta(hours=12)
        expected_payload = f"#{expected_time.strftime('%y.%m.%d-%H:%M')}"

        # Verify all 4 broadcast topics were published to
        expected_topics = [
            f"02/FFFFFFFF/{mac}/T/B7"
            for mac in ["000000000001", "000000000002", "000000000003", "000000000004"]
        ]
        published_topics = [call[0][1] for call in mock_publish.call_args_list]
        assert sorted(published_topics) == sorted(expected_topics)

        # Verify payload and QoS for each call
        for call in mock_publish.call_args_list:
            assert call[0][2][:7] == expected_payload[:7]
            assert call[1].get("qos") == 1
            assert call[1].get("retain") is False
