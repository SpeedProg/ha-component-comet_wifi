"""Config flow for Eurotronic Comet Wi-Fi integration."""

from __future__ import annotations

import asyncio
import logging
import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import mqtt
from homeassistant.components.mqtt import ReceiveMessage
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import callback
from homeassistant.helpers.service_info.mqtt import MqttServiceInfo

from .const import (
    BROADCAST_DEVICE_ID,
    BROADCAST_MAC,
    DEFAULT_TIME_SYNC_MODE,
    DISCOVERY_TOPIC_WILDCARD,
    DOMAIN,
    TIME_SYNC_LOCAL,
    TIME_SYNC_UTC,
    TIME_SYNC_UTC_12,
)

_LOGGER = logging.getLogger(__name__)

MAC_REGEX = re.compile(r"^([0-9A-FA-F]{2}[:-]?){5}([0-9A-FA-F]{2})$")
DEVICE_ID_REGEX = re.compile(r"^[0-9A-FA-F]{8}$")


def clean_mac(mac: str) -> str:
    """Clean MAC address to 12-char uppercase hex string."""
    return mac.replace(":", "").replace("-", "").replace(" ", "").upper()


class CometWifiConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):  # type: ignore[call-arg]
    """Handle a config flow for Eurotronic Comet Wi-Fi."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._discovered: set[tuple[str, str]] = set()

    async def async_step_mqtt(self, discovery_info: MqttServiceInfo) -> ConfigFlowResult:
        """Handle MQTT discovery."""
        topic_parts = discovery_info.topic.split("/")
        if len(topic_parts) < 3 or topic_parts[0] != "02":
            return self.async_abort(reason="invalid_discovery_info")

        device_id = topic_parts[1]
        mac = topic_parts[2]

        if device_id == "FFFFFFFF" or mac == "000000000004":
            return self.async_abort(reason="invalid_discovery_info")

        mac_clean = clean_mac(mac)
        unique_id = f"{device_id}_{mac_clean}"
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured()

        self._discovered.add((device_id, mac_clean))
        return await self.async_step_user()

    async def async_step_user(self, user_input: dict[str, str] | None = None) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is None:
            if not self._discovered:
                # Set up a temporary wildcard listener to catch retained messages
                @callback
                def async_handle_discovery_message(msg: ReceiveMessage) -> None:
                    topic_parts = msg.topic.split("/")
                    if len(topic_parts) >= 5 and topic_parts[0] == "02":
                        device_id = topic_parts[1]
                        mac = topic_parts[2]
                        if device_id != BROADCAST_DEVICE_ID and mac != BROADCAST_MAC:
                            self._discovered.add((device_id, clean_mac(mac)))

                try:
                    unsubscribe = await mqtt.async_subscribe(
                        self.hass, DISCOVERY_TOPIC_WILDCARD, async_handle_discovery_message
                    )
                    # Listen briefly for retained messages
                    await asyncio.sleep(1.0)
                    unsubscribe()
                except Exception as ex:  # pylint: disable=broad-except
                    _LOGGER.warning("Failed to subscribe for MQTT discovery: %s", ex)
        else:
            # Check if user selected a discovered device
            selected_device = user_input.get("discovered_device")
            if selected_device and selected_device != "manual":
                # Split selected_device (format: "DEVICE_ID|MAC")
                dev_id, mac_addr = selected_device.split("|")
                user_input["device_id"] = dev_id
                user_input["mac_address"] = mac_addr

            device_id = user_input.get("device_id", "").strip().upper()
            mac_address = user_input.get("mac_address", "").strip()
            name = user_input.get("name", "").strip() or f"Comet WiFi {device_id}"

            # Validation
            if not DEVICE_ID_REGEX.match(device_id):
                errors["device_id"] = "invalid_device_id"
            if not MAC_REGEX.match(mac_address):
                errors["mac_address"] = "invalid_mac"

            if not errors:
                mac_clean = clean_mac(mac_address)
                unique_id = f"{device_id}_{mac_clean}"
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=name,
                    data={
                        "device_id": device_id,
                        "mac_address": mac_clean,
                        "name": name,
                    },
                )

        # Build schema
        schema_dict: dict[vol.Marker, type[str] | vol.In] = {}

        # If we have discovered devices, show a dropdown
        if self._discovered:
            options = {f"{dev_id}|{mac}": f"Comet WiFi {dev_id} (MAC: {mac})" for dev_id, mac in self._discovered}
            options["manual"] = "Configure manually"
            default_opt = list(options.keys())[0] if len(self._discovered) == 1 else "manual"
            schema_dict[vol.Optional("discovered_device", default=default_opt)] = vol.In(options)

        # Always add the manual fields (optional if dropdown used, otherwise required)
        schema_dict.update(
            {
                vol.Optional("device_id", default=""): str,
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
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> CometWifiOptionsFlowHandler:
        """Create the options flow."""
        return CometWifiOptionsFlowHandler()


class CometWifiOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle options flow for Comet Wi-Fi."""

    async def async_step_init(self, user_input: dict[str, str] | None = None) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        "time_sync_mode",
                        default=self.config_entry.options.get("time_sync_mode", DEFAULT_TIME_SYNC_MODE),
                    ): vol.In(
                        {
                            TIME_SYNC_LOCAL: "Local Time (Default)",
                            TIME_SYNC_UTC: "UTC Time",
                            TIME_SYNC_UTC_12: "UTC-12 Time (Official Server)",
                        }
                    )
                }
            ),
        )
