"""Tests for the Eurotronic Comet Wi-Fi hex/protocol codecs."""

from datetime import datetime, time

import pytest
import voluptuous as vol

from custom_components.comet_wifi.codecs import (
    decode_battery,
    decode_clock,
    decode_ip,
    decode_schedule,
    decode_temperature,
    decode_window_config,
    encode_day_schedule,
    encode_window_config,
    parse_topic,
)


def test_parse_topic_valid() -> None:
    """Well-formed topics split into identity parts."""
    assert parse_topic("02/USER1234/AABBCCDDEEFF/V/A0") == (
        "USER1234",
        "AABBCCDDEEFF",
        "V",
        "A0",
    )


def test_parse_topic_invalid() -> None:
    """Short, mis-prefixed, or empty-segment topics reject."""
    assert parse_topic("02/USER/V/A0") is None
    assert parse_topic("01/USER/MAC/V/A0") is None
    assert parse_topic("02//MAC/V/A0") is None
    assert parse_topic("02/USER//V/A0") is None
    assert parse_topic("") is None


def test_decode_temperature() -> None:
    """Hex payloads decode to half-degree Celsius."""
    assert decode_temperature("2A") == 21.0
    assert decode_temperature("#2A") == 21.0
    assert decode_temperature("  #2A  ") == 21.0
    assert decode_temperature("00") == 0.0
    assert decode_temperature("64") == 50.0


def test_decode_temperature_invalid() -> None:
    """Bad lengths, hex, and ranges raise."""
    with pytest.raises(ValueError, match="length"):
        decode_temperature("2")
    with pytest.raises(ValueError, match="length"):
        decode_temperature("2A2A")
    with pytest.raises(ValueError, match="hex"):
        decode_temperature("ZZ")
    with pytest.raises(ValueError, match="outside"):
        decode_temperature("FF")
    with pytest.raises(ValueError, match="length"):
        decode_temperature("")


def test_decode_schedule_empty() -> None:
    """Empty payloads yield no setpoints."""
    assert decode_schedule("A8", "") == []
    assert decode_schedule("A8", "#") == []
    assert decode_schedule("A8", "   ") == []


def test_decode_schedule_unknown_suffix() -> None:
    """Unknown register suffixes raise."""
    with pytest.raises(ValueError, match="Unknown schedule suffix"):
        decode_schedule("ZZ", "092B")


def test_decode_schedule_odd_length() -> None:
    """Odd hex lengths raise."""
    with pytest.raises(ValueError, match="Odd-length"):
        decode_schedule("A8", "092")


def test_decode_schedule_happy_path() -> None:
    """Valid chunks decode to sorted setpoints."""
    result = decode_schedule("A8", "122B092B")
    assert [(s["time"], s["temperature"]) for s in result] == [
        ("06:00", 21.5),
        ("12:00", 21.5),
    ]


def test_decode_schedule_sub_slot() -> None:
    """Sub-slot bits add 10-minute resolution."""
    result = decode_schedule("A8", "096B")
    assert result == [{"time": "06:10", "temperature": 21.5, "total_minutes": 370}]


def test_decode_schedule_temperature_clamp() -> None:
    """Out-of-range decoded temps clamp to the schedule band."""
    assert decode_schedule("A8", "093F")[0]["temperature"] == 30.0
    assert decode_schedule("A8", "0900")[0]["temperature"] == 5.0


def test_decode_schedule_skips_bad_chunks() -> None:
    """Bad hex, wrong-day offsets, and short tails skip gracefully."""
    result = decode_schedule("A8", "ZZZZ" + "092B" + "2E2B" + "09")
    assert [(s["time"], s["temperature"]) for s in result] == [("06:00", 21.5)]


def test_decode_schedule_truncates_long_payloads() -> None:
    """Payloads beyond the max hex length truncate."""
    payload = "092B" * 10  # 40 chars > 36 max
    assert len(decode_schedule("A8", payload)) == 9


def test_encode_day_schedule_roundtrip() -> None:
    """Encoded schedules decode back to the same setpoints."""
    setpoints = [
        {"time": time(6, 0), "temperature": 21.5},
        {"time": time(22, 30), "temperature": 18.0},
    ]
    hex_payload = encode_day_schedule("monday", setpoints)
    decoded = decode_schedule("A8", hex_payload)
    assert [(s["time"], s["temperature"]) for s in decoded] == [
        ("06:00", 21.5),
        ("22:30", 18.0),
    ]


