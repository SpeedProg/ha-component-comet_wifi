"""Config flow for Eurotronic Comet Wi-Fi integration."""

import asyncio
import logging
import re

from homeassistant import config_entries
from homeassistant.components import mqtt
from homeassistant.components.mqtt import ReceiveMessage
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import callback
from homeassistant.helpers.service_info.mqtt import MqttServiceInfo
import voluptuous as vol

from .codecs import parse_topic
from .const import (
    BROADCAST_MAC,
    BROADCAST_MQTT_USERNAME,
    BROADCAST_TIME_MACS,
    DEFAULT_MAC_OFFSETS,
    DISCOVERY_TOPIC_WILDCARD,
    DOMAIN,
)
from .time_sync import get_offsets

_LOGGER = logging.getLogger(__name__)

MAC_REGEX = re.compile(r"^([0-9A-Fa-f]{2}[:-]?){5}([0-9A-Fa-f]{2})$")
MQTT_USERNAME_REGEX = re.compile(r"^[0-9A-Fa-f]{8}$")
MANUAL_DEVICE = "manual"


def clean_mac(mac: str) -> str:
    """Clean MAC address to 12-char uppercase hex string."""
    return mac.replace(":", "").replace("-", "").replace(" ", "").upper()


class CometWifiConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Eurotronic Comet Wi-Fi."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._discovered: dict[str, str] = {}  # mac → mqtt_username
        self._default_device = MANUAL_DEVICE

    async def async_step_mqtt(
        self, discovery_info: MqttServiceInfo
    ) -> ConfigFlowResult:
        """Handle MQTT discovery."""
        parsed = parse_topic(discovery_info.topic)
        if parsed is None:
            return self.async_abort(reason="invalid_discovery_info")

        mqtt_username, mac, _namespace, _suffix = parsed

        if mqtt_username == BROADCAST_MQTT_USERNAME or mac == BROADCAST_MAC:
            return self.async_abort(reason="invalid_discovery_info")

        mac_clean = clean_mac(mac)
        await self.async_set_unique_id(mac_clean)
        self._abort_if_unique_id_configured()

        self._discovered.setdefault(mac_clean, mqtt_username)
        self._default_device = f"{mqtt_username}|{mac_clean}"
        return await self.async_step_user()

    async def async_step_user(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is None:
            if not self._discovered:
                # Set up a temporary wildcard listener to catch retained messages
                @callback
                def async_handle_discovery_message(msg: ReceiveMessage) -> None:
                    parsed = parse_topic(msg.topic)
                    if parsed is None:
                        return
                    mqtt_username, mac, _namespace, _suffix = parsed
                    if (
                        mqtt_username != BROADCAST_MQTT_USERNAME
                        and mac != BROADCAST_MAC
                    ):
                        mac_clean = clean_mac(mac)
                        self._discovered.setdefault(mac_clean, mqtt_username)

                try:
                    unsubscribe = await mqtt.async_subscribe(
                        self.hass,
                        DISCOVERY_TOPIC_WILDCARD,
                        async_handle_discovery_message,
                    )
                    # Listen briefly for retained messages
                    await asyncio.sleep(1.0)
                    unsubscribe()
                except Exception as ex:  # noqa: BLE001
                    _LOGGER.warning("Failed to subscribe for MQTT discovery: %s", ex)
        else:
            # Check if user selected a discovered device
            selected_device = user_input.get("discovered_device")
            if selected_device and selected_device != MANUAL_DEVICE:
                # Split selected_device (format: "MQTT_USERNAME|MAC")
                try:
                    dev_id, mac_addr = selected_device.split("|")
                except ValueError:
                    errors["base"] = "invalid_discovery_info"
                else:
                    user_input["mqtt_username"] = dev_id
                    user_input["mac_address"] = mac_addr

            mqtt_username = user_input.get("mqtt_username", "").strip()
            mac_address = user_input.get("mac_address", "").strip()
            mac_clean = clean_mac(mac_address)
            formatted_mac = ":".join(mac_clean[i : i + 2] for i in range(0, 12, 2))
            raw_name = user_input.get("name", "").strip()
            sanitized_name = re.sub(r"[\x00-\x1F\x7F]", "", raw_name).strip()[:100]
            name = sanitized_name or f"Comet WiFi {formatted_mac}"

            # Validation
            if not MQTT_USERNAME_REGEX.match(mqtt_username):
                errors["mqtt_username"] = "invalid_mqtt_username"
            if not MAC_REGEX.match(mac_address):
                errors["mac_address"] = "invalid_mac"

            if not errors:
                # A pending discovery of the same device must not block the user.
                await self.async_set_unique_id(mac_clean, raise_on_progress=False)
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=name,
                    data={
                        "mqtt_username": mqtt_username,
                        "mac_address": mac_clean,
                        "name": name,
                    },
                )

        # Build schema
        schema_dict: dict[vol.Marker, type[str] | vol.In] = {}

        # If we have discovered devices, show a dropdown
        if self._discovered:
            options = {
                f"{dev_id}|{mac}": f"Comet WiFi {dev_id} (MAC: {mac})"
                for mac, dev_id in self._discovered.items()
            }
            options[MANUAL_DEVICE] = "Configure manually"
            schema_dict[
                vol.Optional("discovered_device", default=self._default_device)
            ] = vol.In(options)

        # Always add the manual fields (optional if dropdown used, otherwise required)
        schema_dict.update(
            {
                vol.Optional("mqtt_username", default=""): str,
                vol.Optional("mac_address", default=""): str,
                vol.Optional("name", default=""): str,
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(schema_dict),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,  # noqa: ARG004
    ) -> CometWifiOptionsFlowHandler:
        """Create the options flow."""
        return CometWifiOptionsFlowHandler()


class CometWifiOptionsFlowHandler(config_entries.OptionsFlowWithReload):
    """Handle options flow for Comet Wi-Fi."""

    async def async_step_init(
        self, user_input: dict[str, float] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            # The time broadcast is shared by all thermostats, so keep every
            # entry on the same offsets.
            for entry in self.hass.config_entries.async_entries(DOMAIN):
                if entry.entry_id != self.config_entry.entry_id:
                    self.hass.config_entries.async_update_entry(
                        entry, options={**entry.options, **user_input}
                    )
            return self.async_create_entry(title="", data=user_input)

        current = get_offsets(self.hass)

        schema: dict[vol.Marker, object] = {}
        for mac in BROADCAST_TIME_MACS:
            default_val = float(
                self.config_entry.options.get(
                    f"offset_{mac}", current.get(mac, DEFAULT_MAC_OFFSETS[mac])
                )
            )
            schema[vol.Optional(f"offset_{mac}", default=default_val)] = vol.All(
                vol.Coerce(float), vol.Range(min=-12.0, max=14.0)
            )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(schema),
        )
