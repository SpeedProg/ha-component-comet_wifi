"""Tests for the Eurotronic Comet Wi-Fi diagnostics support."""

import json
from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock, patch

from homeassistant.core import HomeAssistant
import pytest

from custom_components.comet_wifi.diagnostics import (
    _integration_version,
    _public_dict,
    _scrub_mapping,
    _shared_section,
    async_get_config_entry_diagnostics,
)
from custom_components.comet_wifi.helpers import (
    redact_mac,
    redact_topic,
    redact_username,
)

MANIFEST_VERSION = json.loads(
    (
        Path(__file__).parent.parent / "custom_components/comet_wifi/manifest.json"
    ).read_text(encoding="utf-8")
)["version"]


def test_redact_username_keeps_prefix() -> None:
    """Long usernames keep the first two characters."""
    assert redact_username("ABCD1234") == "AB***"


def test_redact_username_short() -> None:
    """Usernames of two chars or fewer fully redact."""
    assert redact_username("AB") == "***"
    assert redact_username("A") == "***"
    assert redact_username("") == "***"


def test_redact_mac_keeps_suffix() -> None:
    """MACs keep only the last four characters."""
    assert redact_mac("001122334455") == "********4455"


def test_redact_mac_short() -> None:
    """Short MACs fully redact."""
    assert redact_mac("1234") == "****"
    assert redact_mac("") == "****"


def test_redact_topic() -> None:
    """Topics keep register info but hide credentials and identity."""
    assert redact_topic("02/ABCD1234/001122334455/S/A0") == "02/AB***/********4455/S/A0"
    assert redact_topic("ABCD1234/001122334455") == "***"


def test_scrub_mapping_redacts_secrets() -> None:
    """Secret-looking keys redact while other keys pass through."""
    scrubbed = _scrub_mapping(
        {
            "mqtt_password": "hunter2",
            "auth_token": "abc",
            "api_key": "key",
            "username": "plain",
            "count": 3,
        }
    )
    assert scrubbed["mqtt_password"] == "***REDACTED***"  # noqa: S105
    assert scrubbed["auth_token"] == "***REDACTED***"  # noqa: S105
    assert scrubbed["api_key"] == "***REDACTED***"
    assert scrubbed["username"] == "plain"
    assert scrubbed["count"] == 3


def test_scrub_mapping_case_insensitive() -> None:
    """Secret hint matching ignores key case."""
    scrubbed = _scrub_mapping({"PASSWORD": "x"})
    assert scrubbed["PASSWORD"] == "***REDACTED***"  # noqa: S105


def test_public_dict_non_dict() -> None:
    """Non-dict shared state wraps into a value dict."""
    assert _public_dict("hello") == {"value": "hello"}
    assert _public_dict(None) == {"value": "None"}


def test_public_dict_skips_private_and_stringifies() -> None:
    """Private keys drop out and exotic values stringify."""
    sentinel = object()
    public = _public_dict(
        {
            "_lock": sentinel,
            "name": "device",
            "count": 2,
            "ratio": 1.5,
            "flag": True,
            "tags": ["a"],
            "meta": {"k": "v"},
            "nothing": None,
            "weird": sentinel,
        }
    )
    assert "_lock" not in public
    assert public["name"] == "device"
    assert public["count"] == 2
    assert public["tags"] == ["a"]
    assert public["meta"] == {"k": "v"}
    assert public["nothing"] is None
    assert public["weird"] == str(sentinel)


def test_shared_section_missing_key() -> None:
    """Missing keys yield an empty section."""
    hass = MagicMock()
    hass.data = {}
    assert _shared_section(hass, "window_config", "001122334455") == {}


def test_shared_section_attribute_error() -> None:
    """Broken hass.data surfaces as an empty section."""

    class BrokenHass:
        @property
        def data(self) -> dict[str, Any]:
            raise AttributeError("no data")

    hass = cast(HomeAssistant, BrokenHass())
    assert _shared_section(hass, "window_config", "mac") == {}


