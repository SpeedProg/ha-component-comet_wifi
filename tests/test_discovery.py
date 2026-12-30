"""Tests for the Eurotronic Comet Wi-Fi discovery helpers."""

from unittest.mock import MagicMock

from custom_components.comet_wifi.const import (
    BROADCAST_MAC,
    BROADCAST_MQTT_USERNAME,
    DOMAIN,
)
from custom_components.comet_wifi.discovery import (
    MAX_DISCOVERED_DEVICES,
    is_broadcast,
    parse_and_register,
    register_discovered,
)


def _hass() -> MagicMock:
    hass = MagicMock()
    hass.data = {}
    hass.config_entries.async_entries.return_value = []
    return hass


def test_is_broadcast() -> None:
    """Broadcast identities detect on either field."""
    assert is_broadcast(BROADCAST_MQTT_USERNAME, "001122334455") is True
    assert is_broadcast("USER", BROADCAST_MAC) is True
    assert is_broadcast("USER", "001122334455") is False


def test_register_discovered_new() -> None:
    """First sighting stores and reports new."""
    hass = _hass()
    assert register_discovered(hass, "USER", "001122334455") is True
    assert hass.data[DOMAIN]["discovered_devices"] == {"001122334455": "USER"}


def test_register_discovered_known_same() -> None:
    """Repeat sightings report known without patching."""
    hass = _hass()
    hass.data[DOMAIN] = {"discovered_devices": {"001122334455": "USER"}}
    assert register_discovered(hass, "USER", "001122334455") is False
    hass.config_entries.async_update_entry.assert_not_called()


def test_register_discovered_reprovisioned() -> None:
    """Changed usernames update the store and patch the entry."""
    hass = _hass()
    hass.data[DOMAIN] = {"discovered_devices": {"001122334455": "OLD"}}
    entry = MagicMock()
    entry.data = {"mac_address": "001122334455", "mqtt_username": "OLD"}
    hass.config_entries.async_entries.return_value = [entry]
    assert register_discovered(hass, "NEW", "001122334455") is False
    assert hass.data[DOMAIN]["discovered_devices"] == {"001122334455": "NEW"}
    hass.config_entries.async_update_entry.assert_called_once()


def test_register_discovered_map_full() -> None:
    """A full discovery map ignores newcomers."""
    hass = _hass()
    hass.data[DOMAIN] = {
        "discovered_devices": {
            f"MAC{i:04d}": "USER" for i in range(MAX_DISCOVERED_DEVICES)
        }
    }
    assert register_discovered(hass, "USER", "NEWCOMER12") is False
    assert "NEWCOMER12" not in hass.data[DOMAIN]["discovered_devices"]


def test_parse_and_register_valid() -> None:
    """Valid device topics parse and register."""
    hass = _hass()
    assert parse_and_register(hass, "02/USER/001122334455/V/A0") == (
        "USER",
        "001122334455",
    )


def test_parse_and_register_invalid_or_broadcast() -> None:
    """Garbage and broadcast topics yield None without storing."""
    hass = _hass()
    assert parse_and_register(hass, "garbage") is None
    assert parse_and_register(hass, f"02/{BROADCAST_MQTT_USERNAME}/MAC/V/A0") is None
    assert parse_and_register(hass, f"02/USER/{BROADCAST_MAC}/V/A0") is None
    assert hass.data == {}


def test_patch_entry_username_skips_matching() -> None:
    """Entries already on the fresh username stay untouched."""
    hass = _hass()
    entry = MagicMock()
    entry.data = {"mac_address": "001122334455", "mqtt_username": "NEW"}
    hass.config_entries.async_entries.return_value = [entry]
    assert register_discovered(hass, "NEW", "001122334455") is True
    hass.config_entries.async_update_entry.assert_not_called()


def test_patch_entry_username_lookup_failure() -> None:
    """Registry access failure degrades silently."""
    hass = _hass()
    hass.config_entries.async_entries.side_effect = AttributeError("gone")
    assert register_discovered(hass, "NEW", "001122334455") is True


def test_patch_entry_username_update_failure() -> None:
    """Update failure logs instead of raising."""
    hass = _hass()
    entry = MagicMock()
    entry.data = {"mac_address": "001122334455", "mqtt_username": "OLD"}
    hass.config_entries.async_entries.return_value = [entry, entry]
    hass.config_entries.async_update_entry.side_effect = ValueError("locked")
    assert register_discovered(hass, "NEW", "001122334455") is True


def test_patch_entry_username_ignores_other_macs() -> None:
    """Entries for other devices never patch."""
    hass = _hass()
    entry = MagicMock()
    entry.data = {"mac_address": "FFFFFFFFFFFF", "mqtt_username": "OLD"}
    hass.config_entries.async_entries.return_value = [entry]
    assert register_discovered(hass, "NEW", "001122334455") is True
    hass.config_entries.async_update_entry.assert_not_called()
