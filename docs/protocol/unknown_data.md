# Unknown and Unmapped MQTT Telemetry

This document compiles all topics, payloads, and bitwise behaviors observed in the Eurotronic Comet Wi-Fi Thermostat MQTT traffic that are not fully understood or mapped.

---

## 1. Topic `AF` Heartbeat / Handshake

When the app/server communicates with the thermostat, the following handshake sequence is observed on topic `AF`:

- **Inbound Command:** `S/AF #00800000` (published to either the broadcast topic `02/FFFFFFFF/[MAC]/S/AF` or the specific topic `02/[Device_ID]/[MAC]/S/AF`)
- **Outbound Response:** `02/[Device_ID]/[MAC]/V/AF #0014`

### Analysis

- `#00800000` is 4 bytes, with the highest bit of the 3rd byte (Bit 23) set to `1`.
- `#0014` is 2 bytes, which translates to decimal `20`. This may represent:
  - A firmware version (v2.0 / v20).
  - A keep-alive window (20 seconds).
  - A simple handshake acknowledgement code (ACK).
- The thermostat responds on its specific `V/AF` topic even if the request was sent to the broadcast `FFFFFFFF` device ID path.
- **Note:** The sync mask `0x00800000` is defined in the source code but the AF handshake is not actively used by the current implementation.

---

## 2. Startup Command / Communication Loss `S/XX`

Upon boot/fresh restart, the thermostat publishes the following message on `S/XX`:

- **Topic:** `02/[Device_ID]/[MAC]/S/XX`
- **Payload:** `#COMM-TEST`

### Analysis

- Unlike other payloads which use hexadecimal or numeric encoding, this is a plain-text ASCII payload.
- It is published to the `S/` (Set) namespace, suggesting the device is announcing its presence online or initiating a connection test.
- The device receives the message back from the broker, because it is subscribed to `S/#`. The integration additionally sends `#COMM-TEST` at QoS 2 and schedules a `SYNC_ALL` refresh 5 seconds later to populate all telemetry.
- The device also publishes `#COMM-LOSS` on the same topic to signal a communication loss. The integration uses this payload to mark the device offline immediately.

---

## 3. Settings Mask `A3` Unmapped Bits

Topic `A3` controls device flags using a 5-byte command payload `[ON_mask][OFF_mask][DELETE_mask]0000` (see [known_data.md](known_data.md)).

### Bit `80` in State byte 2

- **State telemetry (`V/A3`):** `#0182`
  - Byte 1 = `01` (Timechange ON).
  - Byte 2 = `82` -> `0x80 | 0x02` (Both bits set).
- **Behavior:** Bits `0x80` and `0x02` in the second state byte are always set to `1` by the device in all status dumps. There are no corresponding command flags that alter them. They likely represent static device status flags (such as "Wi-Fi Connected" or "Relay/Heating Request active").
