# Eurotronic Comet Wi-Fi Home Assistant Integration

This is a custom Home Assistant integration for the **Eurotronic Comet Wi-Fi** radiator thermostat. It allows you to control the thermostats locally by redirecting their MQTT traffic to your own local MQTT broker.

## Features

- **Climate Entity:** Control target temperature, monitor current room temperature, and change preset modes (Normal, Window Open, Calibration).
- **Settings Switches:** Toggle Screen Rotation, Child Lock (Keylock), Keylock Plus, Auto Summer/Winter Timechange, and Heating Schedule.
- **Numbers & Selects:** Configure Calibration Temperature Offset, Window Open Detection Duration, and Window Detection Sensitivity.
- **Diagnostics:** Monitor Battery Level, Wi-Fi Signal Strength (RSSI), and operational faults.
- **Automatic Discovery:** Discovers new thermostats automatically as soon as they boot or send MQTT messages.
- **Automatic Time Sync:** Periodically broadcasts current local or UTC time sync payloads to keep the physical device clocks accurate.

## Prerequisites

- **MQTT Broker:** A running MQTT broker (such as Mosquitto) and the official Home Assistant MQTT integration configured.
- **Thermostat Traffic Redirection:** The physical Comet Wi-Fi device must be configured to point to your local MQTT broker instead of the official cloud server.

## Installation

1. Copy the `custom_components/comet_wifi` directory from this repository into your Home Assistant config directory's `custom_components/` folder:
   ```
   <ha_config>/custom_components/comet_wifi/
   ```
2. Restart Home Assistant.
3. Go to **Settings > Devices & Services > Add Integration** and search for **Comet Wi-Fi**.
4. Follow the setup flow (automatic discovery or manual entry of Device ID and MAC address).

## Developer Info & Testing

Verify code quality and tests with:

```bash
# Run unit tests
PYTHONPATH=. .venv/bin/pytest

# Run type checker
.venv/bin/mypy custom_components/comet_wifi

# Run linter
.venv/bin/ruff check custom_components/comet_wifi
```

## License

This project is licensed under the Apache License 2.0. See the `LICENSE` file for details.
