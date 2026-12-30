"""Single hex/protocol authority for Comet Wi-Fi MQTT payloads."""

from datetime import datetime
import logging
import string
from typing import Any

import voluptuous as vol

from .const import (
    DAYS_OF_WEEK,
    MAX_SCHEDULE_HEX_LEN,
    MAX_SCHEDULE_SETPOINTS_PER_DAY,
    MAX_TEMP,
    MIN_TEMP,
    SCHEDULE_TOPICS,
    SLOT_DURATION_MINUTES,
    SLOTS_PER_DAY,
    SUB_SLOT_MINUTES,
    SUB_SLOT_SHIFT,
    TEMP_BYTE_SUB_SLOT_MASK,
    TEMP_BYTE_VALUE_MASK,
)

_LOGGER = logging.getLogger(__name__)

_SCHEDULE_MIN_TEMP = 5.0
_SCHEDULE_MAX_TEMP = 30.0
_HEX_DIGITS = frozenset(string.hexdigits)


def parse_hex(value: str) -> int:
    """Parse hex digits only; int() would also accept signs, spaces and '_'.

    Args:
        value: Hex digits without prefix.

    Returns:
        The parsed non-negative integer.

    Raises:
        ValueError: If value is empty or contains anything but hex digits.
    """
    if not value or not _HEX_DIGITS.issuperset(value):
        raise ValueError(f"Invalid hex digits: {value!r}")
    return int(value, 16)


def parse_topic(topic: str) -> tuple[str, str, str, str] | None:
    """Parse a Comet Wi-Fi MQTT topic into its components.

    Args:
        topic: Full MQTT topic string (e.g. ``'02/USER/MAC/V/A0'``).

    Returns:
        Tuple of ``(mqtt_username, mac, namespace, suffix)`` if valid,
        otherwise None.
    """
    parts = topic.strip().split("/")
    if len(parts) < 5 or parts[0] != "02":
        return None
    mqtt_username = parts[1]
    mac = parts[2]
    namespace = parts[-2]
    suffix = parts[-1]
    if not mqtt_username or not mac or not namespace or not suffix:
        return None
    return (mqtt_username, mac, namespace, suffix)


def decode_temperature(payload: str) -> float:
    """Decode a single-byte temperature payload to Celsius.

    Args:
        payload: Hex string payload (e.g. ``'2A'``), optionally with '#'.

    Returns:
        Temperature in Celsius.

    Raises:
        ValueError: If payload is not 2 hex chars or temp outside 0-50C.
    """
    cleaned = payload.strip().removeprefix("#").strip()
    if len(cleaned) != 2:
        raise ValueError(f"Invalid temperature payload length: {payload!r}")
    try:
        val = parse_hex(cleaned)
    except ValueError as ex:
        raise ValueError(f"Invalid temperature hex: {payload!r}") from ex
    temp = val / 2.0
    if not 0.0 <= temp <= 50.0:
        raise ValueError(f"Temperature {temp} outside 0-50C: {payload!r}")
    return temp