def test_shared_section_returns_public_view() -> None:
    """Stored sections strip private keys."""
    hass = MagicMock()
    hass.data = {
        "comet_wifi": {
            "window_config": {
                "001122334455": {"mode": "auto", "_lock": "hidden"},
            }
        }
    }
    assert _shared_section(hass, "window_config", "001122334455") == {"mode": "auto"}


def test_integration_version_reads_manifest() -> None:
    """Happy path returns the manifest version."""
    assert _integration_version() == MANIFEST_VERSION


def test_integration_version_unreadable() -> None:
    """OSError while reading yields unknown."""
    with patch("custom_components.comet_wifi.diagnostics.Path") as mock_path:
        mock_path.return_value.parent.__truediv__.return_value.read_text.side_effect = (
            OSError("denied")
        )
        assert _integration_version() == "unknown"


def test_integration_version_bad_json() -> None:
    """Invalid JSON yields unknown."""
    with patch(
        "custom_components.comet_wifi.diagnostics.json.loads",
        side_effect=ValueError("bad"),
    ):
        assert _integration_version() == "unknown"


def test_integration_version_non_dict() -> None:
    """Non-dict manifest yields unknown."""
    with patch(
        "custom_components.comet_wifi.diagnostics.json.loads",
        return_value=["not", "a dict"],
    ):
        assert _integration_version() == "unknown"


def test_integration_version_missing_or_bad_version() -> None:
    """Missing or non-string versions yield unknown."""
    with patch("custom_components.comet_wifi.diagnostics.json.loads", return_value={}):
        assert _integration_version() == "unknown"
    with patch(
        "custom_components.comet_wifi.diagnostics.json.loads",
        return_value={"version": 123},
    ):
        assert _integration_version() == "unknown"


def _make_entry() -> MagicMock:
    entry = MagicMock()
    entry.data = {
        "mac_address": "001122334455",
        "mqtt_username": "ABCD1234",
        "name": "Test Thermostat",
    }
    entry.options = {
        "offset_000000000001": 2.0,
        "mqtt_password": "secret",
    }
    entry.entry_id = "entry-1"
    return entry


@pytest.mark.asyncio
async def test_diagnostics_full_happy_path() -> None:
    """Full diagnostics with registry, tracker state, and shared data."""
    hass = MagicMock()
    hass.data = {
        "comet_wifi": {
            "mac_offsets": {"000000000001": 2.0},
            "window_config": {"001122334455": {"mode": "auto"}},
            "holiday_config": {"001122334455": {"temp": 18.0}},
        }
    }
    state = MagicMock()
    state.attributes = {"last_seen": "2026-01-01T00:00:00+00:00"}
    hass.states.get.return_value = state

    reg_entry = MagicMock()
    reg_entry.domain = "sensor"
    with (
        patch("custom_components.comet_wifi.diagnostics.er.async_get") as mock_get,
        patch(
            "custom_components.comet_wifi.diagnostics.er.async_entries_for_config_entry",
            return_value=[reg_entry, reg_entry],
        ),
    ):
        registry = MagicMock()
        registry.async_get_entity_id.return_value = "device_tracker.test"
        mock_get.return_value = registry
        result = await async_get_config_entry_diagnostics(hass, _make_entry())

    assert result["device"] == {
        "mac_address": "********4455",
        "mqtt_username": "AB***",
    }
    dumped = json.dumps(result)
    for private in (
        "001122334455",
        "ABCD1234",
        "Test Thermostat",
        "device_tracker.test",
    ):
        assert private not in dumped
    assert result["version"] == MANIFEST_VERSION
    assert result["options"]["mqtt_password"] == "***REDACTED***"  # noqa: S105
    assert result["options"]["offset_000000000001"] == 2.0
    assert result["offsets"] == {"000000000001": 2.0}
    assert result["window_config"] == {"mode": "auto"}
    assert "holiday_config" not in result
    assert result["platform_counts"] == {"sensor": 2}
    assert result["tracker"] == {
        "registered": True,
        "last_seen": "2026-01-01T00:00:00+00:00",
    }


