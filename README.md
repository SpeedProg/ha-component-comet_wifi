# Eurotronic Comet Wi-Fi Home Assistant Integration

This is a custom Home Assistant integration for the **Eurotronic Comet Wi-Fi** radiator thermostat. It allows you to control the thermostats locally by redirecting their MQTT traffic to your own local MQTT broker.

> This is an unofficial community project. It is not affiliated with or endorsed by Eurotronic.

## Features

- **Climate Entity:** Control target temperature, monitor current room temperature, and change preset modes (Normal, Window Open, Calibration).
- **Settings Switches:** Toggle Screen Rotation, Child Lock (Keylock), Keylock Plus, Auto Summer/Winter Timechange, and Heating Schedule.
- **Numbers & Selects:** Configure Calibration Temperature Offset, Window Open Detection Duration, and Window Detection Sensitivity.
- **Holiday Mode:** Set start date, end date and temperature.
- **Factory Reset Button:** Erases the thermostat's Wi-Fi and MQTT credentials. It runs immediately, without confirmation, and the device must be provisioned again afterwards.
- **Diagnostics:** Monitor Battery Level, Wi-Fi Signal Strength (RSSI), and operational faults.
- **Automatic Discovery:** Discovers new thermostats automatically as soon as they boot or send MQTT messages.
- **Automatic Time Sync:** Periodically broadcasts current local or UTC time sync payloads to keep the physical device clocks accurate.

## Prerequisites

### Home Assistant

Home Assistant 2026.5.4 or newer.

### MQTT Broker

A running MQTT broker (such as Mosquitto) and the official Home Assistant MQTT integration configured.

### Thermostat Traffic Redirection

The physical Comet Wi-Fi device must be configured to point to your local MQTT broker instead of the official cloud server.

### DNS Redirection

Use a local DNS server (AdGuard Home, Pi-hole, OPNsense, etc.) to resolve the following endpoints to your Home Assistant machine's IP address:

- `mqtt.eurotronic.io`
- `mqtt1.eurotronic.io`
- `mqtt2.eurotronic.io` (queried by newer models running FW 5.5/2.5+)
- `mqtt3.eurotronic.io`
- `eurotronic.io`

### NTP Redirect (Boot-Time Clock Sync)

On boot, the thermostat attempts to set its clock via NTP to `time.windows.com` on **UDP Port 123**. If your thermostats are isolated from the internet, configure your router to hijack NTP requests for `time.windows.com` and redirect them to a local NTP server (e.g., your Home Assistant host or router gateway).

### MQTT Topic Structure

The integration communicates with devices using topics in the format:

```
02/{mqtt_username}/{mac}/{namespace}/{suffix}
```

- **`mqtt_username`** — The 8-character hex MQTT username (e.g. `ABCD1234`). This is a credential that may change if the device is re-provisioned.
- **`mac`** — The device's MAC address. This is the stable unique identifier for each device.
- **`namespace`** — `V` for telemetry (device → broker), `S` for commands (broker → device).
- **`suffix`** — The register identifier (e.g. `A0` for target temperature, `AF` for sync).

The integration identifies devices by MAC address, not by the MQTT username in the topic path. This means if a device's MQTT username changes (e.g. after re-provisioning), it is still recognized as the same device.

## Installation

### HACS (custom repository)

1. In HACS, open the menu and choose **Custom repositories**.
2. Add `https://github.com/SpeedProg/ha-component-comet_wifi` with the type **Integration**.
3. Download **Eurotronic Comet Wi-Fi** and restart Home Assistant.
4. Continue with step 3 of the manual installation.

### Manual

1. Copy the `custom_components/comet_wifi` directory from this repository into your Home Assistant config directory's `custom_components/` folder:

   ```
   <ha_config>/custom_components/comet_wifi/
   ```

2. Restart Home Assistant.
3. Go to **Settings > Devices & Services > Add Integration** and search for **Comet Wi-Fi**.
4. Follow the setup flow (automatic discovery or manual entry of MQTT Username and MAC address).

## Lovelace Custom Cards

The integration automatically bundles and serves custom dashboard cards:

- **`comet-wifi-card`**: A 7-day schedule programming card allowing you to configure up to 9 heating setpoints per day for each thermostat with visual timeline slots.
- **`comet-wifi-holiday-card`**: A dedicated holiday mode scheduling card allowing you to pick start date, end date, and setback temperature.