def decode_schedule(suffix: str, payload: str) -> list[dict[str, str | float | int]]:
    """Decode a daily heating schedule payload into sorted setpoints.

    Args:
        suffix: Schedule register suffix (e.g. ``'A8'`` for Monday).
        payload: Hex payload string, optionally with leading '#'.

    Returns:
        Sorted list of setpoint dicts with time, temperature, total_minutes.
        Empty list for empty payloads.

    Raises:
        ValueError: If suffix unknown or payload has odd hex length.
    """
    try:
        day_index = SCHEDULE_TOPICS.index(suffix)
    except ValueError as ex:
        raise ValueError(f"Unknown schedule suffix: {suffix!r}") from ex

    hex_data = payload.strip().removeprefix("#").strip()
    if hex_data in ("", "#"):
        return []
    if len(hex_data) > MAX_SCHEDULE_HEX_LEN:
        hex_data = hex_data[:MAX_SCHEDULE_HEX_LEN]
    if len(hex_data) % 2 == 1:
        raise ValueError(f"Odd-length schedule payload: {payload!r}")

    setpoints: list[dict[str, str | float | int]] = []
    for i in range(0, len(hex_data), 4):
        chunk = hex_data[i : i + 4]
        if len(chunk) < 4:
            continue
        try:
            time_byte = parse_hex(chunk[0:2])
            temp_byte = parse_hex(chunk[2:4])
        except ValueError:
            _LOGGER.error("Failed to parse schedule chunk: %s", chunk)
            continue

        day_offset = day_index * SLOTS_PER_DAY
        interval = time_byte - day_offset
        if not 0 <= interval < SLOTS_PER_DAY:
            continue
        base_minutes = interval * SLOT_DURATION_MINUTES
        sub_slot = (temp_byte & TEMP_BYTE_SUB_SLOT_MASK) >> SUB_SLOT_SHIFT
        total_minutes = base_minutes + sub_slot * SUB_SLOT_MINUTES
        hours = total_minutes // 60
        mins = total_minutes % 60
        if hours > 23 or mins % 10 != 0:
            continue
        temp_val = temp_byte & TEMP_BYTE_VALUE_MASK
        temp = temp_val / 2.0
        if temp < _SCHEDULE_MIN_TEMP:
            temp = _SCHEDULE_MIN_TEMP
        elif temp > _SCHEDULE_MAX_TEMP:
            temp = _SCHEDULE_MAX_TEMP
        time_str = f"{hours:02d}:{mins:02d}"
        setpoints.append(
            {
                "time": time_str,
                "temperature": temp,
                "total_minutes": total_minutes,
            }
        )

    return sorted(setpoints, key=lambda s: int(s["total_minutes"]))


def encode_day_schedule(day_name: str, setpoints: list[dict[str, Any]]) -> str:
    """Encode a single day's schedule into a hex payload string.

    Args:
        day_name: Weekday name (e.g. ``'monday'``).
        setpoints: List of setpoint dicts with time and temperature.

    Returns:
        Hex payload string without leading '#'.

    Raises:
        vol.Invalid: If day unknown, too many setpoints, bad minutes,
            or temperature outside 7.5-28.5C.
    """
    try:
        day_index = DAYS_OF_WEEK.index(day_name.lower())
    except ValueError as ex:
        raise vol.Invalid(f"Unknown day: {day_name!r}") from ex
    if len(setpoints) > MAX_SCHEDULE_SETPOINTS_PER_DAY:
        raise vol.Invalid(
            f"At most {MAX_SCHEDULE_SETPOINTS_PER_DAY} setpoints per day."
        )
    sorted_setpoints = sorted(
        setpoints, key=lambda s: s["time"].hour * 60 + s["time"].minute
    )
    hex_payload = ""
    for s in sorted_setpoints:
        t = s["time"]
        temp = s["temperature"]
        try:
            hour = int(t.hour)
            minute = int(t.minute)
            temp_f = float(temp)
        except (AttributeError, TypeError, ValueError) as ex:
            raise vol.Invalid(f"Invalid setpoint {s!r}: {ex}") from ex
        total_minutes = hour * 60 + minute
        if total_minutes % SUB_SLOT_MINUTES != 0:
            raise vol.Invalid(
                f"Schedule time {hour:02d}:{minute:02d} has unsupported minute value; "
                f"must be a multiple of {SUB_SLOT_MINUTES} "
                "(i.e. :00, :10, :20, :30, :40, :50)"
            )
        if not MIN_TEMP <= temp_f <= MAX_TEMP:
            raise vol.Invalid(
                f"Schedule temperature {temp_f} outside {MIN_TEMP}-{MAX_TEMP}C."
            )
        time_byte = (day_index * SLOTS_PER_DAY) + (
            total_minutes // SLOT_DURATION_MINUTES
        )
        sub_slot = (total_minutes % SLOT_DURATION_MINUTES) // SUB_SLOT_MINUTES
        temp_byte = (sub_slot << SUB_SLOT_SHIFT) | int(temp_f * 2.0)
        hex_payload += f"{time_byte:02X}{temp_byte:02X}"
    if len(hex_payload) > MAX_SCHEDULE_HEX_LEN:
        raise vol.Invalid("Encoded schedule exceeds maximum length.")
    return hex_payload


