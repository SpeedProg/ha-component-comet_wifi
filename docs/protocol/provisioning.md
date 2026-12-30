# Provisioning

Provisioning sets the MQTT connection data (broker host, port, username, password) and the WLAN SSID/password on the thermostat.

> **Warning:** The payload carries your Wi-Fi password and the MQTT credentials without encryption, and hex encoding does not protect them. Never publish a captured provisioning payload. All values below are made-up placeholders.

---

## 1. Network Provisioning (TCP Port 1233)

After a factory reset, the device boots as a Wi-Fi access point (`"Comet WiFi"`) with IP `10.0.0.1` listening on TCP port `1233`. A provisioning tool connects to this socket and sends a single payload.

### Payload Format

```
{wlan_hex},{mqtt_user},{mqtt_pass},{mqtt_host},{hex_port}
```

Where:

| Field       | Description                                                                                                                                                               |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `wlan_hex`  | Hex-encoded ASCII string `SSID,PASSWORD`                                                                                                                                  |
| `mqtt_user` | MQTT username (8-char hex, e.g. `ABCD1234`)                                                                                                                               |
| `mqtt_pass` | MQTT password (16-char hex, e.g. `DEADBEEFCAFEBABE`)                                                                                                                      |
| `mqtt_host` | MQTT broker IP as 8-char padded hex (e.g. `C0A80132` = 192.168.1.50). `00000000` is used for factory default (probably encodes an IPv4 address but this is not confirmed) |
| `hex_port`  | MQTT broker port as 4-char uppercase hex (e.g. `075B` = 1883)                                                                                                             |

### Example

Input string before hex encoding:

```
MyHomeNetwork,MySecretP@ssw0rd,ABCD1234,DEADBEEFCAFEBABE,C0A80132,075B
```

WLAN portion is the first two comma-separated fields (`SSID,PASSWORD`), hex-encoded:

```
4D79486F6D654E6574776F726B2C4D795365637265745040737377307264
```

Full wire payload:

```
4D79486F6D654E6574776F726B2C4D795365637265745040737377307264,ABCD1234,DEADBEEFCAFEBABE,C0A80132,075B
```

---

## 2. MQTT Boot Sequence

After receiving credentials, the device connects to the WLAN, then to the MQTT broker, and performs the following sequence:

### 2.1 Subscribe to Commands

The device subscribes to all command topics for its identity:

```
Topic:   02/<DeviceID>/<MAC>/S/#
QoS:     2
```

### 2.2 Announcement (`S/XX`)

**First boot** (after provisioning):

```
Topic:   02/<DeviceID>/<MAC>/S/XX
Payload: #COMM-PAIR <MAC>
```

The payload includes the device MAC address and serves as a registration/ownership claim with the cloud server.

**Subsequent reboots**:

```
Topic:   02/<DeviceID>/<MAC>/S/XX
Payload: #COMM-TEST
```

A simple connectivity test with no MAC in the payload (already registered).

**Communication loss**:

```
Topic:   02/<DeviceID>/<MAC>/S/XX
Payload: #COMM-LOSS
```

Published when the device detects it has lost connectivity to the broker.

In all cases, the device receives the payload back at QoS 2 on the same topic. A standard broker already does this, because the device is subscribed to `S/#` (see §2.1). Whether the official server sends an additional copy is unknown.

### 2.3 Time Sync Subscription

The device subscribes to a UTC-12 time broadcast channel for its internal clock:

```
Topic:   02/FFFFFFFF/000000000004/T/B7
QoS:     2
```

The server periodically publishes the current time:

```
Topic:   02/FFFFFFFF/000000000004/T/B7
Payload: #YY.MM.DD-HH:MM
```

Example:

```
#26.07.15-08:37
```

Additional broadcast sub-IDs exist with different UTC offsets (`000000000001` = UTC+2, `000000000002` = UTC+1, `000000000003` = UTC-11, `000000000004` = UTC-12).

### 2.4 AF Handshake

The device subscribes to the AF command topic:

```
Topic:   02/FFFFFFFF/<MAC>/S/AF
QoS:     2
```

It immediately publishes an acknowledgement:

```
Topic:   02/<DeviceID>/<MAC>/V/AF
Payload: #0014
```

After receiving the AF ACK, the server may respond with a sync request:

```
Topic:   02/<DeviceID>/<MAC>/S/AF
Payload: #49000E20
```

This triggers the device to publish its telemetry registers (see §2.5). On subsequent boots (COMM-TEST), the device often publishes telemetry without waiting for an explicit server sync.

