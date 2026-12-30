"""Support for Eurotronic Comet Wi-Fi Climate entity."""

import importlib
import logging
from typing import Any

from homeassistant.components.climate import ClimateEntity
from homeassistant.components.climate.const import (
    PRESET_AWAY,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DAYS_OF_WEEK,
    DEFAULT_TARGET_TEMP,
    DOMAIN,
    MAX_TEMP,
    MIN_TEMP,
    NAMESPACE_SET,
    NAMESPACE_VALUE,
    PAYLOAD_PRESET_CALIBRATION,
    PAYLOAD_PRESET_NORMAL,
    PAYLOAD_PRESET_WINDOW_OPEN,
    PRESET_CALIBRATION,
    PRESET_NORMAL,
    PRESET_WINDOW_OPEN,
    SCHEDULE_TOPICS,
    SLOT_DURATION_MINUTES,
    SLOTS_PER_DAY,
    SUB_SLOT_MINUTES,
    SUB_SLOT_SHIFT,
    SYNC_TEMP_MODE,
    TARGET_TEMP_STEP,
    TEMP_BYTE_SUB_SLOT_MASK,
    TEMP_BYTE_VALUE_MASK,
    TOPIC_CURRENT_TEMP,
    TOPIC_HOLIDAY_CONFIG,
    TOPIC_OPERATING_MODE,
    TOPIC_SYNC,
    TOPIC_TARGET_TEMP,
    VAL_MODE_CALIBRATION_BITS,
    VAL_MODE_KEYLOCK_ACTIVE,
    VAL_MODE_NORMAL,
    VAL_MODE_WINDOW_OPEN,
)
from .helpers import (
    async_dispatcher_signal,
    async_publish_safe,
    decode_holiday_payload,
    get_device_info,
    make_topic,
    redact_mac,
    redact_topic,
)
from .holiday import (
    async_activate_holiday,
    async_clear_holiday,
    resolve_holiday_from_states,
)

_LOGGER = logging.getLogger(__name__)


