"""Property tests: the codecs must survive anything a thermostat may send."""

from collections.abc import Callable
from contextlib import suppress
from datetime import datetime, time
from ipaddress import IPv4Address

from hypothesis import example, given, strategies as st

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
from custom_components.comet_wifi.const import (
    DAYS_OF_WEEK,
    MAX_SCHEDULE_SETPOINTS_PER_DAY,
    SCHEDULE_TOPICS,
)
from custom_components.comet_wifi.helpers import decode_holiday_payload

# Near-valid payloads find more than random text; "+-_ " are accepted by int().
PAYLOADS = st.one_of(
    st.text(alphabet="0123456789ABCDEFabcdef", max_size=40),
    st.text(alphabet="0123456789ABCDEF+-_ #", max_size=12),
    st.text(max_size=12),
)

SETPOINTS = st.lists(
    st.tuples(
        st.integers(min_value=0, max_value=143).map(lambda i: divmod(i * 10, 60)),
        st.integers(min_value=15, max_value=57).map(lambda half: half / 2),
    ),
    max_size=MAX_SCHEDULE_SETPOINTS_PER_DAY,
    unique_by=lambda setpoint: setpoint[0],
)


def _decode[T](decoder: Callable[[str], T], payload: str) -> T | None:
    """Decode a payload; ValueError is the only error a decoder may raise."""
    with suppress(ValueError):
        return decoder(payload)
    return None


@given(day_index=st.integers(min_value=0, max_value=6), setpoints=SETPOINTS)
def test_schedule_round_trip(
    day_index: int, setpoints: list[tuple[tuple[int, int], float]]
) -> None:
    """Every schedule the device supports survives encoding and decoding."""
    payload = encode_day_schedule(
        DAYS_OF_WEEK[day_index],
        [{"time": time(*at), "temperature": temp} for at, temp in setpoints],
    )
    decoded = decode_schedule(SCHEDULE_TOPICS[day_index], payload)
    assert [(s["time"], s["temperature"]) for s in decoded] == [
        (f"{hour:02d}:{minute:02d}", temp) for (hour, minute), temp in sorted(setpoints)
    ]


@given(
    sensitivity=st.integers(min_value=0, max_value=255),
    duration=st.integers(min_value=0, max_value=255),
)
def test_window_config_round_trip(sensitivity: int, duration: int) -> None:
    """Window settings survive encoding and decoding."""
    sens_byte = f"{sensitivity:02X}"
    assert decode_window_config(encode_window_config(sens_byte, duration)) == (
        sens_byte,
        duration,
    )


@given(
    moment=st.datetimes(
        min_value=datetime(2000, 1, 1), max_value=datetime(2255, 12, 31)
    )
)
def test_clock_decodes_every_moment(moment: datetime) -> None:
    """Every date and time the payload can express decodes to itself."""
    moment = moment.replace(second=0, microsecond=0)
    payload = (
        f"{moment.minute:02X}{moment.hour:02X}{moment.day:02X}"
        f"{moment.month:02X}{moment.year - 2000:02X}"
    )
    assert decode_clock(payload) == moment


@given(suffix=st.sampled_from(SCHEDULE_TOPICS), payload=PAYLOADS)
def test_schedule_from_any_payload(suffix: str, payload: str) -> None:
    """Decoded setpoints are always sorted, on the grid and in range."""
    setpoints = _decode(lambda raw: decode_schedule(suffix, raw), payload) or []
    minutes = [int(s["total_minutes"]) for s in setpoints]
    assert minutes == sorted(minutes)
    assert all(0 <= m < 24 * 60 and m % 10 == 0 for m in minutes)
    assert all(5.0 <= float(s["temperature"]) <= 30.0 for s in setpoints)


@given(payload=PAYLOADS)
@example(payload="08-1")
def test_window_config_from_any_payload(payload: str) -> None:
    """A decoded window config can always be sent back."""
    if (config := _decode(decode_window_config, payload)) is not None:
        assert encode_window_config(*config) == f"{config[0]}{config[1]:02X}"


@given(payload=PAYLOADS)
@example(payload="04-1000000")
def test_ip_from_any_payload(payload: str) -> None:
    """A decoded IP is always a valid address."""
    if (address := _decode(decode_ip, payload)) is not None:
        assert str(IPv4Address(address)) == address


@given(payload=PAYLOADS)
def test_scalars_from_any_payload(payload: str) -> None:
    """Temperature, battery and clock stay in range or are rejected."""
    if (temperature := _decode(decode_temperature, payload)) is not None:
        assert 0.0 <= temperature <= 50.0
    if (battery := _decode(decode_battery, payload)) is not None:
        assert 0 <= battery <= 100
    _decode(decode_clock, payload)


@given(topic=st.text(alphabet="02/AVS #+", max_size=30))
def test_parse_topic_from_any_text(topic: str) -> None:
    """Parsing never raises and never returns empty parts."""
    if (parts := parse_topic(topic)) is not None:
        assert all(parts)


@given(
    payload=st.one_of(
        PAYLOADS, st.text(alphabet="0123456789ABCDEF+-_ ", min_size=18, max_size=18)
    )
)
@example(payload="-10101010001010115")
@example(payload="00010101000101 1-1")
def test_holiday_from_any_payload(payload: str) -> None:
    """A decoded holiday never contains negative values."""
    if (holiday := decode_holiday_payload(payload)) is not None:
        assert holiday.start_hour >= 0
        assert holiday.end_hour >= 0
        assert holiday.target_temperature >= 0
