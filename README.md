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

1. Copy the `custom_components/comet_wifi` directory from this repository into your Home Assistant config directory's `custom_components/` folder:

   ```
   <ha_config>/custom_components/comet_wifi/
   ```

2. Restart Home Assistant.
3. Go to **Settings > Devices & Services > Add Integration** and search for **Comet Wi-Fi**.
4. Follow the setup flow (automatic discovery or manual entry of MQTT Username and MAC address).

## Lovelace Custom Cards

The integration automatically bundles and serves custom dashboard cards:

- **`comet-wifi-card`**: A 7-day schedule programming card allowing you to configure up to 8 heating setpoints per day for each thermostat with visual timeline slots.
- **`comet-wifi-holiday-card`**: A dedicated holiday mode scheduling card allowing you to pick start date, end date, and setback temperature.

Both cards are automatically registered in Home Assistant's frontend upon setup. You can add them to your Lovelace dashboard using custom card configuration:

```yaml
type: custom:comet-wifi-card
entity: climate.comet_wifi_00_11_22_33_44_55
name: Living Room Schedule
```

```yaml
type: custom:comet-wifi-holiday-card
entity: climate.comet_wifi_00_11_22_33_44_55
name: Vacation Setback
```

## Configuration Options

You can configure UTC time offsets for each broadcast MAC via **Settings > Devices & Services > Comet Wi-Fi > Configure**:

- `000000000000`, `000000000001`, `000000000002`, `000000000004`: Specify hours offset from UTC (e.g. `+1.0` or `+2.0` depending on Daylight Saving Time) to ensure the device's LCD clock matches your exact local time.

## Troubleshooting

- **Device not discovered:**
  - Verify that DNS redirection for `mqtt.eurotronic.io` points to Home Assistant.
  - Verify your MQTT broker allows anonymous connections or that the thermostat's credentials match the broker ACLs.
  - Check Home Assistant logs for `Discovered Eurotronic Comet WiFi`.
- **COMM-TEST reflection / connection retry loop:**
  - Ensure your MQTT broker supports **QoS 2**. The thermostat requires `#COMM-TEST` to be echoed back at QoS 2 upon boot.
- **Entities show `unavailable`:**
  - Call the `comet_wifi.force_refresh` service for the entity to query all status registers (`SYNC_ALL`).

## Developer Info & Testing

### Running Tests and Linting

```bash
# Run unit tests with coverage
.venv/bin/pytest

# Run type checker
.venv/bin/mypy custom_components/comet_wifi

# Run linter
.venv/bin/ruff check custom_components/comet_wifi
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

## Security & Hardening (anonymous-broker compatible)

Mosquitto ACL — restrict thermostats to their own subtree (anonymous allowed, isolated):

```conf
listener 1883
allow_anonymous true
acl_file /etc/mosquitto/comet.acl
# comet.acl:
# pattern readwrite 02/#
# pattern deny #
```

- **QoS2 required:** `#COMM-TEST` echo must use QoS 2 or devices enter a retry loop.
- **DNS/NTP isolation:** only redirect `mqtt*.eurotronic.io` + `time.windows.com` (UDP/123) to LAN; no full internet for thermostats.
- **XSS fixed:** `comet-wifi-card.js` / `holiday-card.js` escape `entityId`, titles, `value="..."`, holiday attrs via `escapeHtml`/`escapeAttr`; time `HH:MM`, temp 7.5–28.5 °C, dates `YYYY-MM-DD` validated; status uses `textContent`/`innerText`; no `createElement`/`customElements` monkey-patching.
- **Log redaction:** avoid logging `mqtt_username`/MAC/payloads; redaction in Python helpers (no secrets in frontend).
- **Backup:** `deploy.sh` (`set -euo pipefail`) auto-backs up to `comet_wifi.bak.<date>` before `rm`, runs `rsync --checksum --delete` + `ls` health check; override via `REMOTE_HOST=`/`REMOTE_USER=` or `$1 $2`.