Both cards are automatically registered in Home Assistant's frontend upon setup. You can add them to your Lovelace dashboard using custom card configuration:

```yaml
type: custom:comet-wifi-card
entity: climate.comet_wifi_00_11_22_33_44_55
name: Living Room Schedule
```

```yaml
type: custom:comet-wifi-holiday-card
climate_entity: climate.comet_wifi_00_11_22_33_44_55
```

## Configuration Options

You can configure UTC time offsets for each broadcast MAC via **Settings > Devices & Services > Comet Wi-Fi > Configure**:

- `000000000001` to `000000000004`: hours offset from UTC for each time topic. The defaults match the official server (+2, +1, -11 and -12).
- According to the [protocol documentation](docs/protocol/known_data.md), the thermostat listens to `000000000004`. If its clock is wrong, change that offset by the number of hours it is off.
- The offsets apply to all thermostats and take effect as soon as you save. They are fixed and do not follow daylight saving time.

## Troubleshooting

- **Device not discovered:**
  - Verify that DNS redirection for `mqtt.eurotronic.io` points to Home Assistant.
  - Verify that the broker accepts the thermostat's MQTT username and password (see [Broker Security](#broker-security)).
  - Check Home Assistant logs for `Discovered Eurotronic Comet WiFi`.
- **Connection retry loop:**
  - Ensure your MQTT broker supports **QoS 2** and lets the thermostat both publish and read `S/XX`. The thermostat expects its `#COMM-TEST` message back at QoS 2 after boot.
- **Entities show `unavailable`:**
  - Call the `comet_wifi.force_refresh` service for the entity to query all status registers (`SYNC_ALL`).

## Broker Security

The thermostat talks plain, unencrypted MQTT. Keep it on a trusted or isolated network segment and let it reach only your broker, DNS and NTP server.

Give every client a login and restrict each thermostat to its own topics. Example for Mosquitto 2:

```conf
# mosquitto.conf
listener 1883
allow_anonymous false
password_file /etc/mosquitto/passwd
acl_file /etc/mosquitto/comet.acl
```

```conf
# /etc/mosquitto/comet.acl
# Home Assistant: full access
user homeassistant
topic readwrite #

# Thermostats: only their own subtree (%u = MQTT username)
pattern write 02/%u/+/V/#
pattern readwrite 02/%u/+/S/XX
pattern read 02/%u/+/S/#
pattern read 02/FFFFFFFF/+/S/AF
pattern read 02/FFFFFFFF/+/T/B7
```

- Replace `homeassistant` with the username of your Home Assistant MQTT integration. Other MQTT clients need their own `user` entries.
- Add each thermostat to the password file with `mosquitto_passwd`, using the username and password from its provisioning. If you don't know them, [provision the device](docs/protocol/provisioning.md) with your own values.
- The broker must support **QoS 2**, otherwise the `#COMM-TEST` echo fails and the device keeps retrying.

## Protocol Documentation

The device protocol is documented independently of this integration:

- [Known registers and payload formats](docs/protocol/known_data.md)
- [Provisioning and boot sequence](docs/protocol/provisioning.md)
- [Open questions](docs/protocol/unknown_data.md)

## Reporting Issues

Diagnostics and log messages of this integration shorten the MQTT username and MAC address. Raw MQTT captures and the Home Assistant MQTT debug log do **not**: they contain the username, MAC address, IP address and possibly the password. Remove these before posting. See [SECURITY.md](SECURITY.md) for vulnerabilities.

## Developer Info & Testing

### Running Tests and Linting

```bash
uv sync --group dev
npm ci

# Run unit tests with coverage
uv run pytest

# Run dashboard card tests
npm test

# Run type checker
uv run mypy custom_components tests scripts

# Run linters
uv run ruff check .
uv run ruff format --check .
npm run lint
```

The same checks run as Git hooks. Install them once with:

```bash
uvx pre-commit install --hook-type pre-commit --hook-type pre-push
```

### Rebuilding Lovelace Cards Bundle

If you modify `comet-wifi-card.js` or `comet-wifi-holiday-card.js`, rebuild the bundle with:

```bash
npm run build
# or
node build.mjs
```

## License

This project is licensed under the Apache License 2.0. See the `LICENSE` file for details.
