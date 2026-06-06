"""Support for Eurotronic Comet Wi-Fi Climate entity."""

import logging
from typing import Any

from homeassistant.components import mqtt
from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.components.mqtt import ReceiveMessage
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DAYS_OF_WEEK,
    DEFAULT_TARGET_TEMP,
    DOMAIN,
    MAX_TEMP,
    MIN_TEMP,
    NAMESPACE_SET,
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
    TOPIC_OPERATING_MODE,
    TOPIC_SYNC,
    TOPIC_TARGET_TEMP,
    VAL_MODE_CALIBRATION_BITS,
    VAL_MODE_KEYLOCK_ACTIVE,
    VAL_MODE_NORMAL,
    VAL_MODE_WINDOW_OPEN,
)
from .helpers import async_publish_safe, decode_payload, make_topic

_LOGGER = logging.getLogger(__name__)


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
    _attr_preset_modes = [PRESET_NORMAL, PRESET_WINDOW_OPEN, PRESET_CALIBRATION]

    def __init__(
        self,
        entry: ConfigEntry,
        mqtt_username: str,
        mac: str,
        name: str,
    ) -> None:
        """Initialize the climate entity."""
        self._entry = entry
        self._mqtt_username = mqtt_username
        self._mac = mac
        self._name = name
        self._unique_id = f"{mac}"

        self._target_temp: float | None = None
        self._current_temp: float | None = None
        self._preset_mode: str = PRESET_NORMAL
        self._last_active_target_temp: float = DEFAULT_TARGET_TEMP

        # Telemetry debugging and schedules state
        self._raw_payloads: dict[str, str] = {}
        # Each day maps to a list of {time: "HH:MM", temperature: float}
        self._schedules: dict[str, list[dict[str, str | float | int]]] = {
            day: [] for day in DAYS_OF_WEEK
        }
        self._holiday_entity_id: str | None = None

    @property
    def name(self) -> str:
        """Return the name of the entity."""
        return self._name

    @property
    def unique_id(self) -> str:
        """Return the unique ID of the entity."""
        return self._unique_id

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._unique_id)},
            name=self._name,
            manufacturer="Eurotronic",
            model="Comet Wi-Fi",
        )

    @property
    def target_temperature(self) -> float | None:
        """Return target temperature."""
        return self._target_temp

    @property
    def current_temperature(self) -> float | None:
        """Return current room temperature."""
        return self._current_temp

    @property
    def hvac_mode(self) -> HVACMode:
        """Return active HVAC mode."""
        if self._target_temp is not None and self._target_temp <= MIN_TEMP:
            return HVACMode.OFF
        return HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction:
        """Return active HVAC action."""
        if self.hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        if (
            self._target_temp is not None
            and self._current_temp is not None
            and self._target_temp > self._current_temp
        ):
            return HVACAction.HEATING
        return HVACAction.IDLE

    @property
    def preset_mode(self) -> str:
        """Return preset mode."""
        return self._preset_mode

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return raw telemetry and schedule attributes."""
        attrs: dict[str, Any] = {"raw_payloads": self._raw_payloads}
        for day in DAYS_OF_WEEK:
            attrs[f"schedule_{day}"] = self._schedules[day]

        # Lazy lookup: retry if holiday binary sensor entity not yet resolved
        # (sibling entity may not be registered yet during concurrent setup)
        if not self._holiday_entity_id:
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
        """Subscribe to MQTT topics."""

        # Consolidate all telemetry subscriptions (A0, A1, BD, A8-AE schedules etc.) into a single wildcard handler
        @callback
        def async_telemetry_received(msg: ReceiveMessage) -> None:
            topic_parts = msg.topic.split("/")
            if len(topic_parts) >= 5:
                suffix = topic_parts[-1]
                payload_str = decode_payload(msg.payload)
                self._raw_payloads[suffix] = payload_str

                if suffix == TOPIC_TARGET_TEMP:
                    try:
                        val = int(payload_str, 16)
                        temp = val / 2.0
                        self._target_temp = temp
                        if temp > MIN_TEMP:
                            self._last_active_target_temp = temp
                    except ValueError:
                        _LOGGER.error("Invalid target temp payload: %s", msg.payload)
                elif suffix == TOPIC_CURRENT_TEMP:
                    try:
                        self._current_temp = int(payload_str, 16) / 2.0
                    except ValueError:
                        _LOGGER.error("Invalid current temp payload: %s", msg.payload)
                elif suffix == TOPIC_OPERATING_MODE:
                    try:
                        val = int(payload_str, 16)
                        known_bits = (
                            VAL_MODE_CALIBRATION_BITS
                            | VAL_MODE_KEYLOCK_ACTIVE
                            | VAL_MODE_WINDOW_OPEN
                        )
                        if val & ~known_bits:
                            _LOGGER.warning(
                                "Unknown operating mode on BD: %s", payload_str
                            )
                        elif val & VAL_MODE_CALIBRATION_BITS:
                            self._preset_mode = PRESET_CALIBRATION
                        elif val & VAL_MODE_WINDOW_OPEN:
                            self._preset_mode = PRESET_WINDOW_OPEN
                        elif val == VAL_MODE_NORMAL:
                            self._preset_mode = PRESET_NORMAL
                    except ValueError:
                        _LOGGER.error("Invalid preset payload: %s", msg.payload)
                elif suffix in SCHEDULE_TOPICS:
                    self._decode_schedule(suffix, payload_str)

                # Notify device tracker: COMM-LOSS marks offline, all else marks online
                hass_data = self.hass.data.get(DOMAIN, {})
                is_comm_loss = suffix == "XX" and payload_str == "COMM-LOSS"
                if is_comm_loss:
                    offline_cbs = hass_data.get("tracker_offline_callbacks", {})
                    if self._unique_id in offline_cbs:
                        offline_cbs[self._unique_id]()
                elif (
                    "tracker_callbacks" in hass_data
                    and self._unique_id in hass_data["tracker_callbacks"]
                ):
                    hass_data["tracker_callbacks"][self._unique_id]()

                self.async_write_ha_state()

        # Subscribe to wildcard for raw payload storage, state updates,
        # schedule decoding, and tracker pings (across both V/ and S/ namespaces)
        self.async_on_remove(
            await mqtt.async_subscribe(
                self.hass,
                f"02/+/{self._mac}/+/#",
                async_telemetry_received,
            )
        )

    def _decode_schedule(self, suffix: str, payload: str) -> None:
        """Decode daily heating schedules from raw hex payload."""
        day_index = SCHEDULE_TOPICS.index(suffix)
        day_name = DAYS_OF_WEEK[day_index]
        hex_data = payload

        # Split into 2-byte chunk pairs (4 hex characters each)
        setpoints: list[dict[str, str | float]] = []
        for i in range(0, len(hex_data), 4):
            chunk = hex_data[i : i + 4]
            if len(chunk) < 4:
                continue
            try:
                time_byte = int(chunk[0:2], 16)
                temp_byte = int(chunk[2:4], 16)

                # Decode Time Byte: slot index encodes day + base 40-min slot.
                day_offset = day_index * SLOTS_PER_DAY
                interval = time_byte - day_offset
                base_minutes = interval * SLOT_DURATION_MINUTES

                # Decode Temperature: bits 7:6 carry the 10-min sub-slot offset;
                # bits 5:0 carry the raw temperature value (celsius * 2).
                sub_slot = (temp_byte & TEMP_BYTE_SUB_SLOT_MASK) >> SUB_SLOT_SHIFT
                total_minutes = base_minutes + sub_slot * SUB_SLOT_MINUTES
                hours = total_minutes // 60
                mins = total_minutes % 60
                time_str = f"{hours:02d}:{mins:02d}"

                temp_val = temp_byte & TEMP_BYTE_VALUE_MASK
                temp = temp_val / 2.0

                setpoints.append(
                    {
                        "time": time_str,
                        "temperature": temp,
                        "total_minutes": total_minutes,
                    }
                )
            except ValueError:
                _LOGGER.error("Failed to parse schedule chunk: %s", chunk)

        # Sort by total minutes to ensure correct ordering regardless of encoding order
        self._schedules[day_name] = sorted(
            setpoints,
            key=lambda s: s["total_minutes"],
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
        _LOGGER.info("Setting target temperature on %s: %s", topic, payload)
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
        _LOGGER.info("Setting operating mode preset on %s: %s", topic, payload)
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