def _decode_with_codecs(
    suffix: str, payload: str
) -> list[dict[str, str | float | int]] | None:
    """Decode a schedule via codecs.decode_schedule when importable.

    Use a lazy import so a missing or unloadable codecs module never
    prevents this platform from loading; return None to signal that the
    hardened inline decoder should be used instead.
    """
    try:
        module = importlib.import_module(".codecs", __package__)
    except ImportError, SyntaxError:
        return None
    decode = getattr(module, "decode_schedule", None)
    if not callable(decode):
        return None
    try:
        result = decode(suffix, payload)
    except AttributeError, TypeError, ValueError:
        return None
    return result if isinstance(result, list) else None


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Climate entity."""
    mqtt_username = config_entry.data["mqtt_username"]
    mac = config_entry.data["mac_address"]
    name = config_entry.data["name"]

    async_add_entities([CometWifiClimate(config_entry, mqtt_username, mac, name)])


class CometWifiClimate(ClimateEntity):
    """Representation of a Eurotronic Comet Wi-Fi Thermostat."""

    _attr_has_entity_name = (
        False  # Entity manages its own full name via the `name` property
    )
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.PRESET_MODE
    )
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = MIN_TEMP
    _attr_max_temp = MAX_TEMP
    _attr_target_temperature_step = TARGET_TEMP_STEP
    _attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]
    _attr_preset_modes = [
        PRESET_NORMAL,
        PRESET_WINDOW_OPEN,
        PRESET_CALIBRATION,
        PRESET_AWAY,
    ]

    def __init__(
        self,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the Climate entity."""
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._name = name
        self._current_temp: float | None = None
        self._target_temp: float | None = None
        self._last_active_target_temp: float = DEFAULT_TARGET_TEMP
        self._preset_mode: str = PRESET_NORMAL
        self._schedules: dict[str, list[dict[str, str | float | int]]] = {
            day: [] for day in DAYS_OF_WEEK
        }
        self._holiday_entity_id: str | None = None
        self._has_seen_telemetry = False

        self._attr_unique_id = f"{mac}_climate"
        self._attr_device_info = get_device_info(mac, name)

    @property
    def name(self) -> str:
        """Return the display name for the entity."""
        return self._name

    @property
    def current_temperature(self) -> float | None:
        """Return the current temperature."""
        return self._current_temp

    @property
    def target_temperature(self) -> float | None:
        """Return target temperature."""
        return self._target_temp

    @property
    def hvac_mode(self) -> HVACMode:
        """Return current HVAC mode based on target temperature."""
        if self._target_temp is not None and self._target_temp <= MIN_TEMP:
            return HVACMode.OFF
        return HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction | None:
        """Return current HVAC action."""
        if self.hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        if self._current_temp is not None and self._target_temp is not None:
            if self._current_temp < self._target_temp:
                return HVACAction.HEATING
            return HVACAction.IDLE
        return None

    @property
    def preset_mode(self) -> str | None:
        """Return the current preset mode."""
        return self._preset_mode

    @property
    def available(self) -> bool:
        """Return True once target or current temperature telemetry arrived.

        Telemetry-driven and anon-broker compatible: no per-entity timers,
        only the device tracker runs a periodic check.
        """
        return (
            self._has_seen_telemetry
            or self._target_temp is not None
            or self._current_temp is not None
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return entity extra state attributes."""
        attrs: dict[str, Any] = {}
        for day in DAYS_OF_WEEK:
            attrs[f"schedule_{day}"] = self._schedules[day]

        if not self._holiday_entity_id and self.hass:
            registry = er.async_get(self.hass)
            target_uid = f"{self._mac}_holiday"
            entity_id = registry.async_get_entity_id(
                "binary_sensor", DOMAIN, target_uid
            )
            if entity_id:
                self._holiday_entity_id = entity_id

        if self._holiday_entity_id:
            attrs["holiday_entity"] = self._holiday_entity_id
        return attrs

    async def async_added_to_hass(self) -> None:
        """Connect to dispatcher signals for telemetry updates."""

        @callback
        def async_target_temp_received(payload_str: str) -> None:
            try:
                val = int(payload_str, 16)
                temp = val / 2.0
                self._target_temp = temp
                if temp > MIN_TEMP:
                    self._last_active_target_temp = temp
                self._has_seen_telemetry = True
                self.async_write_ha_state()
            except ValueError:
                _LOGGER.error("Invalid target temp payload: %s", payload_str)

        @callback
        def async_current_temp_received(payload_str: str) -> None:
            try:
                self._current_temp = int(payload_str, 16) / 2.0
                self._has_seen_telemetry = True
                self.async_write_ha_state()
            except ValueError:
                _LOGGER.error("Invalid current temp payload: %s", payload_str)

        @callback
        def async_operating_mode_received(payload_str: str) -> None:
            try:
                val = int(payload_str, 16)
                known_bits = (
                    VAL_MODE_CALIBRATION_BITS
                    | VAL_MODE_KEYLOCK_ACTIVE
                    | VAL_MODE_WINDOW_OPEN
                )
                if val & ~known_bits:
                    _LOGGER.warning("Unknown operating mode on BD: %s", payload_str)
                elif val & VAL_MODE_CALIBRATION_BITS:
                    self._preset_mode = PRESET_CALIBRATION
                elif val & VAL_MODE_WINDOW_OPEN:
                    self._preset_mode = PRESET_WINDOW_OPEN
                elif val == VAL_MODE_NORMAL:
                    self._preset_mode = PRESET_NORMAL
                self.async_write_ha_state()
            except ValueError:
                _LOGGER.error("Invalid preset payload: %s", payload_str)

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_signal(self._mac, TOPIC_TARGET_TEMP, NAMESPACE_VALUE),
                async_target_temp_received,
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_signal(self._mac, TOPIC_CURRENT_TEMP, NAMESPACE_VALUE),
                async_current_temp_received,
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_signal(
                    self._mac, TOPIC_OPERATING_MODE, NAMESPACE_VALUE
                ),
                async_operating_mode_received,
            )
        )

        @callback
        def async_holiday_config_received(payload_str: str) -> None:
            if decode_holiday_payload(payload_str) is not None:
                self._preset_mode = PRESET_AWAY
            elif self._preset_mode == PRESET_AWAY:
                self._preset_mode = PRESET_NORMAL
            self.async_write_ha_state()

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                async_dispatcher_signal(
                    self._mac, TOPIC_HOLIDAY_CONFIG, NAMESPACE_VALUE
                ),
                async_holiday_config_received,
            )
        )

        for suffix in SCHEDULE_TOPICS:

            @callback
            def async_schedule_received(payload_str: str, s: str = suffix) -> None:
                self._decode_schedule(s, payload_str)
                self.async_write_ha_state()

            self.async_on_remove(
                async_dispatcher_connect(
                    self.hass,
                    async_dispatcher_signal(self._mac, suffix, NAMESPACE_VALUE),
                    async_schedule_received,
                )
            )

    def _decode_schedule(self, suffix: str, payload: str) -> None:
        """Decode daily heating schedules from raw hex payload.

        Delegate to codecs.decode_schedule when that module is importable;
        otherwise fall back to the hardened inline decoder.
        """
        day_index = SCHEDULE_TOPICS.index(suffix)
        day_name = DAYS_OF_WEEK[day_index]
        decoded = _decode_with_codecs(suffix, payload)
        if decoded is not None:
            self._schedules[day_name] = decoded
            return
        self._decode_schedule_inline(day_index, day_name, payload)

    def _decode_schedule_inline(
        self, day_index: int, day_name: str, payload: str
    ) -> None:
        """Decode a daily schedule inline with strict range validation."""
        # Cap input length: a full day holds at most 9 setpoints (36 chars).
        hex_data = payload[:40]

        # Split into 2-byte chunk pairs (4 hex characters each)
        setpoints: list[dict[str, str | float | int]] = []
        for i in range(0, len(hex_data), 4):
            chunk = hex_data[i : i + 4]
            if len(chunk) < 4:
                continue
            try:
                time_byte = int(chunk[0:2], 16)
                temp_byte = int(chunk[2:4], 16)
            except ValueError:
                _LOGGER.error("Failed to parse schedule chunk: %s", chunk)
                continue

            # Decode Time Byte: slot index encodes day + base 40-min slot.
            day_offset = day_index * SLOTS_PER_DAY
            interval = time_byte - day_offset
            if not 0 <= interval < SLOTS_PER_DAY:
                _LOGGER.warning(
                    "Schedule chunk out of range for %s: %s", day_name, chunk
                )
                continue
            base_minutes = interval * SLOT_DURATION_MINUTES

            # Decode Temperature: bits 7:6 carry the 10-min sub-slot offset;
            # bits 5:0 carry the raw temperature value (celsius * 2).
            sub_slot = (temp_byte & TEMP_BYTE_SUB_SLOT_MASK) >> SUB_SLOT_SHIFT
            total_minutes = base_minutes + sub_slot * SUB_SLOT_MINUTES
            hours = total_minutes // 60
            mins = total_minutes % 60
            if not (0 <= hours <= 23 and 0 <= mins <= 59):
                _LOGGER.warning(
                    "Schedule chunk time out of range for %s: %s", day_name, chunk
                )
                continue
            time_str = f"{hours:02d}:{mins:02d}"

            temp_val = temp_byte & TEMP_BYTE_VALUE_MASK
            temp = temp_val / 2.0
            if not 0.0 <= temp <= 32.0:
                _LOGGER.warning(
                    "Schedule chunk temperature out of range for %s: %s",
                    day_name,
                    chunk,
                )
                continue

            setpoints.append(
                {
                    "time": time_str,
                    "temperature": temp,
                    "total_minutes": total_minutes,
                }
            )

        # Sort by total minutes to ensure correct ordering regardless of encoding order
        self._schedules[day_name] = sorted(
            setpoints,
            key=lambda s: int(s["total_minutes"]),
        )

    async def async_set_temperature(self, **kwargs: str | float | bool) -> None:
        """Set new target temperature."""
        if (temp := kwargs.get(ATTR_TEMPERATURE)) is None:
            return
        if not isinstance(temp, (int, float)):
            return

        temp = round(temp * 2) / 2.0  # Align to step
        if temp < MIN_TEMP:
            temp = MIN_TEMP
        elif temp > MAX_TEMP:
            temp = MAX_TEMP

        # Encode target temp to 1-byte hex string
        temp_val = int(temp * 2.0)
        payload = f"#{temp_val:02X}"

        topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_TARGET_TEMP
        )
        _LOGGER.debug(
            "Setting target temperature on %s: %s", redact_topic(topic), payload
        )
        await async_publish_safe(
            self.hass,
            topic,
            payload,
            qos=1,
            logger=_LOGGER,
            description="target_temp command",
        )

        # Trigger sync request
        sync_topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SYNC
        )
        await async_publish_safe(
            self.hass,
            sync_topic,
            f"#{SYNC_TEMP_MODE:08X}",
            qos=1,
            logger=_LOGGER,
            description="target_temp sync",
        )

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set new HVAC mode."""
        if hvac_mode == HVACMode.OFF:
            await self.async_set_temperature(temperature=MIN_TEMP)
        elif hvac_mode == HVACMode.HEAT:
            # Restore previous active temp or default to 20.0
            target_temp = self._last_active_target_temp
            if target_temp <= MIN_TEMP:
                target_temp = DEFAULT_TARGET_TEMP
            await self.async_set_temperature(temperature=target_temp)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set new preset mode."""
        if preset_mode == PRESET_AWAY:
            start_date, end_date, target_temp = resolve_holiday_from_states(
                self.hass, self._mac
            )
            _LOGGER.debug("Activating holiday preset for %s", redact_mac(self._mac))
            await async_activate_holiday(
                self.hass,
                self._mqtt_username,
                self._mac,
                start_date,
                end_date,
                target_temp,
            )
            self._preset_mode = PRESET_AWAY
            self.async_write_ha_state()
            return

        if self._preset_mode == PRESET_AWAY:
            await async_clear_holiday(self.hass, self._mqtt_username, self._mac)

        if preset_mode == PRESET_NORMAL:
            payload = PAYLOAD_PRESET_NORMAL
        elif preset_mode == PRESET_WINDOW_OPEN:
            payload = PAYLOAD_PRESET_WINDOW_OPEN
        elif preset_mode == PRESET_CALIBRATION:
            payload = PAYLOAD_PRESET_CALIBRATION
        else:
            _LOGGER.warning("Unknown preset mode: %s", preset_mode)
            return

        topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_OPERATING_MODE
        )
        _LOGGER.debug(
            "Setting operating mode preset on %s: %s", redact_topic(topic), payload
        )
        await async_publish_safe(
            self.hass,
            topic,
            payload,
            qos=1,
            logger=_LOGGER,
            description="preset_mode command",
        )

        sync_topic = make_topic(
            self._mqtt_username, self._mac, NAMESPACE_SET, TOPIC_SYNC
        )
        await async_publish_safe(
            self.hass,
            sync_topic,
            f"#{SYNC_TEMP_MODE:08X}",
            qos=1,
            logger=_LOGGER,
            description="preset_mode sync",
        )