def test_encode_day_schedule_sub_slot() -> None:
    """10-minute times encode the sub-slot field."""
    hex_payload = encode_day_schedule(
        "monday", [{"time": time(6, 10), "temperature": 20.0}]
    )
    assert decode_schedule("A8", hex_payload)[0]["time"] == "06:10"


def test_encode_day_schedule_invalid() -> None:
    """Bad days, counts, minutes, temps, and shapes raise vol.Invalid."""
    good = [{"time": time(6, 0), "temperature": 21.5}]
    with pytest.raises(vol.Invalid, match="Unknown day"):
        encode_day_schedule("funday", good)
    with pytest.raises(vol.Invalid, match="At most"):
        encode_day_schedule("monday", good * 10)
    with pytest.raises(vol.Invalid, match="unsupported minute"):
        encode_day_schedule("monday", [{"time": time(6, 5), "temperature": 21.5}])
    with pytest.raises(vol.Invalid, match="outside"):
        encode_day_schedule("monday", [{"time": time(6, 0), "temperature": 5.0}])
    with pytest.raises(vol.Invalid, match="outside"):
        encode_day_schedule("monday", [{"time": time(6, 0), "temperature": 30.0}])
    with pytest.raises(vol.Invalid, match="Invalid setpoint"):
        encode_day_schedule("monday", [{"time": time(6, 0), "temperature": object()}])


def test_decode_window_config() -> None:
    """Window config splits into sensitivity and duration."""
    assert decode_window_config("081E") == ("08", 30)
    assert decode_window_config("#081e") == ("08", 30)


def test_decode_window_config_invalid() -> None:
    """Short or non-hex payloads raise."""
    with pytest.raises(ValueError, match="Invalid window config payload"):
        decode_window_config("08")
    with pytest.raises(ValueError, match="Invalid window config payload"):
        decode_window_config("")
    with pytest.raises(ValueError, match="Invalid window config hex"):
        decode_window_config("ZZZZ")


def test_encode_window_config() -> None:
    """Window config encodes to uppercase hex."""
    assert encode_window_config("08", 30) == "081E"
    assert encode_window_config(" 08 ", 0) == "0800"


def test_encode_window_config_invalid() -> None:
    """Bad sensitivity bytes and durations raise."""
    with pytest.raises(ValueError, match="sensitivity byte"):
        encode_window_config("8", 30)
    with pytest.raises(ValueError, match="sensitivity hex"):
        encode_window_config("ZZ", 30)
    with pytest.raises(ValueError, match="window duration"):
        encode_window_config("08", 256)
    with pytest.raises(ValueError, match="window duration"):
        encode_window_config("08", -1)


def test_decode_clock() -> None:
    """Clock payloads decode to naive datetimes."""
    assert decode_clock("1E0E0F061A") == datetime(2026, 6, 15, 14, 30)
    assert decode_clock("#1E0E0F061A") == datetime(2026, 6, 15, 14, 30)


def test_decode_clock_invalid() -> None:
    """Bad lengths, hex, and ranges raise."""
    with pytest.raises(ValueError, match="length"):
        decode_clock("1E0E0F06")
    with pytest.raises(ValueError, match="hex"):
        decode_clock("ZZ0E0F061A")
    with pytest.raises(ValueError, match="hour"):
        decode_clock("1E180F061A")
    with pytest.raises(ValueError, match="minute"):
        decode_clock("3C0E0F061A")


def test_decode_ip() -> None:
    """IP payloads decode the trailing four bytes."""
    assert decode_ip("00C000021E") == "192.0.2.30"
    assert decode_ip("#00C000021E") == "192.0.2.30"


def test_decode_ip_invalid() -> None:
    """Short or non-hex payloads raise."""
    with pytest.raises(ValueError, match="length"):
        decode_ip("00C0")
    with pytest.raises(ValueError, match="hex"):
        decode_ip("00ZZZZZZZZ")


def test_decode_battery() -> None:
    """Battery payloads parse and clamp to percent."""
    assert decode_battery("1E") == 30
    assert decode_battery("#64") == 100
    assert decode_battery("FF") == 100
    assert decode_battery("00") == 0


def test_decode_battery_invalid() -> None:
    """Empty or non-hex payloads raise."""
    with pytest.raises(ValueError, match="Invalid battery payload"):
        decode_battery("")
    with pytest.raises(ValueError, match="Invalid battery payload"):
        decode_battery("   ")
    with pytest.raises(ValueError, match="Invalid battery hex"):
        decode_battery("ZZ")