def decode_window_config(payload: str) -> tuple[str, int]:
    """Decode a window-config (A5) payload.

    Args:
        payload: Hex payload string (e.g. ``'081E'``), optionally with '#'.

    Returns:
        Tuple of ``(sensitivity_byte, duration_minutes)``.

    Raises:
        ValueError: If payload too short or contains invalid hex.
    """
    cleaned = payload.strip().removeprefix("#").strip()
    if len(cleaned) < 4:
        raise ValueError(f"Invalid window config payload: {payload!r}")
    sens_byte = cleaned[0:2].upper()
    try:
        parse_hex(sens_byte)
        duration_minutes = parse_hex(cleaned[2:4])
    except ValueError as ex:
        raise ValueError(f"Invalid window config hex: {payload!r}") from ex
    return (sens_byte, duration_minutes)


def encode_window_config(sens_byte: str, duration: int) -> str:
    """Encode a window-config (A5) payload.

    Args:
        sens_byte: Two-char sensitivity hex byte (e.g. ``'08'``).
        duration: Duration in minutes (0-255).

    Returns:
        Hex payload string without leading '#'.

    Raises:
        ValueError: If inputs are out of range or malformed.
    """
    sens = sens_byte.strip().upper()
    if len(sens) != 2:
        raise ValueError(f"Invalid sensitivity byte: {sens_byte!r}")
    try:
        parse_hex(sens)
    except ValueError as ex:
        raise ValueError(f"Invalid sensitivity hex: {sens_byte!r}") from ex
    if not 0 <= duration <= 255:
        raise ValueError(f"Invalid window duration: {duration!r}")
    return f"{sens}{duration:02X}"


def decode_clock(payload: str) -> datetime:
    """Decode a device-clock (A4) payload to datetime.

    Args:
        payload: 10-char hex payload (MMHHDDMMYY), optionally with '#'.

    Returns:
        Naive datetime for the device clock.

    Raises:
        ValueError: If payload malformed or hour/minute out of range.
    """
    cleaned = payload.strip().removeprefix("#").strip()
    if len(cleaned) != 10:
        raise ValueError(f"Invalid clock payload length: {payload!r}")
    try:
        minute = parse_hex(cleaned[0:2])
        hour = parse_hex(cleaned[2:4])
        day = parse_hex(cleaned[4:6])
        month = parse_hex(cleaned[6:8])
        year = parse_hex(cleaned[8:10]) + 2000
    except ValueError as ex:
        raise ValueError(f"Invalid clock hex: {payload!r}") from ex
    if not 0 <= hour <= 23:
        raise ValueError(f"Clock hour out of range: {hour}")
    if not 0 <= minute <= 59:
        raise ValueError(f"Clock minute out of range: {minute}")
    # The payload carries no zone, so the result is naive on purpose.
    return datetime(year, month, day, hour, minute)  # noqa: DTZ001


def decode_ip(payload: str) -> str:
    """Decode a local-IP (B6) payload to dotted string.

    Args:
        payload: Hex payload string, optionally with '#'.

    Returns:
        Dotted IPv4 string (e.g. ``'192.0.2.15'``).

    Raises:
        ValueError: If payload shorter than 10 chars or invalid hex.
    """
    cleaned = payload.strip().removeprefix("#").strip()
    if len(cleaned) < 10:
        raise ValueError(f"Invalid IP payload length: {payload!r}")
    try:
        ip_bytes = [parse_hex(cleaned[i : i + 2]) for i in range(2, 10, 2)]
    except ValueError as ex:
        raise ValueError(f"Invalid IP hex: {payload!r}") from ex
    return ".".join(str(b) for b in ip_bytes)


def decode_battery(payload: str) -> int:
    """Decode a battery (A6) payload to percentage.

    Args:
        payload: Hex payload string (e.g. ``'1E'``), optionally with '#'.

    Returns:
        Battery percentage clamped to 0-100.

    Raises:
        ValueError: If payload empty or invalid hex.
    """
    cleaned = payload.strip().removeprefix("#").strip()
    if len(cleaned) == 0:
        raise ValueError(f"Invalid battery payload: {payload!r}")
    try:
        val = parse_hex(cleaned)
    except ValueError as ex:
        raise ValueError(f"Invalid battery hex: {payload!r}") from ex
    return max(0, min(100, val))


__all__ = [
    "decode_battery",
    "decode_clock",
    "decode_ip",
    "decode_schedule",
    "decode_temperature",
    "decode_window_config",
    "encode_day_schedule",
    "encode_window_config",
    "parse_hex",
    "parse_topic",
]