@pytest.mark.asyncio
async def test_diagnostics_no_registry() -> None:
    """Registry lookup failure degrades to empty platform info."""
    hass = MagicMock()
    hass.data = {}
    with patch(
        "custom_components.comet_wifi.diagnostics.er.async_get",
        side_effect=AttributeError("gone"),
    ):
        result = await async_get_config_entry_diagnostics(hass, _make_entry())
    assert result["platform_counts"] == {}
    assert result["tracker"] == {"registered": False, "last_seen": None}
    assert result["offsets"] == {}


@pytest.mark.asyncio
async def test_diagnostics_registry_entries_fail() -> None:
    """Entry enumeration failure resets platform info."""
    hass = MagicMock()
    hass.data = {}
    with (
        patch("custom_components.comet_wifi.diagnostics.er.async_get") as mock_get,
        patch(
            "custom_components.comet_wifi.diagnostics.er.async_entries_for_config_entry",
            side_effect=LookupError("gone"),
        ),
    ):
        mock_get.return_value = MagicMock()
        result = await async_get_config_entry_diagnostics(hass, _make_entry())
    assert result["platform_counts"] == {}
    assert result["tracker"]["registered"] is False


@pytest.mark.asyncio
async def test_diagnostics_tracker_states() -> None:
    """Tracker without state or without string last_seen yields None."""
    hass = MagicMock()
    hass.data = {}
    hass.states.get.return_value = None
    with (
        patch("custom_components.comet_wifi.diagnostics.er.async_get") as mock_get,
        patch(
            "custom_components.comet_wifi.diagnostics.er.async_entries_for_config_entry",
            return_value=[],
        ),
    ):
        registry = MagicMock()
        registry.async_get_entity_id.return_value = "device_tracker.test"
        mock_get.return_value = registry
        result = await async_get_config_entry_diagnostics(hass, _make_entry())
    assert result["tracker"]["last_seen"] is None

    bad_state = MagicMock()
    bad_state.attributes = {"last_seen": 12345}
    hass.states.get.return_value = bad_state
    with (
        patch("custom_components.comet_wifi.diagnostics.er.async_get") as mock_get,
        patch(
            "custom_components.comet_wifi.diagnostics.er.async_entries_for_config_entry",
            return_value=[],
        ),
    ):
        mock_get.return_value = registry
        result = await async_get_config_entry_diagnostics(hass, _make_entry())
    assert result["tracker"]["last_seen"] is None


@pytest.mark.asyncio
async def test_diagnostics_non_string_entity_id_and_offsets() -> None:
    """Non-string entity IDs and non-dict offsets normalize to empty."""
    hass = MagicMock()
    hass.data = {"comet_wifi": {"mac_offsets": ["not", "a", "dict"]}}
    with (
        patch("custom_components.comet_wifi.diagnostics.er.async_get") as mock_get,
        patch(
            "custom_components.comet_wifi.diagnostics.er.async_entries_for_config_entry",
            return_value=[],
        ),
    ):
        registry = MagicMock()
        registry.async_get_entity_id.return_value = 123
        mock_get.return_value = registry
        result = await async_get_config_entry_diagnostics(hass, _make_entry())
    assert result["tracker"]["registered"] is False
    assert result["offsets"] == {}


@pytest.mark.asyncio
async def test_diagnostics_broken_hass_data() -> None:
    """hass.data.get raising degrades sections and offsets to empty."""
    hass = MagicMock()
    hass.data.get.side_effect = AttributeError("broken")
    with patch(
        "custom_components.comet_wifi.diagnostics.er.async_get",
        side_effect=TypeError("gone"),
    ):
        result = await async_get_config_entry_diagnostics(hass, _make_entry())
    assert result["offsets"] == {}
    assert result["window_config"] == {}