### 2.5 Telemetry Publishing

The device publishes its status registers as they become available:

| Topic  | Register           | Payload Example          | Meaning                                   |
| ------ | ------------------ | ------------------------ | ----------------------------------------- |
| `V/B3` | RSSI               | `#-66`                   | Signal strength in dBm                    |
| `V/A0` | Target Temperature | `#20` → 16.0°C           | Hex value / 2 = °C                        |
| `V/A3` | Settings Mask      | `#0182`                  | 16-bit bitmask ([details](known_data.md)) |
| `V/A6` | Battery Level      | `#43` → 67%              | Raw hex = percentage                      |
| `V/B1` | Firmware Name      | Hex-encoded ASCII string | e.g. `Comet WiFi Ver x.y`                 |
| `V/B2` | Firmware Version   | Hex-encoded ASCII string | e.g. `x.y.z.w`                            |
| `V/BD` | Operating Mode     | `#0000`                  | See §2.6                                  |

### 2.6 Operating Mode Transitions

On boot the operating mode (`BD`) transitions through these states:

| Value   | State                   | Duration                        |
| ------- | ----------------------- | ------------------------------- |
| `#0007` | Valve Calibration Phase | ~1 second                       |
| `#0006` | Calibration Pending     | ~24 seconds (LCD displays `Ad`) |
| `#0000` | Normal                  | Indefinite                      |

---

## 3. Boot Type Comparison

| Aspect               | First Boot (COMM-PAIR)   | Subsequent Boot (COMM-TEST) |
| -------------------- | ------------------------ | --------------------------- |
| Announcement payload | `#COMM-PAIR <MAC>`       | `#COMM-TEST`                |
| MAC in payload       | Yes (registration claim) | No (already registered)     |
| Server AF sync       | Explicit (`#49000E20`)   | Often skipped               |
| Telemetry trigger    | Server sync request      | Unprompted publication      |

---

## 4. Sequence Diagram

```mermaid
sequenceDiagram
    participant Tool as Provisioning Tool
    participant Device as Thermostat
    participant WiFi as WiFi AP
    participant Broker as MQTT Broker

    Note over Device: Factory reset — AP mode at 10.0.0.1:1233

    Tool->>Device: TCP connect (10.0.0.1:1233)
    Tool->>Device: wlan_hex, mqtt_user, mqtt_pass, mqtt_host, hex_port
    Device-->>Tool: ACK
    Tool->>Device: TCP close

    Note over Device: Rebooting...

    Device->>WiFi: WLAN association
    WiFi-->>Device: IP assigned

    Device->>Broker: MQTT CONNECT (mqtt_user / mqtt_pass)
    Broker-->>Device: CONNACK

    Device->>Broker: SUBSCRIBE 02/<ID>/<MAC>/S/# (QoS 2)
    alt First Boot
        Device->>Broker: PUBLISH S/XX #COMM-PAIR <MAC> (QoS 2)
        Broker->>Device: PUBLISH S/XX #COMM-PAIR <MAC> (reflected, QoS 2)
    else Reboot
        Device->>Broker: PUBLISH S/XX #COMM-TEST (QoS 2)
        Broker->>Device: PUBLISH S/XX #COMM-TEST (reflected, QoS 2)
    end

    Device->>Broker: SUBSCRIBE 02/FFFFFFFF/000000000004/T/B7 (QoS 2)

    Device->>Broker: SUBSCRIBE 02/FFFFFFFF/<MAC>/S/AF (QoS 2)
    Device->>Broker: PUBLISH V/AF #0014 (QoS 2)

    opt First Boot Only
        Broker->>Device: PUBLISH S/AF #49000E20 (sync request)
    end

    Device->>Broker: PUBLISH V/B3 #-66
    Device->>Broker: PUBLISH V/A0 #20
    Device->>Broker: PUBLISH V/A3 #0182
    Device->>Broker: PUBLISH V/A6 #43
    Device->>Broker: PUBLISH V/B1 (firmware name)
    Device->>Broker: PUBLISH V/B2 (firmware version)
    Device->>Broker: PUBLISH V/BD #0007 (valve cal)
    Device->>Broker: PUBLISH V/BD #0006 (cal pending)
    Device->>Broker: PUBLISH V/BD #0000 (normal)

    loop Every ~60 seconds
        Broker->>Device: PUBLISH T/B7 #YY.MM.DD-HH:MM (time sync)
    end
```
